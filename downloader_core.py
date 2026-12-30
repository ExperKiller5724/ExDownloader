"""Unified media analyzer & downloader core for ExDownloader.

Supports:
- YouTube (videos, Shorts, playlists, MP3/M4A/WAV, subtitles, up to 4K via bundled ffmpeg)
- Instagram (videos, Reels, single photos, multi-photo carousels via instagram_engine)
- TikTok (watermark-free videos, audio, photo slideshows via gallery-dl fallback)
- 1000+ sites (X/Twitter, Reddit, Pinterest, Facebook, Twitch, SoundCloud, Vimeo, etc.)
"""

from __future__ import annotations

import os
import re
import shutil
import sys
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Optional

import yt_dlp

try:
    import truststore  # type: ignore

    truststore.inject_into_ssl()
except Exception:
    pass

from instagram_engine import _layer_gallery_dl_download, download_instagram_media

LogFn = Callable[[str], None]
ProgressFn = Callable[[float, str], None]


@dataclass
class MediaInfo:
    url: str
    platform: str
    title: str
    uploader: str = ""
    duration_text: str = ""
    thumbnail_url: str = ""
    media_type: str = "video"  # video | photo | carousel | playlist | audio | unknown
    qualities: list[str] = None  # type: ignore[assignment]
    is_playlist: bool = False
    playlist_count: int = 0

    def __post_init__(self) -> None:
        if self.qualities is None:
            self.qualities = ["En İyi", "1080p", "720p", "480p", "360p"]


@dataclass
class DownloadOptions:
    mode: str = "auto"  # auto | video | audio | photo
    quality: str = "En İyi"  # En İyi | 4K (2160p) | 1440p | 1080p | 720p | 480p | 360p
    video_format: str = "mp4"  # mp4 | mkv | webm
    audio_format: str = "mp3"  # mp3 | m4a | wav
    audio_bitrate: str = "320"  # 320 | 192 | 128
    download_subtitles: bool = False
    subtitle_lang: str = "tr,en"
    embed_thumbnail: bool = True
    allow_playlist: bool = False
    clip_start: str = ""
    clip_end: str = ""
    filename_template: str = "%(title).90s [%(id)s].%(ext)s"
    rate_limit_mbps: float = 0.0
    live_from_start: bool = False


class DownloadCancelled(Exception):
    pass


def get_ffmpeg_location() -> Optional[str]:
    """Locate bundled ffmpeg binary (PyInstaller _MEIPASS, imageio-ffmpeg, or system PATH)."""
    # 1. Bundled inside PyInstaller onefile temp dir
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidate = Path(meipass) / "ffmpeg.exe"
        if candidate.exists():
            return str(candidate)

    # 2. Next to executable / script
    base = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
    local_ff = base / "ffmpeg.exe"
    if local_ff.exists():
        return str(local_ff)

    # 3. System PATH
    sys_ff = shutil.which("ffmpeg")
    if sys_ff:
        return sys_ff

    # 4. imageio-ffmpeg fallback
    try:
        import imageio_ffmpeg  # type: ignore

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def detect_platform(url: str) -> str:
    u = url.lower().strip()
    if "instagram.com" in u or "instagr.am" in u:
        return "Instagram"
    if "tiktok.com" in u or "vm.tiktok.com" in u or "vt.tiktok.com" in u:
        return "TikTok"
    if "youtube.com" in u or "youtu.be" in u or "music.youtube.com" in u:
        return "YouTube"
    if "twitter.com" in u or "x.com" in u:
        return "X / Twitter"
    if "reddit.com" in u or "redd.it" in u:
        return "Reddit"
    if "pinterest.com" in u or "pin.it" in u:
        return "Pinterest"
    if "facebook.com" in u or "fb.watch" in u or "fb.com" in u:
        return "Facebook"
    if "twitch.tv" in u:
        return "Twitch"
    if "soundcloud.com" in u:
        return "SoundCloud"
    if "vimeo.com" in u:
        return "Vimeo"
    return "Diğer"


def _format_duration(seconds: Any) -> str:
    try:
        s = int(seconds)
    except (TypeError, ValueError):
        return ""
    if s <= 0:
        return ""
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    if h:
        return f"{h}:{m:02d}:{sec:02d}"
    return f"{m}:{sec:02d}"


