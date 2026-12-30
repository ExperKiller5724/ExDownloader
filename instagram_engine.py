"""Multi-layer Instagram photo, carousel, and video downloader engine.

Layers (tried in order until media is actually downloaded):
1. Instagram Embed Captioned HTML/JSON extractor (works for public photos & carousels without login)
2. Instaloader (full-resolution single photo & sidecar carousel extractor)
3. gallery-dl (broad Instagram photo/carousel/story/profile extractor)
"""

from __future__ import annotations

import html
import json
import mimetypes
import re
import threading
import urllib.parse
from pathlib import Path
from typing import Any, Callable, Optional

import requests

try:
    import truststore  # type: ignore

    truststore.inject_into_ssl()
except Exception:
    pass

LogFn = Callable[[str], None]
ProgressFn = Callable[[float, str], None]

MOBILE_UA = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_4 like Mac OS X) "
    "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4 Mobile/15E148 Safari/604.1"
)
DESKTOP_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

SHORTCODE_RE = re.compile(
    r"instagram\.com/(?:[^/?#]+/)?(?:p|reel|reels|tv)/([A-Za-z0-9_-]{5,})",
    re.IGNORECASE,
)


def extract_shortcode(url: str) -> Optional[str]:
    m = SHORTCODE_RE.search(url)
    if m:
        return m.group(1)
    # Handle /share/p/CODE or redirect URLs
    if "instagram.com/share/" in url.lower():
        try:
            resp = requests.get(
                url,
                headers={"User-Agent": DESKTOP_UA},
                allow_redirects=True,
                timeout=15,
            )
            m2 = SHORTCODE_RE.search(resp.url)
            if m2:
                return m2.group(1)
        except Exception:
            pass
    return None


def _sanitize_filename(name: str, max_len: int = 80) -> str:
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name)
    name = re.sub(r"\s+", " ", name).strip(" ._")
    return name[:max_len] or "instagram_media"


def _guess_ext(url: str, content_type: str = "", default: str = ".jpg") -> str:
    ct = content_type.split(";")[0].strip().lower()
    if ct:
        if ct in ("image/jpeg", "image/jpg"):
            return ".jpg"
        if ct == "image/png":
            return ".png"
        if ct == "image/webp":
            return ".webp"
        if ct == "video/mp4":
            return ".mp4"
        ext = mimetypes.guess_extension(ct)
        if ext:
            return ext

    parsed = urllib.parse.urlparse(url)
    suffix = Path(parsed.path).suffix.lower()
    if suffix in (".jpg", ".jpeg", ".png", ".webp", ".mp4", ".mov"):
        return ".jpg" if suffix == ".jpeg" else suffix
    return default


def _unescape_ig_url(raw: str) -> str:
    val = raw.strip()
    try:
        if "\\u0026" in val or "\\/" in val:
            val = val.replace("\\u0026", "&").replace("\\/", "/").replace("\\\\", "\\")
    except Exception:
        pass
    return html.unescape(val)


def _download_binary(
    session: requests.Session,
    url: str,
    dest_stem: Path,
    default_ext: str = ".jpg",
    cancel_event: Optional[threading.Event] = None,
) -> Optional[Path]:
    if cancel_event and cancel_event.is_set():
        return None
    headers = {
        "User-Agent": DESKTOP_UA,
        "Referer": "https://www.instagram.com/",
        "Accept": "*/*",
    }
    with session.get(url, headers=headers, stream=True, timeout=30) as resp:
        resp.raise_for_status()
        ct = resp.headers.get("Content-Type", "")
        if "text/html" in ct.lower():
            return None
        ext = _guess_ext(url, ct, default_ext)
        out_path = dest_stem.with_suffix(ext)
        counter = 1
        while out_path.exists():
            out_path = dest_stem.with_name(f"{dest_stem.name}_{counter}").with_suffix(ext)
            counter += 1

        with out_path.open("wb") as fh:
            for chunk in resp.iter_content(chunk_size=65536):
                if cancel_event and cancel_event.is_set():
                    fh.close()
                    out_path.unlink(missing_ok=True)
                    return None
                if chunk:
                    fh.write(chunk)

        if out_path.stat().st_size < 1024:
            out_path.unlink(missing_ok=True)
            return None
        return out_path


