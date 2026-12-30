"""Pro utility engines for ExDownloader v4.1:
- FFmpeg converter (MP3, M4A, WAV, GIF, Compressed MP4, Target Size: 16/25/50 MB)
- Audio loudness normalization (loudnorm)
- Video mute, add/replace audio track, concat two videos, burn-in subtitles (hardsub)
- ZIP packager for batch/profile downloads
- Windows desktop shortcut creator (.lnk)
- Instagram HD Profile Picture (PP) & Stories downloader
- Optional offline Whisper transcription hook
- One-click standalone yt-dlp.exe updater
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import threading
import zipfile
from pathlib import Path
from typing import Callable, Optional

import requests

try:
    import truststore  # type: ignore

    truststore.inject_into_ssl()
except Exception:
    pass

LogFn = Callable[[str], None]
ProgressFn = Callable[[float, str], None]

YTDLP_RELEASE_URL = "https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp.exe"
_NO_WINDOW = 0x08000000 if hasattr(subprocess, "CREATE_NO_WINDOW") else 0


def parse_timestamp(raw: str) -> Optional[float]:
    text = raw.strip()
    if not text:
        return None
    if not re.fullmatch(r"\d+(?::\d{1,2}){0,2}", text):
        raise ValueError(f"Geçersiz zaman formatı: '{text}' (ör. 01:20 veya 00:01:20)")
    parts = [int(p) for p in text.split(":")]
    if len(parts) == 1:
        return float(parts[0])
    if len(parts) == 2:
        return float(parts[0] * 60 + parts[1])
    return float(parts[0] * 3600 + parts[1] * 60 + parts[2])


def _unique_path(base_dir: Path, stem: str, suffix: str) -> Path:
    out = base_dir / f"{stem}{suffix}"
    counter = 1
    while out.exists():
        out = base_dir / f"{stem}_{counter}{suffix}"
        counter += 1
    return out


def _run_ffmpeg(
    cmd: list[str],
    out_path: Path,
    log: LogFn,
    progress: ProgressFn,
    cancel_event: Optional[threading.Event] = None,
) -> Path:
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=_NO_WINDOW,
    )
    assert proc.stdout is not None
    for line in proc.stdout:
        if cancel_event and cancel_event.is_set():
            proc.terminate()
            out_path.unlink(missing_ok=True)
            raise RuntimeError("İşlem iptal edildi.")
        cleaned = line.strip()
        if cleaned:
            log(f"[FFmpeg] {cleaned}")

    code = proc.wait()
    if code != 0 or not out_path.exists():
        raise RuntimeError(f"FFmpeg işlemi başarısız oldu (kod {code}).")

    size_mb = out_path.stat().st_size / (1024 * 1024)
    progress(1.0, f"Tamamlandı: {out_path.name} ({size_mb:.2f} MB)")
    log(f"✅ Kaydedildi: {out_path} ({size_mb:.2f} MB)")
    return out_path


def get_media_duration(ffmpeg_exe: str, media_path: Path) -> float:
    """Return media duration in seconds by inspecting ffmpeg -i stderr."""
    try:
        res = subprocess.run(
            [ffmpeg_exe, "-hide_banner", "-i", str(media_path)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
            creationflags=_NO_WINDOW,
        )
        m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", res.stderr)
        if m:
            h, mn, s = int(m.group(1)), int(m.group(2)), float(m.group(3))
            return h * 3600 + mn * 60 + s
    except Exception:
        pass
    return 0.0


def convert_media_file(
    input_path: Path,
    target_format: str,  # mp3 | m4a | wav | gif | mp4_compressed | mp4_16mb | mp4_25mb | mp4_50mb
    output_dir: Path,
    ffmpeg_exe: str,
    start_time: str = "",
    end_time: str = "",
    normalize_audio: bool = False,
    gif_fps: int = 12,
    gif_width: int = 480,
    log: Optional[LogFn] = None,
    progress: Optional[ProgressFn] = None,
    cancel_event: Optional[threading.Event] = None,
) -> Path:
    _log = log or (lambda _m: None)
    _prog = progress or (lambda _v, _m: None)

    if not input_path.exists():
        raise FileNotFoundError(f"Dosya bulunamadı: {input_path}")
    if not ffmpeg_exe:
        raise RuntimeError("FFmpeg bulunamadı!")

    output_dir.mkdir(parents=True, exist_ok=True)
    start_s = parse_timestamp(start_time)
    end_s = parse_timestamp(end_time)
    if start_s is not None and end_s is not None and end_s <= start_s:
        raise ValueError("Bitiş zamanı başlangıç zamanından büyük olmalıdır.")

    ext_map = {
        "mp3": (".mp3", "_norm" if normalize_audio else ""),
        "m4a": (".m4a", "_norm" if normalize_audio else ""),
        "wav": (".wav", "_norm" if normalize_audio else ""),
        "gif": (".gif", ""),
        "mp4_compressed": (".mp4", "_kucultulmus"),
        "mp4_16mb": (".mp4", "_whatsapp16mb"),
        "mp4_25mb": (".mp4", "_discord25mb"),
        "mp4_50mb": (".mp4", "_50mb"),
    }
    if target_format not in ext_map:
        raise ValueError(f"Desteklenmeyen hedef format: {target_format}")
    suffix, tag = ext_map[target_format]
    out_path = _unique_path(output_dir, f"{input_path.stem}{tag}", suffix)

    cmd = [ffmpeg_exe, "-y", "-hide_banner", "-loglevel", "warning"]
    if start_s is not None:
        cmd += ["-ss", str(start_s)]
    cmd += ["-i", str(input_path)]
    if end_s is not None:
        cmd += ["-t", str(end_s - start_s)] if start_s is not None else ["-to", str(end_s)]

    af_norm = ["-af", "loudnorm=I=-16:TP=-1.5:LRA=11"] if normalize_audio else []

    if target_format == "mp3":
        cmd += ["-vn", *af_norm, "-c:a", "libmp3lame", "-b:a", "320k", str(out_path)]
    elif target_format == "m4a":
        cmd += ["-vn", *af_norm, "-c:a", "aac", "-b:a", "192k", str(out_path)]
    elif target_format == "wav":
        cmd += ["-vn", *af_norm, "-c:a", "pcm_s16le", str(out_path)]
    elif target_format == "gif":
        vf = f"fps={gif_fps},scale={gif_width}:-1:flags=lanczos,split[s0][s1];[s0]palettegen[p];[s1][p]paletteuse"
        cmd += ["-vf", vf, "-loop", "0", str(out_path)]
    elif target_format == "mp4_compressed":
        cmd += [
            *af_norm,
            "-c:v", "libx264", "-crf", "28", "-preset", "veryfast",
            "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart",
            str(out_path),
        ]
    else:
        # Target file size mode (16 MB / 25 MB / 50 MB)
        target_mb = {"mp4_16mb": 14.5, "mp4_25mb": 23.0, "mp4_50mb": 47.0}[target_format]
        total_dur = get_media_duration(ffmpeg_exe, input_path)
        if end_s is not None or start_s is not None:
            eff_start = start_s or 0.0
            eff_end = end_s if end_s is not None else total_dur
            dur = max(1.0, eff_end - eff_start)
        else:
            dur = max(1.0, total_dur or 60.0)
        audio_kbps = 96
        total_kbps = int((target_mb * 8192) / dur)
        video_kbps = max(150, total_kbps - audio_kbps)
        _log(f"Hedef boyut sıkıştırma: ~{target_mb:.1f} MB | Süre: {dur:.1f}s | Video bitrate: {video_kbps} kbps")
        cmd += [
            *af_norm,
            "-c:v", "libx264", "-b:v", f"{video_kbps}k", "-maxrate", f"{int(video_kbps * 1.25)}k",
            "-bufsize", f"{int(video_kbps * 2)}k", "-preset", "veryfast",
            "-c:a", "aac", "-b:a", f"{audio_kbps}k", "-movflags", "+faststart",
            str(out_path),
        ]

    _log(f"FFmpeg dönüştürme başladı: {input_path.name} -> {out_path.name}")
    _prog(0.25, f"Dönüştürülüyor: {out_path.name}")
    return _run_ffmpeg(cmd, out_path, _log, _prog, cancel_event)


def mute_video(
    input_path: Path,
    output_dir: Path,
    ffmpeg_exe: str,
    log: Optional[LogFn] = None,
    progress: Optional[ProgressFn] = None,
    cancel_event: Optional[threading.Event] = None,
) -> Path:
    _log = log or (lambda _m: None)
    _prog = progress or (lambda _v, _m: None)
    output_dir.mkdir(parents=True, exist_ok=True)
    out_path = _unique_path(output_dir, f"{input_path.stem}_sessiz", input_path.suffix or ".mp4")
    cmd = [ffmpeg_exe, "-y", "-hide_banner", "-loglevel", "warning", "-i", str(input_path), "-c:v", "copy", "-an", str(out_path)]
    _log(f"Ses kaldırılıyor: {input_path.name}")
    _prog(0.3, "Ses siliniyor...")
    return _run_ffmpeg(cmd, out_path, _log, _prog, cancel_event)


def add_or_replace_audio(
    video_path: Path,
    audio_path: Path,
    output_dir: Path,
    ffmpeg_exe: str,
    log: Optional[LogFn] = None,
    progress: Optional[ProgressFn] = None,
    cancel_event: Optional[threading.Event] = None,
) -> Path:
    _log = log or (lambda _m: None)
    _prog = progress or (lambda _v, _m: None)
    output_dir.mkdir(parents=True, exist_ok=True)
    out_path = _unique_path(output_dir, f"{video_path.stem}_sesli", ".mp4")
    cmd = [
        ffmpeg_exe, "-y", "-hide_banner", "-loglevel", "warning",
        "-i", str(video_path), "-i", str(audio_path),
        "-map", "0:v:0", "-map", "1:a:0",
        "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest",
        str(out_path),
    ]
    _log(f"Ses ekleniyor/değiştiriliyor: {video_path.name} + {audio_path.name}")
    _prog(0.3, "Ses birleştiriliyor...")
    return _run_ffmpeg(cmd, out_path, _log, _prog, cancel_event)


def concat_two_videos(
    video1: Path,
    video2: Path,
    output_dir: Path,
    ffmpeg_exe: str,
    log: Optional[LogFn] = None,
    progress: Optional[ProgressFn] = None,
    cancel_event: Optional[threading.Event] = None,
) -> Path:
    _log = log or (lambda _m: None)
    _prog = progress or (lambda _v, _m: None)
    output_dir.mkdir(parents=True, exist_ok=True)
    out_path = _unique_path(output_dir, f"{video1.stem}_birlestirilmis", ".mp4")
    # Safe filter concat (normalizes resolution/SAR/fps so mismatched videos join cleanly)
    vf = (
        "[0:v]scale=1280:720:force_original_aspect_ratio=decrease,pad=1280:720:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=30[v0];"
        "[1:v]scale=1280:720:force_original_aspect_ratio=decrease,pad=1280:720:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=30[v1];"
        "[v0][0:a][v1][1:a]concat=n=2:v=1:a=1[v][a]"
    )
    cmd = [
        ffmpeg_exe, "-y", "-hide_banner", "-loglevel", "warning",
        "-i", str(video1), "-i", str(video2),
        "-filter_complex", vf,
        "-map", "[v]", "-map", "[a]",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
        "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart",
        str(out_path),
    ]
    _log(f"2 video birleştiriliyor: {video1.name} + {video2.name}")
    _prog(0.3, "Videolar birleştiriliyor...")
    return _run_ffmpeg(cmd, out_path, _log, _prog, cancel_event)


def burn_subtitles(
    video_path: Path,
    sub_path: Path,
    output_dir: Path,
    ffmpeg_exe: str,
    log: Optional[LogFn] = None,
    progress: Optional[ProgressFn] = None,
    cancel_event: Optional[threading.Event] = None,
) -> Path:
    _log = log or (lambda _m: None)
    _prog = progress or (lambda _v, _m: None)
    output_dir.mkdir(parents=True, exist_ok=True)
    out_path = _unique_path(output_dir, f"{video_path.stem}_altyazili", ".mp4")
    # Escape Windows path for FFmpeg subtitles filter
    escaped = str(sub_path.resolve()).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")
    cmd = [
        ffmpeg_exe, "-y", "-hide_banner", "-loglevel", "warning",
        "-i", str(video_path),
        "-vf", f"subtitles='{escaped}'",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
        "-c:a", "copy", "-movflags", "+faststart",
        str(out_path),
    ]
    _log(f"Altyazı videoya gömülüyor: {sub_path.name}")
    _prog(0.3, "Altyazı işleniyor...")
    return _run_ffmpeg(cmd, out_path, _log, _prog, cancel_event)


def create_zip_bundle(files: list[str], out_dir: Path, prefix: str = "ExDownloader_Paket") -> Optional[Path]:
    from datetime import datetime

    existing = [Path(f) for f in files if Path(f).exists()]
    if not existing:
        return None
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    zip_path = _unique_path(out_dir, f"{prefix}_{stamp}", ".zip")
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        used: set[str] = set()
        for fp in existing:
            name = fp.name
            if name in used:
                name = f"{fp.stem}_{len(used)}{fp.suffix}"
            used.add(name)
            zf.write(fp, arcname=name)
    return zip_path


def create_desktop_shortcut(target_exe: Path, shortcut_name: str = "ExDownloader") -> Path:
    """Create a Windows desktop .lnk shortcut pointing to target_exe."""
    desktop = Path(os.path.join(os.path.expanduser("~"), "Desktop"))
    lnk_path = desktop / f"{shortcut_name}.lnk"
    ps_script = (
        f"$ws = New-Object -ComObject WScript.Shell; "
        f"$sc = $ws.CreateShortcut('{str(lnk_path)}'); "
        f"$sc.TargetPath = '{str(target_exe)}'; "
        f"$sc.WorkingDirectory = '{str(target_exe.parent)}'; "
        f"$sc.IconLocation = '{str(target_exe)},0'; "
        f"$sc.Save()"
    )
    res = subprocess.run(
        ["powershell", "-NoProfile", "-Command", ps_script],
        capture_output=True,
        text=True,
        creationflags=_NO_WINDOW,
    )
    if res.returncode != 0 or not lnk_path.exists():
        raise RuntimeError(f"Kısayol oluşturulamadı: {res.stderr.strip()}")
    return lnk_path


def transcribe_media_optional(
    input_path: Path,
    output_dir: Path,
    log: Optional[LogFn] = None,
) -> Path:
    """Use locally installed whisper CLI if available; otherwise raise honest guidance."""
    _log = log or (lambda _m: None)
    whisper_exe = shutil.which("whisper")
    if not whisper_exe:
        raise RuntimeError(
            "Yerel Whisper eklentisi kurulu değil (ana exe şişmesin diye gömülmedi).\n\n"
            "İstersen Python ortamına tek komutla kurabilirsin:\n"
            "pip install openai-whisper\n\n"
            "Kurulduktan sonra bu buton otomatik olarak .srt/.txt çıkarır."
        )
    output_dir.mkdir(parents=True, exist_ok=True)
    _log(f"Whisper ile metin/altyazı çıkarılıyor: {input_path.name}")
    res = subprocess.run(
        [whisper_exe, str(input_path), "--model", "base", "--output_dir", str(output_dir), "--output_format", "srt"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=_NO_WINDOW,
    )
    if res.returncode != 0:
        raise RuntimeError(f"Whisper hatası: {res.stderr[-400:]}")
    out_srt = output_dir / f"{input_path.stem}.srt"
    if not out_srt.exists():
        raise RuntimeError("Altyazı dosyası üretilemedi.")
    _log(f"✅ Altyazı oluşturuldu: {out_srt}")
    return out_srt


def get_external_ytdlp_path(app_dir: Path) -> Optional[Path]:
    p = app_dir / "yt-dlp.exe"
    return p if p.exists() and p.stat().st_size > 1_000_000 else None


def get_external_ytdlp_version(ytdlp_exe: Path) -> str:
    try:
        res = subprocess.run(
            [str(ytdlp_exe), "--version"],
            capture_output=True,
            text=True,
            timeout=10,
            creationflags=_NO_WINDOW,
        )
        return res.stdout.strip() if res.returncode == 0 else "Bilinmiyor"
    except Exception:
        return "Bilinmiyor"


def update_standalone_ytdlp(
    app_dir: Path,
    log: Optional[LogFn] = None,
    progress: Optional[ProgressFn] = None,
) -> tuple[Path, str]:
    _log = log or (lambda _m: None)
    _prog = progress or (lambda _v, _m: None)
    dest = app_dir / "yt-dlp.exe"
    tmp = app_dir / "yt-dlp.exe.tmp"

    _log(f"En güncel yt-dlp.exe indiriliyor: {YTDLP_RELEASE_URL}")
    _prog(0.1, "yt-dlp güncelleniyor...")
    with requests.get(YTDLP_RELEASE_URL, stream=True, timeout=60) as resp:
        resp.raise_for_status()
        total = int(resp.headers.get("Content-Length") or 0)
        done = 0
        with tmp.open("wb") as fh:
            for chunk in resp.iter_content(chunk_size=131072):
                if not chunk:
                    continue
                fh.write(chunk)
                done += len(chunk)
                if total:
                    _prog(min(0.95, done / total), f"yt-dlp indiriliyor... %{done * 100 / total:.0f}")

    if dest.exists():
        dest.unlink()
    tmp.rename(dest)
    ver = get_external_ytdlp_version(dest)
    _prog(1.0, f"yt-dlp güncellendi: v{ver}")
    _log(f"✅ Harici yt-dlp.exe güncellendi (sürüm: {ver}): {dest}")
    return dest, ver


def _load_ig_cookies(loader: object, cookie_source: str, cookie_file: str, log: LogFn) -> None:
    if cookie_source == "file" and cookie_file and Path(cookie_file).exists():
        import http.cookiejar

        cj = http.cookiejar.MozillaCookieJar(cookie_file)
        cj.load(ignore_discard=True, ignore_expires=True)
        for cookie in cj:
            if "instagram.com" in cookie.domain:
                loader.context._session.cookies.set_cookie(cookie)  # type: ignore[attr-defined]
        log("[Instaloader] Çerez dosyası yüklendi.")


def download_instagram_hd_pp(
    username: str,
    output_dir: Path,
    cookie_source: str = "none",
    cookie_file: str = "",
    log: Optional[LogFn] = None,
    progress: Optional[ProgressFn] = None,
) -> list[str]:
    _log = log or (lambda _m: None)
    _prog = progress or (lambda _v, _m: None)
    clean_user = username.strip().lstrip("@").split("/")[0].split("?")[0]
    target_dir = output_dir / "Instagram" / f"@{clean_user}_PP"
    target_dir.mkdir(parents=True, exist_ok=True)
    _prog(0.3, f"@{clean_user} HD profil fotoğrafı aranıyor...")

    try:
        import instaloader  # type: ignore

        loader = instaloader.Instaloader(quiet=True)
        _load_ig_cookies(loader, cookie_source, cookie_file, _log)
        profile = instaloader.Profile.from_username(loader.context, clean_user)
        pic_url = profile.profile_pic_url_hd or profile.profile_pic_url
        if pic_url:
            resp = requests.get(pic_url, timeout=20, headers={"User-Agent": "Mozilla/5.0"})
            resp.raise_for_status()
            out_path = _unique_path(target_dir, f"{clean_user}_HD_PP", ".jpg")
            out_path.write_bytes(resp.content)
            _log(f"✅ HD profil fotoğrafı kaydedildi: {out_path}")
            _prog(1.0, f"HD PP kaydedildi: {out_path.name}")
            return [str(out_path)]
    except Exception as exc:
        _log(f"[Instaloader PP] Hata: {exc} -> gallery-dl deneniyor...")

    from instagram_engine import _layer_gallery_dl_download

    saved, _ = _layer_gallery_dl_download(
        url=f"https://www.instagram.com/{clean_user}/",
        output_dir=target_dir,
        cookie_source=cookie_source,
        cookie_file=cookie_file,
        log=_log,
        progress=_prog,
    )
    return saved


def download_instagram_stories(
    username: str,
    output_dir: Path,
    cookie_source: str = "none",
    cookie_file: str = "",
    log: Optional[LogFn] = None,
    progress: Optional[ProgressFn] = None,
    cancel_event: Optional[threading.Event] = None,
) -> list[str]:
    _log = log or (lambda _m: None)
    _prog = progress or (lambda _v, _m: None)
    clean_user = username.strip().lstrip("@").split("/")[0].split("?")[0]
    target_dir = output_dir / "Instagram" / f"@{clean_user}_Stories"
    target_dir.mkdir(parents=True, exist_ok=True)
    _log(f"Instagram hikayeleri indiriliyor: @{clean_user} (genelde çerez gerektirir)")
    _prog(0.3, f"@{clean_user} hikayeleri taranıyor...")

    from instagram_engine import _layer_gallery_dl_download

    return _layer_gallery_dl_download(
        url=f"https://www.instagram.com/stories/{clean_user}/",
        output_dir=target_dir,
        cookie_source=cookie_source,
        cookie_file=cookie_file,
        log=_log,
        progress=_prog,
        cancel_event=cancel_event,
    )[0]


def download_profile_media(
    platform: str,  # Instagram | TikTok
    username: str,
    limit: int,
    output_dir: Path,
    profile_mode: str = "posts",  # posts | hd_pp | stories
    cookie_source: str = "none",
    cookie_file: str = "",
    log: Optional[LogFn] = None,
    progress: Optional[ProgressFn] = None,
    cancel_event: Optional[threading.Event] = None,
) -> list[str]:
    _log = log or (lambda _m: None)
    _prog = progress or (lambda _v, _m: None)
    clean_user = username.strip().lstrip("@").split("/")[0].split("?")[0]
    if not clean_user:
        raise ValueError("Lütfen geçerli bir kullanıcı adı girin.")

    if platform == "Instagram" and profile_mode == "hd_pp":
        return download_instagram_hd_pp(clean_user, output_dir, cookie_source, cookie_file, _log, _prog)
    if platform == "Instagram" and profile_mode == "stories":
        return download_instagram_stories(clean_user, output_dir, cookie_source, cookie_file, _log, _prog, cancel_event)

    target_dir = output_dir / platform / f"@{clean_user}"
    target_dir.mkdir(parents=True, exist_ok=True)
    _log(f"Profil indiriliyor: {platform} @{clean_user} (limit: {'Tümü' if limit == 0 else limit})")

    if platform == "Instagram":
        try:
            import instaloader  # type: ignore

            loader = instaloader.Instaloader(
                download_videos=True,
                download_video_thumbnails=False,
                download_geotags=False,
                download_comments=False,
                save_metadata=False,
                compress_json=False,
                quiet=True,
                dirname_pattern=str(target_dir),
            )
            _load_ig_cookies(loader, cookie_source, cookie_file, _log)
            profile = instaloader.Profile.from_username(loader.context, clean_user)
            before = {p.resolve() for p in target_dir.rglob("*") if p.is_file()}
            count = 0
            for post in profile.get_posts():
                if cancel_event and cancel_event.is_set():
                    break
                if limit > 0 and count >= limit:
                    break
                loader.download_post(post, target=clean_user)
                count += 1
                _prog(count / limit if limit > 0 else 0.5, f"@{clean_user} indiriliyor ({count})")
            after = {p.resolve() for p in target_dir.rglob("*") if p.is_file()}
            saved = sorted(str(p) for p in (after - before))
            if saved:
                _prog(1.0, f"@{clean_user}: {len(saved)} dosya indirildi.")
                return saved
        except Exception as exc:
            _log(f"[Instaloader] Profil hatası: {exc} -> gallery-dl deneniyor...")

        from instagram_engine import _layer_gallery_dl_download

        saved, _ = _layer_gallery_dl_download(
            url=f"https://www.instagram.com/{clean_user}/",
            output_dir=target_dir,
            cookie_source=cookie_source,
            cookie_file=cookie_file,
            log=_log,
            progress=_prog,
            cancel_event=cancel_event,
        )
        return saved

    import yt_dlp

    url = f"https://www.tiktok.com/@{clean_user}"
    before = {p.resolve() for p in target_dir.iterdir() if p.is_file()}
    ydl_opts: dict[str, object] = {
        "outtmpl": str(target_dir / "%(title).70s [%(id)s].%(ext)s"),
        "windowsfilenames": True,
        "quiet": True,
        "no_warnings": True,
        "ignoreerrors": True,
    }
    if limit > 0:
        ydl_opts["playlistend"] = limit
    if cookie_source == "file" and cookie_file and Path(cookie_file).exists():
        ydl_opts["cookiefile"] = cookie_file
    elif cookie_source in ("chrome", "edge", "firefox", "opera", "brave"):
        ydl_opts["cookiesfrombrowser"] = (cookie_source,)

    _prog(0.3, f"TikTok @{clean_user} taranıyor...")
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        ydl.download([url])

    after = {p.resolve() for p in target_dir.iterdir() if p.is_file()}
    saved = sorted(str(p) for p in (after - before))
    _prog(1.0, f"@{clean_user}: {len(saved)} dosya indirildi.")
    return saved