def _format_bytes(num: Any) -> str:
    try:
        b = float(num)
    except (TypeError, ValueError):
        return ""
    for unit in ("B", "KB", "MB", "GB"):
        if b < 1024:
            return f"{b:.1f} {unit}"
        b /= 1024
    return f"{b:.1f} TB"


def _clean_ansi(text: str) -> str:
    return re.sub(r"\x1b\[[0-9;]*m", "", text)


def _detect_js_runtimes() -> dict[str, dict[str, Any]]:
    runtimes: dict[str, dict[str, Any]] = {}
    if shutil.which("deno"):
        runtimes["deno"] = {}
    elif shutil.which("node"):
        runtimes["node"] = {}
    return runtimes


def _apply_cookies(ydl_opts: dict[str, Any], cookie_source: str, cookie_file: str) -> None:
    if cookie_source == "file" and cookie_file and Path(cookie_file).exists():
        ydl_opts["cookiefile"] = cookie_file
    elif cookie_source in ("chrome", "edge", "firefox", "opera", "brave"):
        ydl_opts["cookiesfrombrowser"] = (cookie_source,)
    js_rt = _detect_js_runtimes()
    if js_rt:
        ydl_opts["js_runtimes"] = js_rt


def _quality_height(quality: str) -> Optional[int]:
    m = re.search(r"(\d{3,4})p", quality)
    return int(m.group(1)) if m else None


def analyze_url(
    url: str,
    cookie_source: str = "none",
    cookie_file: str = "",
) -> MediaInfo:
    """Analyze a URL and return metadata without downloading."""
    platform = detect_platform(url)

    # Instagram photo posts may not be recognized by yt-dlp
    if platform == "Instagram" and "/p/" in url.lower():
        try:
            from instagram_engine import _layer_embed_extract, extract_shortcode

            code = extract_shortcode(url)
            if code:
                items, ig_title = _layer_embed_extract(code, lambda _m: None)
                if items:
                    thumb = next((u for u, e in items if e in (".jpg", ".jpeg", ".png", ".webp")), "")
                    has_video = any(e == ".mp4" for _, e in items)
                    has_photo = any(e != ".mp4" for _, e in items)
                    m_type = "carousel" if len(items) > 1 else ("video" if has_video else "photo")
                    if has_photo and has_video:
                        m_type = "carousel"
                    return MediaInfo(
                        url=url,
                        platform=platform,
                        title=f"{ig_title} ({len(items)} öğe)" if len(items) > 1 else ig_title,
                        uploader="Instagram",
                        thumbnail_url=thumb,
                        media_type=m_type,
                        qualities=["En İyi"],
                    )
        except Exception:
            pass

    ydl_opts: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "extract_flat": "in_playlist",
        "skip_download": True,
        "socket_timeout": 20,
    }
    _apply_cookies(ydl_opts, cookie_source, cookie_file)

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)
            if not info:
                raise RuntimeError("Bilgi alınamadı.")
            if info.get("_type") == "playlist":
                entries = list(info.get("entries") or [])
                first_thumb = ""
                if entries and isinstance(entries[0], dict):
                    first_thumb = entries[0].get("thumbnail", "") or ""
                return MediaInfo(
                    url=url,
                    platform=platform,
                    title=info.get("title") or "Oynatma Listesi",
                    uploader=info.get("uploader") or platform,
                    thumbnail_url=first_thumb,
                    media_type="playlist",
                    is_playlist=True,
                    playlist_count=len(entries),
                    qualities=["En İyi", "4K (2160p)", "1440p", "1080p", "720p", "480p", "360p"],
                )

            heights: set[int] = set()
            for fmt in info.get("formats") or []:
                h = fmt.get("height")
                if isinstance(h, int) and h >= 240:
                    heights.add(h)
            qualities = ["En İyi"]
            for h in (2160, 1440, 1080, 720, 480, 360):
                if any(abs(x - h) <= 40 or x >= h for x in heights):
                    label = "4K (2160p)" if h == 2160 else f"{h}p"
                    if label not in qualities:
                        qualities.append(label)
            if len(qualities) == 1:
                qualities = ["En İyi", "1080p", "720p", "480p"]

            return MediaInfo(
                url=url,
                platform=platform,
                title=info.get("title") or "Medya",
                uploader=info.get("uploader") or info.get("channel") or platform,
                duration_text=_format_duration(info.get("duration")),
                thumbnail_url=info.get("thumbnail") or "",
                media_type="video",
                qualities=qualities,
            )
    except Exception:
        # Fallback minimal info so user can still attempt download
        return MediaInfo(
            url=url,
            platform=platform,
            title=f"{platform} Medya Bağlantısı",
            uploader=platform,
            media_type="photo" if (platform == "Instagram" and "/p/" in url.lower()) else "unknown",
            qualities=["En İyi", "1080p", "720p", "480p"],
        )