def _extract_from_json_node(node: dict[str, Any]) -> list[tuple[str, str]]:
    """Extract list of (media_url, default_ext) from a GraphQL shortcode_media node."""
    items: list[tuple[str, str]] = []

    sidecar = node.get("edge_sidecar_to_children", {})
    edges = sidecar.get("edges") if isinstance(sidecar, dict) else None
    if edges:
        for edge in edges:
            child = edge.get("node", {})
            if child.get("is_video") and child.get("video_url"):
                items.append((_unescape_ig_url(child["video_url"]), ".mp4"))
            elif child.get("display_url"):
                items.append((_unescape_ig_url(child["display_url"]), ".jpg"))
        return items

    if node.get("is_video") and node.get("video_url"):
        items.append((_unescape_ig_url(node["video_url"]), ".mp4"))
    elif node.get("display_url"):
        items.append((_unescape_ig_url(node["display_url"]), ".jpg"))
    return items


def _find_shortcode_media_in_text(text: str) -> Optional[dict[str, Any]]:
    """Locate embedded contextJSON / shortcode_media inside Instagram embed HTML."""
    # Pattern 1: __additionalDataLoaded / contextJSON string
    ctx_matches = re.findall(r'"contextJSON"\s*:\s*"((?:\\.|[^"\\])*)"', text)
    for raw_ctx in ctx_matches:
        try:
            decoded = json.loads(f'"{raw_ctx}"')
            data = json.loads(decoded)
            media = (
                data.get("context", {})
                .get("media")
            )
            if not media and "gql_data" in data:
                media = data["gql_data"].get("shortcode_media")
            if isinstance(media, dict) and (
                media.get("display_url") or media.get("edge_sidecar_to_children")
            ):
                return media
        except Exception:
            continue

    # Pattern 2: window.__additionalDataLoaded(..., {...})
    idx = text.find('"shortcode_media":')
    if idx != -1:
        start = text.find("{", idx)
        if start != -1:
            depth = 0
            in_str = False
            escape = False
            for i in range(start, min(len(text), start + 400000)):
                ch = text[i]
                if escape:
                    escape = False
                    continue
                if ch == "\\":
                    escape = True
                    continue
                if ch == '"':
                    in_str = not in_str
                    continue
                if in_str:
                    continue
                if ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
                    if depth == 0:
                        try:
                            obj = json.loads(text[start : i + 1])
                            if isinstance(obj, dict):
                                return obj
                        except Exception:
                            pass
                        break
    return None


