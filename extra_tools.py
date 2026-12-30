"""v4.1 extra helper engines for ExDownloader:
- Smart messy-text URL extractor (mixed platforms, captions, commas, spaces)
- Lossless FFmpeg ID3/metadata editor
- Safe batch file renamer
- Pillow photo tools (WEBP/PNG -> JPG, resize, text watermark)
- Download statistics & Gallery scanner
"""

from __future__ import annotations

import csv
import re
import subprocess
from collections import Counter
from pathlib import Path
from typing import Any, Optional

from PIL import Image, ImageDraw, ImageFont

from downloader_core import detect_platform

_NO_WINDOW = 0x08000000 if hasattr(subprocess, "CREATE_NO_WINDOW") else 0

URL_RE = re.compile(r"https?://[^\s<>\"'\]\[(){},;]+", re.IGNORECASE)
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}


def extract_urls_from_text(raw: str) -> list[str]:
    """Extract all valid HTTP/HTTPS URLs from messy/mixed text, preserving order."""
    seen: set[str] = set()
    result: list[str] = []
    for match in URL_RE.findall(raw or ""):
        cleaned = match.rstrip(".,;:!?)>\"'")
        if len(cleaned) < 10:
            continue
        key = cleaned.lower()
        if key not in seen:
            seen.add(key)
            result.append(cleaned)
    return result


def summarize_url_platforms(urls: list[str]) -> dict[str, int]:
    counts: Counter[str] = Counter()
    for u in urls:
        counts[detect_platform(u)] += 1
    return dict(counts.most_common())


def _unique_path(base_dir: Path, stem: str, suffix: str) -> Path:
    out = base_dir / f"{stem}{suffix}"
    counter = 1
    while out.exists():
        out = base_dir / f"{stem}_{counter}{suffix}"
        counter += 1
    return out


def edit_audio_metadata(
    input_path: Path,
    output_dir: Path,
    ffmpeg_exe: str,
    title: str = "",
    artist: str = "",
    album: str = "",
    year: str = "",
) -> Path:
    """Losslessly update ID3/MP4 tags on an audio/video file via FFmpeg."""
    if not input_path.exists():
        raise FileNotFoundError(f"Dosya bulunamadı: {input_path}")
    output_dir.mkdir(parents=True, exist_ok=True)
    out_path = _unique_path(output_dir, f"{input_path.stem}_etiketli", input_path.suffix)
    cmd = [ffmpeg_exe, "-y", "-hide_banner", "-loglevel", "warning", "-i", str(input_path), "-c", "copy"]
    if title.strip():
        cmd += ["-metadata", f"title={title.strip()}"]
    if artist.strip():
        cmd += ["-metadata", f"artist={artist.strip()}"]
    if album.strip():
        cmd += ["-metadata", f"album={album.strip()}"]
    if year.strip():
        cmd += ["-metadata", f"date={year.strip()}"]
    cmd.append(str(out_path))
    res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", creationflags=_NO_WINDOW)
    if res.returncode != 0 or not out_path.exists():
        raise RuntimeError(f"Metadata güncellenemedi: {res.stderr.strip()}")
    return out_path


def batch_rename_files(
    folder: Path,
    prefix: str,
    start_num: int = 1,
) -> list[tuple[str, str]]:
    """Safely rename all files in a folder to '<prefix>_001.<ext>'."""
    if not folder.exists() or not folder.is_dir():
        raise FileNotFoundError(f"Klasör bulunamadı: {folder}")
    safe_prefix = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", prefix.strip()) or "Medya"
    files = sorted((p for p in folder.iterdir() if p.is_file()), key=lambda x: x.name.lower())
    renamed: list[tuple[str, str]] = []
    idx = start_num
    for fp in files:
        target = folder / f"{safe_prefix}_{idx:03d}{fp.suffix}"
        while target.exists() and target.resolve() != fp.resolve():
            idx += 1
            target = folder / f"{safe_prefix}_{idx:03d}{fp.suffix}"
        if target.resolve() != fp.resolve():
            fp.rename(target)
            renamed.append((fp.name, target.name))
        idx += 1
    return renamed