def _target_folder(base_dir: Path, platform: str, organize: bool) -> Path:
    if organize:
        safe = re.sub(r"[^A-Za-z0-9_-]", "", platform) or "Diger"
        folder = base_dir / safe
    else:
        folder = base_dir
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def download_media(
    url: str,
    options: DownloadOptions,
    base_download_dir: Path,
    organize_by_platform: bool = True,
    cookie_source: str = "none",
    cookie_file: str = "",
    log: Optional[LogFn] = None,
    progress: Optional[ProgressFn] = None,
    cancel_event: Optional[threading.Event] = None,
) -> tuple[list[str], str, str, str]:
    """Download media from any supported URL.

    Returns: (saved_files, title, platform, media_type)
    """
    _log = log or (lambda _m: None)
    _prog = progress or (lambda _v, _m: None)

    platform = detect_platform(url)
    out_dir = _target_folder(base_download_dir, platform, organize_by_platform)
    u_low = url.lower()

    _log(f"Platform algılandı: {platform} | Mod: {options.mode}")
    _log(f"Kayıt klasörü: {out_dir}")

    # 1. Explicit Photo mode (any platform)
    if options.mode == "photo":
        if platform == "Instagram":
            files, title = download_instagram_media(
                url=url,
                output_dir=out_dir,
                photos_only=True,
                cookie_source=cookie_source,
                cookie_file=cookie_file,
                log=_log,
                progress=_prog,
                cancel_event=cancel_event,
            )
            if files:
                return files, title, platform, "photo"
        else:
            files, title = _layer_gallery_dl_download(
                url=url,
                output_dir=out_dir,
                cookie_source=cookie_source,
                cookie_file=cookie_file,
                log=_log,
                progress=_prog,
                cancel_event=cancel_event,
            )
            if files:
                return files, title, platform, "photo"
        raise RuntimeError(
            "Fotoğraf indirilemedi. Gönderi gizli olabilir veya platform giriş çerezi isteyebilir (Ayarlar > Çerezler)."
        )

    # 2. Instagram auto mode on /p/ posts: use multi-layer Instagram engine first!
    #    (Because yt-dlp fails on photo-only and mixed carousels.)
    if platform == "Instagram" and options.mode == "auto" and ("/p/" in u_low or "/share/" in u_low):
        _log("Instagram gönderisi algılandı, çok katmanlı foto/galeri motoru çalıştırılıyor...")
        files, title = download_instagram_media(
            url=url,
            output_dir=out_dir,
            photos_only=False,
            cookie_source=cookie_source,
            cookie_file=cookie_file,
            log=_log,
            progress=_prog,
            cancel_event=cancel_event,
        )
        if files:
            m_type = "carousel" if len(files) > 1 else ("video" if files[0].lower().endswith(".mp4") else "photo")
            return files, title, platform, m_type
        _log("Instagram foto motoru dosya döndürmedi, yt-dlp ile deneniyor...")

    # 3. TikTok photo slideshow URLs (/photo/)
    if platform == "TikTok" and "/photo/" in u_low and options.mode != "audio":
        _log("TikTok fotoğraf slaytı algılandı, gallery-dl çalıştırılıyor...")
        files, title = _layer_gallery_dl_download(
            url=url,
            output_dir=out_dir,
            cookie_source=cookie_source,
            cookie_file=cookie_file,
            log=_log,
            progress=_prog,
            cancel_event=cancel_event,
        )
        if files:
            return files, title, platform, "photo"

    # 4. Primary yt-dlp engine (YouTube, TikTok video, Instagram Reels, X, Reddit, 1000+ sites)
    ffmpeg_exe = get_ffmpeg_location()
    if ffmpeg_exe:
        _log(f"FFmpeg hazır: {Path(ffmpeg_exe).name}")
    else:
        _log("Uyarı: FFmpeg bulunamadı; bazı yüksek çözünürlüklü birleştirmeler sınırlı olabilir.")

    saved_files: list[str] = []
    final_title = ""

    class _YdlLogger:
        def debug(self, msg: str) -> None:
            if msg.startswith("[download]"):
                return
            cleaned = _clean_ansi(msg).strip()
            if cleaned:
                _log(cleaned)

        def warning(self, msg: str) -> None:
            cleaned = _clean_ansi(msg).strip()
            if cleaned and "Deprecated" not in cleaned:
                _log(f"Uyarı: {cleaned}")

        def error(self, msg: str) -> None:
            cleaned = _clean_ansi(msg).strip()
            if cleaned:
                _log(f"Hata: {cleaned}")

    def _progress_hook(d: dict[str, Any]) -> None:
        if cancel_event and cancel_event.is_set():
            raise DownloadCancelled("Kullanıcı tarafından iptal edildi.")
        status = d.get("status")
        if status == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            downloaded = d.get("downloaded_bytes") or 0
            pct = (downloaded / total) if total else 0.0
            speed = _format_bytes(d.get("speed")) + "/s" if d.get("speed") else ""
            eta = f"{int(d['eta'])}s" if isinstance(d.get("eta"), (int, float)) else ""
            size_txt = f"{_format_bytes(downloaded)} / {_format_bytes(total)}" if total else _format_bytes(downloaded)
            parts = [f"%{pct * 100:.1f}"]
            if size_txt:
                parts.append(size_txt)
            if speed:
                parts.append(speed)
            if eta:
                parts.append(f"ETA {eta}")
            _prog(min(max(pct, 0.0), 0.99), "  •  ".join(parts))
        elif status == "finished":
            fn = d.get("filename")
            if fn and fn not in saved_files:
                saved_files.append(fn)
            _prog(0.99, "İşleniyor / birleştiriliyor...")

    def _postprocessor_hook(d: dict[str, Any]) -> None:
        if d.get("status") == "finished":
            info = d.get("info_dict") or {}
            fp = info.get("filepath")
            if fp and Path(fp).exists() and fp not in saved_files:
                saved_files.append(fp)

    tmpl = (options.filename_template or "%(title).90s [%(id)s].%(ext)s").strip()
    if "%(ext)s" not in tmpl:
        tmpl = f"{tmpl}.%(ext)s"

    ydl_opts: dict[str, Any] = {
        "outtmpl": str(out_dir / tmpl),
        "windowsfilenames": True,
        "noplaylist": not options.allow_playlist,
        "logger": _YdlLogger(),
        "progress_hooks": [_progress_hook],
        "postprocessor_hooks": [_postprocessor_hook],
        "retries": 5,
        "fragment_retries": 5,
        "socket_timeout": 30,
        "quiet": True,
        "no_warnings": False,
        "geo_bypass": True,
    }
    if ffmpeg_exe:
        ydl_opts["ffmpeg_location"] = ffmpeg_exe
    if options.rate_limit_mbps and options.rate_limit_mbps > 0:
        ydl_opts["ratelimit"] = int(options.rate_limit_mbps * 1024 * 1024)
        _log(f"Hız limiti aktif: {options.rate_limit_mbps:.1f} MB/s")
    if options.live_from_start:
        ydl_opts["live_from_start"] = True
        _log("Canlı yayın kayıt modu aktif (--live-from-start).")
    _apply_cookies(ydl_opts, cookie_source, cookie_file)

    # Optional clip / trim range (FFmpeg)
    clip_s = (options.clip_start or "").strip()
    clip_e = (options.clip_end or "").strip()
    if (clip_s or clip_e) and options.mode != "photo":
        from tools_engine import parse_timestamp
        from yt_dlp.utils import download_range_func

        start_val = parse_timestamp(clip_s) if clip_s else 0.0
        end_val = parse_timestamp(clip_e) if clip_e else float("inf")
        if end_val <= (start_val or 0.0):
            raise ValueError("Kırpma bitiş zamanı başlangıç zamanından büyük olmalıdır.")
        ydl_opts["download_ranges"] = download_range_func(None, [(start_val or 0.0, end_val)])
        ydl_opts["force_keyframes_at_cuts"] = True
        _log(f"Kesme/kırpma aktif: {clip_s or '00:00'} -> {clip_e or 'son'}")

    postprocessors: list[dict[str, Any]] = []

    if options.mode == "audio":
        ydl_opts["format"] = "bestaudio/best"
        postprocessors.append(
            {
                "key": "FFmpegExtractAudio",
                "preferredcodec": options.audio_format,
                "preferredquality": options.audio_bitrate if options.audio_format == "mp3" else "0",
            }
        )
        if options.embed_thumbnail and options.audio_format in ("mp3", "m4a"):
            ydl_opts["writethumbnail"] = True
            postprocessors.append({"key": "EmbedThumbnail"})
        m_type = "audio"
    else:
        height = _quality_height(options.quality)
        if ffmpeg_exe:
            if height:
                ydl_opts["format"] = (
                    f"bestvideo[height<={height}][ext=mp4]+bestaudio[ext=m4a]/"
                    f"bestvideo[height<={height}]+bestaudio/"
                    f"best[height<={height}]/best"
                )
            else:
                ydl_opts["format"] = (
                    "bestvideo[ext=mp4]+bestaudio[ext=m4a]/"
                    "bestvideo+bestaudio/best"
                )
            ydl_opts["merge_output_format"] = options.video_format
        else:
            if height:
                ydl_opts["format"] = f"best[height<={height}]/best"
            else:
                ydl_opts["format"] = "best"

        if options.download_subtitles:
            ydl_opts["writesubtitles"] = True
            ydl_opts["writeautomaticsub"] = True
            ydl_opts["subtitleslangs"] = [
                x.strip() for x in options.subtitle_lang.split(",") if x.strip()
            ]
            ydl_opts["subtitlesformat"] = "srt/vtt/best"
        m_type = "video"

    if postprocessors:
        ydl_opts["postprocessors"] = postprocessors

    before_files = {p.resolve() for p in out_dir.iterdir() if p.is_file()}

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=True)
            if info:
                final_title = info.get("title") or final_title
                if info.get("_type") == "playlist":
                    m_type = "playlist"
    except DownloadCancelled:
        raise
    except Exception as exc:
        err_text = str(exc)
        _log(f"yt-dlp hatası: {err_text}")
        # Smart fallback for Instagram / TikTok / photo-only posts
        if platform == "Instagram" and not (cancel_event and cancel_event.is_set()):
            _log("Instagram yedek foto/medya motoruna geçiliyor...")
            files, ig_title = download_instagram_media(
                url=url,
                output_dir=out_dir,
                photos_only=False,
                cookie_source=cookie_source,
                cookie_file=cookie_file,
                log=_log,
                progress=_prog,
                cancel_event=cancel_event,
            )
            if files:
                return files, ig_title, platform, "photo"
        elif platform in ("TikTok", "Pinterest", "Reddit", "X / Twitter") and not (
            cancel_event and cancel_event.is_set()
        ):
            _log(f"{platform} için gallery-dl yedek motoruna geçiliyor...")
            files, g_title = _layer_gallery_dl_download(
                url=url,
                output_dir=out_dir,
                cookie_source=cookie_source,
                cookie_file=cookie_file,
                log=_log,
                progress=_prog,
                cancel_event=cancel_event,
            )
            if files:
                return files, g_title, platform, "photo"
        raise

    after_files = {p.resolve() for p in out_dir.iterdir() if p.is_file()}
    new_files = sorted(str(p) for p in (after_files - before_files) if not p.name.endswith((".part", ".ytdl")))
    existing_saved = [f for f in saved_files if Path(f).exists()]
    result_files = new_files if new_files else existing_saved

    # Filter out leftover .webp/.jpg thumbnails if an audio/video file exists
    media_exts = {".mp4", ".mkv", ".webm", ".mp3", ".m4a", ".wav", ".mov", ".flac", ".ogg"}
    primary_media = [f for f in result_files if Path(f).suffix.lower() in media_exts]
    if primary_media:
        result_files = primary_media

    if not final_title and result_files:
        final_title = Path(result_files[0]).stem

    _prog(1.0, "Tamamlandı!")
    return result_files, final_title or url, platform, m_type