def _layer_embed_extract(shortcode: str, log: LogFn) -> tuple[list[tuple[str, str]], str]:
    """Layer 1: Fetch Instagram /embed/captioned/ page and extract high-res media URLs."""
    items: list[tuple[str, str]] = []
    title = f"instagram_{shortcode}"

    embed_url = f"https://www.instagram.com/p/{shortcode}/embed/captioned/"
    headers = {
        "User-Agent": DESKTOP_UA,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9,tr;q=0.8",
        "Sec-Fetch-Mode": "navigate",
        "Sec-Fetch-Site": "none",
        "Sec-Fetch-Dest": "document",
    }

    resp = requests.get(embed_url, headers=headers, timeout=20)
    if resp.status_code != 200:
        log(f"[IG-Embed] HTTP {resp.status_code} döndü.")
        return items, title

    page_html = resp.text

    # Try extracting rich caption/author
    author_m = re.search(r'"username"\s*:\s*"([^"]+)"', page_html)
    if author_m:
        title = f"{author_m.group(1)}_{shortcode}"

    # 1a. Rich JSON node (handles full carousels!)
    node = _find_shortcode_media_in_text(page_html)
    if node:
        items = _extract_from_json_node(node)
        if items:
            log(f"[IG-Embed] JSON üzerinden {len(items)} medya öğesi bulundu.")
            return items, title

    # 1b. Direct display_url regex in escaped/unescaped HTML
    seen: set[str] = set()
    video_urls = re.findall(r'"video_url"\s*:\s*"(https?:[^"]+)"', page_html)
    for vu in video_urls:
        clean = _unescape_ig_url(vu)
        if clean not in seen and "cdninstagram" in clean or "fbcdn" in clean:
            seen.add(clean)
            items.append((clean, ".mp4"))

    display_urls = re.findall(r'"display_url"\s*:\s*"(https?:[^"]+)"', page_html)
    for du in display_urls:
        clean = _unescape_ig_url(du)
        if clean not in seen:
            seen.add(clean)
            items.append((clean, ".jpg"))

    if items:
        log(f"[IG-Embed] display_url üzerinden {len(items)} medya öğesi bulundu.")
        return items, title

    # 1c. EmbeddedMediaImage <img class="EmbeddedMediaImage" ... src="...">
    img_matches = re.findall(
        r'<img[^>]+class=["\'][^"\']*EmbeddedMediaImage[^"\']*["\'][^>]+>',
        page_html,
        re.IGNORECASE,
    )
    for tag in img_matches:
        srcset_m = re.search(r'srcset=["\']([^"\']+)["\']', tag, re.IGNORECASE)
        chosen = ""
        if srcset_m:
            candidates = []
            for part in html.unescape(srcset_m.group(1)).split(","):
                tokens = part.strip().split()
                if not tokens:
                    continue
                u = tokens[0]
                w = 0
                if len(tokens) > 1 and tokens[1].endswith("w"):
                    try:
                        w = int(tokens[1][:-1])
                    except ValueError:
                        w = 0
                candidates.append((w, u))
            if candidates:
                candidates.sort(key=lambda x: x[0], reverse=True)
                chosen = candidates[0][1]
        if not chosen:
            src_m = re.search(r'src=["\']([^"\']+)["\']', tag, re.IGNORECASE)
            if src_m:
                chosen = html.unescape(src_m.group(1))
        if chosen and chosen not in seen:
            seen.add(chosen)
            items.append((chosen, ".jpg"))

    if items:
        log(f"[IG-Embed] HTML img üzerinden {len(items)} görsel bulundu.")
        return items, title

    # 1d. Standard og:image / og:video fallback from regular page
    og_resp = requests.get(
        f"https://www.instagram.com/p/{shortcode}/",
        headers={"User-Agent": MOBILE_UA, "Accept-Language": "en-US,en;q=0.9"},
        timeout=15,
    )
    if og_resp.status_code == 200:
        og_html = og_resp.text
        og_title = re.search(r'<meta[^>]+property=["\']og:title["\'][^>]+content=["\']([^"\']+)["\']', og_html)
        if og_title:
            title = _sanitize_filename(html.unescape(og_title.group(1)), 60) + f"_{shortcode}"
        for prop, ext in (("og:video", ".mp4"), ("og:image", ".jpg")):
            for m in re.finditer(
                rf'<meta[^>]+property=["\']{prop}["\'][^>]+content=["\']([^"\']+)["\']',
                og_html,
            ):
                u = html.unescape(m.group(1))
                if u and u not in seen and "static.cdninstagram.com" not in u:
                    seen.add(u)
                    items.append((u, ext))
        if items:
            log(f"[IG-OG] Meta etiketlerinden {len(items)} medya öğesi bulundu.")

    return items, title


