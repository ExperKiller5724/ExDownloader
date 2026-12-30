"""Portable configuration, archive, and download history manager for Yüksel Çınar."""

from __future__ import annotations

import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

APP_NAME = "Yüksel Çınar"
APP_VERSION = "4.1.0"

FILENAME_TEMPLATES: dict[str, str] = {
    "Başlık [ID]": "%(title).90s [%(id)s].%(ext)s",
    "Tarih - Başlık": "%(upload_date>%Y-%m-%d)s - %(title).80s.%(ext)s",
    "Kanal - Başlık": "%(uploader).40s - %(title).80s.%(ext)s",
    "Sadece ID": "%(id)s.%(ext)s",
}


def get_app_dir() -> Path:
    """Return directory next to the executable (portable) or script."""
    if getattr(sys, "frozen", False):
        base = Path(sys.executable).resolve().parent
    else:
        base = Path(__file__).resolve().parent

    try:
        test_file = base / ".yc_write_test"
        test_file.write_text("ok", encoding="utf-8")
        test_file.unlink(missing_ok=True)
        return base
    except OSError:
        appdata = Path(os.environ.get("APPDATA", Path.home())) / APP_NAME
        appdata.mkdir(parents=True, exist_ok=True)
        return appdata


def get_resource_path(filename: str) -> Path:
    """Locate bundled resource inside PyInstaller _MEIPASS or project dir."""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        p = Path(meipass) / filename
        if p.exists():
            return p
    return Path(__file__).resolve().parent / filename


def get_default_download_dir() -> Path:
    downloads = Path.home() / "Downloads" / APP_NAME
    if not downloads.parent.exists():
        downloads = get_app_dir() / "Indirilenler"
    return downloads


def normalize_archive_key(url: str) -> str:
    """Normalize a URL into a stable duplicate-detection key."""
    u = url.strip().lower()
    u = re.sub(r"[#?].*$", "", u) if ("instagram.com" in u or "tiktok.com" in u) else u.split("#")[0]
    u = u.rstrip("/")
    return u


DEFAULT_CONFIG: dict[str, Any] = {
    "download_dir": str(get_default_download_dir()),
    "organize_by_platform": True,
    "default_mode": "auto",  # auto | video | audio | photo
    "default_quality": "En İyi",
    "default_video_format": "mp4",
    "default_audio_format": "mp3",
    "default_audio_bitrate": "320",
    "download_subtitles": False,
    "subtitle_lang": "tr,en",
    "embed_thumbnail": True,
    "allow_playlist": False,
    "cookie_source": "none",
    "cookie_file": "",
    "open_folder_after_download": False,
    "clipboard_watcher": False,
    "skip_duplicates": True,
    "minimize_to_tray": False,
    "parallel_downloads": 1,
    "filename_template_preset": "Başlık [ID]",
    "custom_filename_template": "%(title).90s [%(id)s].%(ext)s",
    "language": "tr",  # tr | en
    "theme_mode": "Koyu",  # Koyu | Açık | Sistem
    "accent_color": "Mavi",  # Mavi | Mor | Yeşil | Turuncu | Pembe | Kırmızı
    "rate_limit_mbps": 0,  # 0 = unlimited
    "show_welcome": True,
}


class ConfigManager:
    def __init__(self) -> None:
        self.app_dir = get_app_dir()
        self.config_path = self.app_dir / "yuksel_cinar_config.json"
        self.history_path = self.app_dir / "yuksel_cinar_history.json"
        self.archive_path = self.app_dir / "yuksel_cinar_archive.json"
        self.favorites_path = self.app_dir / "yuksel_cinar_favorites.json"
        self.config: dict[str, Any] = dict(DEFAULT_CONFIG)
        self.history: list[dict[str, Any]] = []
        self.archive: set[str] = set()
        self.favorites: list[dict[str, str]] = []
        self.load()

    def load(self) -> None:
        if self.config_path.exists():
            try:
                data = json.loads(self.config_path.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    merged = dict(DEFAULT_CONFIG)
                    merged.update(data)
                    self.config = merged
            except Exception:
                self.config = dict(DEFAULT_CONFIG)
        if self.history_path.exists():
            try:
                data = json.loads(self.history_path.read_text(encoding="utf-8"))
                if isinstance(data, list):
                    self.history = data
            except Exception:
                self.history = []
        if self.archive_path.exists():
            try:
                data = json.loads(self.archive_path.read_text(encoding="utf-8"))
                if isinstance(data, list):
                    self.archive = {str(x) for x in data}
            except Exception:
                self.archive = set()
        if self.favorites_path.exists():
            try:
                data = json.loads(self.favorites_path.read_text(encoding="utf-8"))
                if isinstance(data, list):
                    self.favorites = [x for x in data if isinstance(x, dict) and x.get("target")]
            except Exception:
                self.favorites = []

    def save(self) -> None:
        try:
            self.config_path.write_text(
                json.dumps(self.config, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except Exception:
            pass

    def get(self, key: str, default: Any = None) -> Any:
        return self.config.get(key, default)

    def set(self, key: str, value: Any) -> None:
        self.config[key] = value
        self.save()

    def get_active_template(self) -> str:
        preset = self.get("filename_template_preset", "Başlık [ID]")
        if preset == "Özel":
            custom = str(self.get("custom_filename_template", "")).strip()
            if custom:
                return custom if "%(ext)s" in custom else f"{custom}.%(ext)s"
        return FILENAME_TEMPLATES.get(preset, FILENAME_TEMPLATES["Başlık [ID]"])

    def is_archived(self, url: str) -> bool:
        return normalize_archive_key(url) in self.archive

    def mark_archived(self, url: str) -> None:
        self.archive.add(normalize_archive_key(url))
        try:
            self.archive_path.write_text(
                json.dumps(sorted(self.archive), ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except Exception:
            pass

    def clear_archive(self) -> None:
        self.archive.clear()
        try:
            self.archive_path.write_text("[]", encoding="utf-8")
        except Exception:
            pass

    def add_history(
        self,
        title: str,
        url: str,
        platform: str,
        media_type: str,
        files: list[str],
    ) -> None:
        entry = {
            "time": datetime.now().strftime("%Y-%m-%d %H:%M"),
            "title": title or url,
            "url": url,
            "platform": platform,
            "media_type": media_type,
            "files": files,
            "count": len(files),
        }
        self.history.insert(0, entry)
        self.history = self.history[:300]
        try:
            self.history_path.write_text(
                json.dumps(self.history, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except Exception:
            pass

    def clear_history(self) -> None:
        self.history = []
        try:
            self.history_path.write_text("[]", encoding="utf-8")
        except Exception:
            pass

    def add_favorite(self, label: str, target: str, platform: str) -> None:
        t_clean = target.strip()
        if not t_clean:
            return
        if any(f.get("target", "").lower() == t_clean.lower() for f in self.favorites):
            return
        self.favorites.append({"label": label.strip() or t_clean, "target": t_clean, "platform": platform})
        self._save_favorites()

    def remove_favorite(self, idx: int) -> None:
        if 0 <= idx < len(self.favorites):
            self.favorites.pop(idx)
            self._save_favorites()

    def _save_favorites(self) -> None:
        try:
            self.favorites_path.write_text(
                json.dumps(self.favorites, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except Exception:
            pass