def convert_images_to_jpg(
    image_paths: list[Path],
    output_dir: Path,
    max_width: int = 0,
    quality: int = 92,
) -> list[Path]:
    """Convert WEBP/PNG/BMP/JPG images to JPG with optional max width resize."""
    output_dir.mkdir(parents=True, exist_ok=True)
    saved: list[Path] = []
    for p in image_paths:
        if not p.exists():
            continue
        with Image.open(p) as img:
            rgb = img.convert("RGB")
            if max_width > 0 and rgb.width > max_width:
                new_h = int(rgb.height * (max_width / rgb.width))
                rgb = rgb.resize((max_width, max(1, new_h)), Image.Resampling.LANCZOS)
            out_path = _unique_path(output_dir, f"{p.stem}_jpg", ".jpg")
            rgb.save(out_path, format="JPEG", quality=quality, optimize=True)
            saved.append(out_path)
    return saved


def apply_watermark_to_image(
    image_path: Path,
    output_dir: Path,
    text: str = "ExDownloader",
) -> Path:
    """Apply a clean translucent bottom-right text watermark onto an image."""
    if not image_path.exists():
        raise FileNotFoundError(f"Görsel bulunamadı: {image_path}")
    output_dir.mkdir(parents=True, exist_ok=True)
    with Image.open(image_path).convert("RGBA") as base:
        overlay = Image.new("RGBA", base.size, (0, 0, 0, 0))
        draw = ImageDraw.Draw(overlay)
        font_size = max(18, min(72, base.width // 22))
        font: ImageFont.ImageFont | ImageFont.FreeTypeFont
        try:
            font = ImageFont.truetype("arial.ttf", font_size)
        except Exception:
            font = ImageFont.load_default()
        label = text.strip() or "ExDownloader"
        bbox = draw.textbbox((0, 0), label, font=font)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        pad = max(12, base.width // 45)
        x = base.width - tw - pad
        y = base.height - th - pad
        # Subtle shadow + crisp white text
        draw.text((x + 2, y + 2), label, font=font, fill=(0, 0, 0, 150))
        draw.text((x, y), label, font=font, fill=(255, 255, 255, 200))
        merged = Image.alpha_composite(base, overlay).convert("RGB")
        out_path = _unique_path(output_dir, f"{image_path.stem}_filigran", ".jpg")
        merged.save(out_path, format="JPEG", quality=93)
        return out_path


def scan_gallery_images(download_dir: Path, limit: int = 200) -> list[Path]:
    if not download_dir.exists():
        return []
    imgs = [p for p in download_dir.rglob("*") if p.is_file() and p.suffix.lower() in IMAGE_EXTS]
    imgs.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return imgs[:limit]


def compute_download_stats(history: list[dict[str, Any]], download_dir: Path) -> dict[str, Any]:
    plat_counts: Counter[str] = Counter()
    total_files_hist = 0
    for item in history:
        plat = str(item.get("platform") or "Diğer")
        plat_counts[plat] += 1
        total_files_hist += int(item.get("count") or 0)

    disk_files = 0
    disk_bytes = 0
    if download_dir.exists():
        for p in download_dir.rglob("*"):
            if p.is_file():
                disk_files += 1
                try:
                    disk_bytes += p.stat().st_size
                except OSError:
                    pass

    return {
        "total_downloads": len(history),
        "total_files_history": total_files_hist,
        "disk_files": disk_files,
        "disk_mb": disk_bytes / (1024 * 1024),
        "platforms": dict(plat_counts.most_common()),
    }


def export_history_csv(history: list[dict[str, Any]], out_path: Path) -> Path:
    """Export download history to UTF-8 CSV (Excel-friendly with BOM)."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["Tarih", "Platform", "Tür", "Başlık", "URL", "Dosya Sayısı", "Dosyalar"])
        for item in history:
            writer.writerow([
                item.get("time", ""),
                item.get("platform", ""),
                item.get("media_type", ""),
                item.get("title", ""),
                item.get("url", ""),
                item.get("count", 0),
                " | ".join(item.get("files") or []),
            ])
    return out_path
