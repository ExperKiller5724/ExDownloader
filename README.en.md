# ⚡ ExDownloader — Portable Media Downloader & FFmpeg Studio

[🇹🇷 Türkçe](README.md) | **🇬🇧 English**

![Version](https://img.shields.io/badge/version-4.1.0-3b82f6)
![Platform](https://img.shields.io/badge/platform-Windows-0078d4)
![Python](https://img.shields.io/badge/python-3.12-3776ab)
![License](https://img.shields.io/badge/license-MIT-10b981)

An all-in-one, **100% portable single-EXE** Windows media downloader and FFmpeg studio for **Instagram** (photos, carousels, Reels, HD profile pictures, stories), **TikTok** (watermark-free videos & photo slideshows), **YouTube** (4K, Shorts, playlists, MP3, subtitles, live streams), and **1,000+ other sites**.

---

## Key Features

### Multi-Engine Downloading
- **Instagram (3-Layer Photo & Carousel Engine):**
  1. `embed/captioned` JSON/HTML extractor (public single photos & mixed carousels).
  2. `instaloader` (full-resolution sidecar/carousel fallback).
  3. `gallery-dl` (in-process with `truststore` Windows native SSL).
  - Also supports profile downloading (**Posts**, **HD Profile Picture**, and cookie-assisted **Stories**).
- **TikTok:** Watermark-free videos, audio extraction (MP3/M4A/WAV), and `/photo/` slideshows.
- **YouTube & 1,000+ Sites:** `Best / 4K / 1440p / 1080p / 720p / 480p / 360p`, MP4/MKV/WEBM, MP3 (320/192/128 kbps), M4A, WAV, subtitles, playlists, and live stream recording (`--live-from-start`).
- **Smart Messy-Text Batch Extraction:** Paste mixed Instagram, TikTok, and YouTube links anywhere inside captions, commas, quotes, or sentences — ExDownloader extracts, deduplicates, and downloads them in parallel (**1–3 workers**).
- **One-Click `yt-dlp` Updater:** Downloads the latest official `yt-dlp.exe` portably next to the app.

### Tools & FFmpeg Studio
- **Clip / Trim & Scheduler:** Download only a specific time range (`01:20 → 02:05`) or schedule a delayed start (`5 min – 1 hour`).
- **Converter:** `MP3 (320k)`, `M4A`, `WAV`, `GIF`, `MP4 (Compressed)`, and target-size compression (**WhatsApp `<16 MB`**, **Discord `<25 MB`**, **`50 MB` limit**).
- **Video & Audio Utilities:** Loudness normalization (`loudnorm`), Mute, Add/Replace audio track, Concat two videos, Burn-in subtitles (`.srt` / `.vtt`), and optional offline `Whisper` transcription hook.
- **Photo & File Utilities:** Batch `WEBP/PNG → JPG (1080px)`, text watermarking, lossless `MP3/M4A` ID3 tag editor, batch file renamer, and `ZIP` bundling.

### Usability
- **Built-in Gallery** (`◀ Prev / Next ▶`), **Stats Dashboard**, and **CSV History Export**.
- **Favorites / Channel Tracker** and **Duplicate Skip Archive**.
- **Clipboard Watcher**, **Drag & Drop** (`tkinterdnd2`), **Mini Mode (`Ctrl+M`)**, **System Tray** (`pystray`), and dismissible **Startup Feature Tour**.
- **TR / EN UI**, **Dark / Light / System** theme, and **6 accent colors**.
- **Native Windows SSL (`truststore`)** and automatic `Node.js / Deno` JS runtime detection.

---

## Download

Grab the ready-to-run portable executable from [**Releases**](https://github.com/ExperKiller5724/ExDownloader/releases/latest) — no installation required.

## Run from Source

```bash
git clone https://github.com/ExperKiller5724/ExDownloader.git
cd ExDownloader
pip install -r requirements.txt
python app.py
```

### Build Portable Single EXE

```bash
python make_icon.py
python build.py
```

Output: `dist/ExDownloader.exe` (FFmpeg bundled).

---

## CLI Mode

```bash
ExDownloader.exe --cli "https://www.instagram.com/p/XXXX/" --mode photo
ExDownloader.exe --cli "https://youtu.be/XXXX" --mode audio --out C:\Music
```

---

## Cookies Notice

Public links work without cookies. For login-gated Instagram posts, stories, or YouTube bot-verification prompts, you can optionally choose a `cookies.txt` file or browser (`Chrome / Edge / Firefox / Opera / Brave`) under **Settings → Cookies**.

## Disclaimer

For personal backup and publicly accessible media only. Please respect copyright and the terms of service of each platform.

## License

[MIT](LICENSE)