def _layer_instaloader_download(
    shortcode: str,
    output_dir: Path,
    cookie_file: str,
    photos_only: bool,
    log: LogFn,
    progress: ProgressFn,
    cancel_event: Optional[threading.Event] = None,
) -> tuple[list[str], str]:
    """Layer 2: Use Instaloader to fetch full-resolution single/carousel media."""
    import instaloader  # type: ignore

    loader = instaloader.Instaloader(
        download_videos=not photos_only,
        download_video_thumbnails=False,
        download_geotags=False,
        download_comments=False,
        save_metadata=False,
        compress_json=False,
        quiet=True,
    )
    loader.context.user_agent = DESKTOP_UA

    # Optional Netscape cookies.txt loading
    if cookie_file and Path(cookie_file).exists():
        try:
            import http.cookiejar

            cj = http.cookiejar.MozillaCookieJar(cookie_file)
            cj.load(ignore_discard=True, ignore_expires=True)
            for cookie in cj:
                if "instagram.com" in cookie.domain:
                    loader.context._session.cookies.set_cookie(cookie)
            log("[Instaloader] Çerez dosyası yüklendi.")
        except Exception as exc:
            log(f"[Instaloader] Çerez yüklenemedi: {exc}")

    log(f"[Instaloader] Gönderi analiz ediliyor ({shortcode})...")
    post = instaloader.Post.from_shortcode(loader.context, shortcode)
    owner = post.owner_username or "instagram"
    base_name = _sanitize_filename(f"{owner}_{shortcode}")
    saved: list[str] = []

    items: list[tuple[str, str]] = []
    if post.typename == "GraphSidecar":
        for node in post.get_sidecar_nodes():
            if node.is_video:
                if not photos_only and node.video_url:
                    items.append((node.video_url, ".mp4"))
                elif photos_only and node.display_url:
                    items.append((node.display_url, ".jpg"))
            elif node.display_url:
                items.append((node.display_url, ".jpg"))
    elif post.is_video:
        if not photos_only and post.video_url:
            items.append((post.video_url, ".mp4"))
        elif photos_only and post.url:
            items.append((post.url, ".jpg"))
    else:
        items.append((post.url, ".jpg"))

    if not items:
        return [], base_name

    session = requests.Session()
    total = len(items)
    for idx, (m_url, ext) in enumerate(items, 1):
        if cancel_event and cancel_event.is_set():
            break
        suffix = f"_{idx:02d}" if total > 1 else ""
        stem = output_dir / f"{base_name}{suffix}"
        path = _download_binary(session, m_url, stem, default_ext=ext, cancel_event=cancel_event)
        if path:
            saved.append(str(path))
            log(f"[Instaloader] Kaydedildi ({idx}/{total}): {path.name}")
        progress(idx / total, f"Instagram indiriliyor ({idx}/{total})")

    return saved, base_name


def _layer_gallery_dl_download(
    url: str,
    output_dir: Path,
    cookie_source: str,
    cookie_file: str,
    log: LogFn,
    progress: ProgressFn,
    cancel_event: Optional[threading.Event] = None,
) -> tuple[list[str], str]:
    """Layer 3: Use gallery-dl in-process to download photos/carousels (inherits truststore SSL)."""
    import sys

    if cancel_event and cancel_event.is_set():
        return [], "instagram_gallery"

    before = {p.resolve() for p in output_dir.rglob("*") if p.is_file()}
    try:
        import gallery_dl  # type: ignore
        import gallery_dl.config as gdl_cfg  # type: ignore

        gdl_cfg.load()
        gdl_cfg.set(("extractor",), "base-directory", str(output_dir))
        gdl_cfg.set(("extractor",), "directory", [])
        gdl_cfg.set(("extractor",), "filename", "{username|author|category}_{id}_{num:>02}.{extension}")
        if cookie_source == "file" and cookie_file and Path(cookie_file).exists():
            gdl_cfg.set(("extractor",), "cookies", cookie_file)
        elif cookie_source in ("chrome", "edge", "firefox", "opera", "brave"):
            gdl_cfg.set(("extractor",), "cookies-from-browser", cookie_source)

        log("[gallery-dl] İndirme başlatılıyor...")
        progress(0.5, "gallery-dl ile medya çekiliyor...")
        old_argv = sys.argv[:]
        try:
            sys.argv = ["gallery-dl", "--no-part", "--dest", str(output_dir), url]
            gallery_dl.main()
        except SystemExit:
            pass
        finally:
            sys.argv = old_argv

        after = {p.resolve() for p in output_dir.rglob("*") if p.is_file()}
        new_files = sorted(str(p) for p in (after - before))
        if new_files:
            progress(1.0, f"{len(new_files)} dosya indirildi.")
            for f in new_files:
                log(f"[gallery-dl] Kaydedildi: {Path(f).name}")
        return new_files, "instagram_gallery"
    except Exception as exc:
        log(f"[gallery-dl] Hata: {exc}")
        return [], "instagram_gallery"


def download_instagram_media(
    url: str,
    output_dir: Path,
    photos_only: bool = False,
    cookie_source: str = "none",
    cookie_file: str = "",
    log: Optional[LogFn] = None,
    progress: Optional[ProgressFn] = None,
    cancel_event: Optional[threading.Event] = None,
) -> tuple[list[str], str]:
    """Download Instagram photos, carousels, or videos using multi-layer fallbacks.

    Returns (list_of_saved_file_paths, title).
    """
    _log = log or (lambda _m: None)
    _prog = progress or (lambda _v, _m: None)
    output_dir.mkdir(parents=True, exist_ok=True)

    shortcode = extract_shortcode(url)
    title = f"instagram_{shortcode or 'media'}"

    # --- Layer 1: Embed Captioned Extractor (fast, no login needed for public posts) ---
    if shortcode:
        try:
            _prog(0.1, "Instagram görselleri taranıyor (Katman 1: Embed)...")
            items, found_title = _layer_embed_extract(shortcode, _log)
            if found_title:
                title = found_title
            if photos_only:
                img_items = [x for x in items if x[1].lower() in (".jpg", ".jpeg", ".png", ".webp")]
                if img_items:
                    items = img_items

            if items:
                session = requests.Session()
                saved: list[str] = []
                total = len(items)
                base_name = _sanitize_filename(title)
                for idx, (m_url, ext) in enumerate(items, 1):
                    if cancel_event and cancel_event.is_set():
                        return saved, title
                    suffix = f"_{idx:02d}" if total > 1 else ""
                    stem = output_dir / f"{base_name}{suffix}"
                    try:
                        out = _download_binary(
                            session, m_url, stem, default_ext=ext, cancel_event=cancel_event
                        )
                        if out:
                            saved.append(str(out))
                            _log(f"[IG-Embed] Kaydedildi ({idx}/{total}): {out.name}")
                    except Exception as dl_exc:
                        _log(f"[IG-Embed] Öğe {idx} indirilemedi: {dl_exc}")
                    _prog(idx / total, f"Instagram indiriliyor ({idx}/{total})")

                if saved:
                    return saved, title
        except Exception as exc:
            _log(f"[IG-Embed] Hata: {exc}")

    # --- Layer 2: Instaloader (great for carousels & full resolution) ---
    if shortcode and not (cancel_event and cancel_event.is_set()):
        try:
            _prog(0.35, "Instagram deneniyor (Katman 2: Instaloader)...")
            saved, found_title = _layer_instaloader_download(
                shortcode=shortcode,
                output_dir=output_dir,
                cookie_file=cookie_file if cookie_source == "file" else "",
                photos_only=photos_only,
                log=_log,
                progress=_prog,
                cancel_event=cancel_event,
            )
            if saved:
                return saved, found_title
        except Exception as exc:
            _log(f"[Instaloader] Başarısız: {exc}")

    # --- Layer 3: gallery-dl (supports profiles, carousels, cookies-from-browser) ---
    if not (cancel_event and cancel_event.is_set()):
        try:
            _prog(0.6, "Instagram deneniyor (Katman 3: gallery-dl)...")
            saved, found_title = _layer_gallery_dl_download(
                url=url,
                output_dir=output_dir,
                cookie_source=cookie_source,
                cookie_file=cookie_file,
                log=_log,
                progress=_prog,
                cancel_event=cancel_event,
            )
            if saved:
                return saved, found_title
        except Exception as exc:
            _log(f"[gallery-dl] Başarısız: {exc}")

    return [], title
