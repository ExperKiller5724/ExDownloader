"""ExDownloader v4.1 - All-in-One Portable Media Downloader, Converter & Studio."""

from __future__ import annotations

import concurrent.futures
import io
import os
import subprocess
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox
from typing import Optional

import customtkinter as ctk
import requests
from PIL import Image

try:
    import truststore  # type: ignore

    truststore.inject_into_ssl()
except Exception:
    pass

try:
    import pystray  # type: ignore

    HAS_TRAY = True
except Exception:
    HAS_TRAY = False

try:
    from tkinterdnd2 import DND_FILES, DND_TEXT, TkinterDnD  # type: ignore

    class _BaseApp(ctk.CTk, TkinterDnD.DnDWrapper):
        def __init__(self, *args, **kwargs) -> None:
            super().__init__(*args, **kwargs)
            try:
                self.TkdndVersion = TkinterDnD._require(self)
                self._dnd_ok = True
            except Exception:
                self._dnd_ok = False

    HAS_DND = True
except Exception:

    class _BaseApp(ctk.CTk):  # type: ignore[no-redef]
        _dnd_ok = False

    HAS_DND = False

from config import (
    APP_NAME,
    APP_VERSION,
    FILENAME_TEMPLATES,
    ConfigManager,
    get_resource_path,
)
from downloader_core import (
    DownloadCancelled,
    DownloadOptions,
    MediaInfo,
    analyze_url,
    detect_platform,
    download_media,
    get_ffmpeg_location,
)
from i18n import ACCENT_PRESETS, THEME_MODES, tr
from extra_tools import (
    apply_watermark_to_image,
    batch_rename_files,
    compute_download_stats,
    convert_images_to_jpg,
    edit_audio_metadata,
    export_history_csv,
    extract_urls_from_text,
    scan_gallery_images,
    summarize_url_platforms,
)
from tools_engine import (
    add_or_replace_audio,
    burn_subtitles,
    concat_two_videos,
    convert_media_file,
    create_desktop_shortcut,
    create_zip_bundle,
    download_profile_media,
    get_external_ytdlp_path,
    get_external_ytdlp_version,
    mute_video,
    transcribe_media_optional,
    update_standalone_ytdlp,
)

SUCCESS = "#10b981"
WARNING = "#f59e0b"
DANGER = "#ef4444"
CARD_BG = ("#f1f5f9", "#1a1d24")
PANEL_BG = ("#e2e8f0", "#12151a")
SIDEBAR_BG = ("#cbd5e1", "#0d1015")
LOG_BG = ("#ffffff", "#111318")
SUBTLE = ("#475569", "#9ca3af")
TEXT_MAIN = ("#0f172a", "#f3f4f6")

PLATFORM_COLORS = {
    "Instagram": "#e1306c",
    "TikTok": "#00f2ea",
    "YouTube": "#ff0000",
    "X / Twitter": "#1da1f2",
    "Reddit": "#ff4500",
    "Pinterest": "#e60023",
    "Facebook": "#1877f2",
    "Twitch": "#9146ff",
    "SoundCloud": "#ff5500",
    "Vimeo": "#1ab7ea",
    "Diğer": "#6b7280",
}

MODE_MAP = {
    "Otomatik": "auto",
    "Video": "video",
    "Sadece Ses": "audio",
    "Fotoğraf / Galeri": "photo",
}
MODE_REVERSE = {v: k for k, v in MODE_MAP.items()}

COOKIE_MAP = {
    "Yok (Anonim)": "none",
    "cookies.txt Dosyası": "file",
    "Chrome Tarayıcısı": "chrome",
    "Edge Tarayıcısı": "edge",
    "Firefox Tarayıcısı": "firefox",
    "Opera Tarayıcısı": "opera",
    "Brave Tarayıcısı": "brave",
}
COOKIE_REVERSE = {v: k for k, v in COOKIE_MAP.items()}

CONVERT_MAP = {
    "MP3 (320 kbps)": "mp3",
    "M4A (192 kbps)": "m4a",
    "WAV (Kayıpsız)": "wav",
    "GIF (Animasyon)": "gif",
    "MP4 (Sıkıştırılmış)": "mp4_compressed",
    "MP4 (WhatsApp < 16 MB)": "mp4_16mb",
    "MP4 (Discord < 25 MB)": "mp4_25mb",
    "MP4 (50 MB altı)": "mp4_50mb",
}

DELAY_MAP = {
    "Şimdi": 0,
    "5 dk": 300,
    "15 dk": 900,
    "30 dk": 1800,
    "1 saat": 3600,
}

RATE_MAP = {
    "Limitsiz": 0.0,
    "1 MB/s": 1.0,
    "2 MB/s": 2.0,
    "5 MB/s": 5.0,
    "10 MB/s": 10.0,
}
RATE_REVERSE = {v: k for k, v in RATE_MAP.items()}

PROFILE_MODE_MAP = {
    "Gönderiler": "posts",
    "HD Profil Foto (PP)": "hd_pp",
    "Hikayeler (Çerez)": "stories",
}

LANG_MAP = {"Türkçe": "tr", "English": "en"}
LANG_REVERSE = {v: k for k, v in LANG_MAP.items()}


def open_path(path_str: str) -> None:
    p = Path(path_str)
    if not p.exists():
        messagebox.showwarning(APP_NAME, f"Dosya veya klasör bulunamadı:\n{path_str}")
        return
    try:
        os.startfile(str(p))
    except Exception as exc:
        messagebox.showerror(APP_NAME, f"Açılamadı:\n{exc}")


def reveal_in_explorer(path_str: str) -> None:
    p = Path(path_str)
    if p.exists():
        subprocess.Popen(["explorer", "/select,", str(p)])
    elif p.parent.exists():
        os.startfile(str(p.parent))


class ExDownloaderApp(_BaseApp):
    def __init__(self) -> None:
        super().__init__()
        self.cfg = ConfigManager()
        self.lang = self.cfg.get("language", "tr")
        ctk.set_appearance_mode(THEME_MODES.get(self.cfg.get("theme_mode", "Koyu"), "dark"))
        ctk.set_default_color_theme("blue")

        accent_name = self.cfg.get("accent_color", "Mavi")
        self.accent, self.accent_hover = ACCENT_PRESETS.get(accent_name, ACCENT_PRESETS["Mavi"])

        self.cancel_event = threading.Event()
        self.is_busy = False
        self.is_mini = False
        self.saved_geometry = "1060x780"
        self.current_info: Optional[MediaInfo] = None
        self.thumb_image: Optional[ctk.CTkImage] = None
        self.last_clipboard_url = ""
        self.tray_icon = None
        self.selected_convert_file = ""
        self.active_page = "download"
        self.gallery_images: list[Path] = []
        self.gallery_index = 0
        self.gallery_ctk_img: Optional[ctk.CTkImage] = None
        self.mini_frame: Optional[ctk.CTkFrame] = None
        self.full_container: Optional[ctk.CTkFrame] = None

        self.title(f"{APP_NAME} v{APP_VERSION} — Portable Medya İndirici")
        self.geometry(self.saved_geometry)
        self.minsize(900, 650)
        self.configure(fg_color=PANEL_BG)

        self.icon_path = get_resource_path("app_icon.ico")
        if self.icon_path.exists():
            try:
                self.iconbitmap(str(self.icon_path))
            except Exception:
                pass

        self.protocol("WM_DELETE_WINDOW", self._on_close_window)

        # Global hotkeys
        self.bind("<Control-Return>", lambda _e: self._start_single_download())
        self.bind("<Escape>", lambda _e: self._cancel_download() if self.is_busy else None)
        self.bind("<Control-m>", lambda _e: self._toggle_mini_mode())
        self.bind("<Control-M>", lambda _e: self._toggle_mini_mode())

        # Drag & Drop
        if HAS_DND and getattr(self, "_dnd_ok", False):
            try:
                self.drop_target_register(DND_FILES, DND_TEXT)
                self.dnd_bind("<<Drop>>", self._on_drop)
            except Exception:
                pass

        self._build_layout()
        self._load_settings_into_ui()
        self._refresh_history_list()
        self._refresh_engine_info()

        dnd_txt = "Açık" if (HAS_DND and getattr(self, "_dnd_ok", False)) else "Kapalı"
        self._log_message(
            f"{APP_NAME} v{APP_VERSION} hazır! (FFmpeg: {'Aktif' if get_ffmpeg_location() else 'Eksik'} | Sürükle-Bırak: {dnd_txt})"
        )
        self._log_message("Kısayollar: Ctrl+Enter (İndir) • Esc (İptal) • Ctrl+M (Mini Mod)")
        self.after(1200, self._poll_clipboard)
        if self.cfg.get("show_welcome", True):
            self.after(250, self._show_welcome_dialog)

    def _show_welcome_dialog(self) -> None:
        win = ctk.CTkToplevel(self)
        win.title(f"{APP_NAME} — Özellik Tanıtımı")
        win.geometry("620x500")
        win.resizable(False, False)
        win.configure(fg_color=PANEL_BG)
        win.transient(self)
        win.grab_set()
        if self.icon_path.exists():
            try:
                win.iconbitmap(str(self.icon_path))
            except Exception:
                pass

        # Center over parent window
        self.update_idletasks()
        x = self.winfo_x() + (self.winfo_width() - 620) // 2
        y = self.winfo_y() + (self.winfo_height() - 500) // 2
        win.geometry(f"+{max(40, x)}+{max(40, y)}")

        header = ctk.CTkFrame(win, fg_color=CARD_BG, corner_radius=12)
        header.pack(fill="x", padx=18, pady=(18, 10))
        ctk.CTkLabel(
            header,
            text=f"⚡ {APP_NAME} v{APP_VERSION}'e Hoş Geldin!",
            font=ctk.CTkFont(size=20, weight="bold"),
            text_color=TEXT_MAIN,
        ).pack(padx=16, pady=(14, 2), anchor="w")
        ctk.CTkLabel(
            header,
            text="Tek EXE, %100 portable — kurulumsuz medya indirici, dönüştürücü ve stüdyo.",
            font=ctk.CTkFont(size=12),
            text_color=SUBTLE,
        ).pack(padx=16, pady=(0, 14), anchor="w")

        scroll = ctk.CTkScrollableFrame(win, fg_color=CARD_BG, corner_radius=12)
        scroll.pack(fill="both", expand=True, padx=18, pady=(0, 12))

        features = [
            ("📥 Çoklu Platform İndirme", "Instagram (3 katmanlı tekli/çoklu fotoğraf & galeri + Reels), TikTok (filigransız & foto slayt), YouTube (4K/MP3/Playlist) ve 1000+ site."),
            ("✂️ Kırpma & Zamanlayıcı", "Başlangıç–Bitiş zamanı girerek sadece istediğin kısmı indir; istersen 5 dk – 1 saat gecikmeli başlat."),
            ("📚 Toplu İndirme & Profil Çekici", "Paralel (1–3 eşzamanlı) toplu indirme, @kullaniciadi ile Instagram/TikTok gönderi, HD Profil Foto (PP), Hikayeler ve tek ZIP paketi."),
            ("🛠 FFmpeg Araçlar & Stüdyo", "MP3/M4A/WAV/GIF, WhatsApp <16 MB / Discord <25 MB hedef boyut sıkıştırma, ses dengeleme, Mute, ses ekleme, 2 video birleştirme, SRT altyazı gömme."),
            ("⚡ Pratik Kullanım", "Pano izleyici, sürükle-bırak (link/dosya), Mini Mod (Ctrl+M), sistem tepsisi, tekrar indirme arşivi, özel dosya adı şablonu, TR/EN dil ve tema renkleri."),
            ("🔄 Güncel & Portable", "Ayarlar > yt-dlp Güncelle ile exe'yi yeniden derlemeden güncel kal. Masaüstü kısayolu ve log dışa aktarma dahil."),
        ]
        for title, desc in features:
            item = ctk.CTkFrame(scroll, fg_color=("#e2e8f0", "#232732"), corner_radius=8)
            item.pack(fill="x", padx=6, pady=4)
            ctk.CTkLabel(
                item, text=title, font=ctk.CTkFont(size=13, weight="bold"), text_color=TEXT_MAIN, anchor="w"
            ).pack(fill="x", padx=12, pady=(8, 1))
            ctk.CTkLabel(
                item, text=desc, font=ctk.CTkFont(size=11), text_color=SUBTLE, anchor="w", justify="left", wraplength=520
            ).pack(fill="x", padx=12, pady=(0, 8))

        footer = ctk.CTkFrame(win, fg_color="transparent")
        footer.pack(fill="x", padx=18, pady=(0, 16))

        dont_show_var = tk.BooleanVar(value=False)
        ctk.CTkCheckBox(
            footer,
            text="Bir dahaki açılışta gösterme",
            variable=dont_show_var,
            font=ctk.CTkFont(size=12),
            text_color=TEXT_MAIN,
        ).pack(side="left")

        def _close_welcome() -> None:
            if dont_show_var.get():
                self.cfg.set("show_welcome", False)
            win.destroy()

        win.protocol("WM_DELETE_WINDOW", _close_welcome)
        ctk.CTkButton(
            footer,
            text="Başla",
            width=120,
            height=36,
            font=ctk.CTkFont(size=13, weight="bold"),
            fg_color=self.accent,
            hover_color=self.accent_hover,
            command=_close_welcome,
        ).pack(side="right")

    def t(self, key: str) -> str:
        return tr(self.lang, key)

    # ------------------------------------------------------------ Drag & Drop
    def _on_drop(self, event) -> None:
        raw = str(getattr(event, "data", "") or "").strip()
        if not raw:
            return
        # Strip braces Windows adds around paths with spaces
        cleaned = raw.strip("{}")
        if cleaned.startswith(("http://", "https://")):
            self.url_var.set(cleaned.split()[0])
            self._show_page("download")
            self._log_message(f"🧲 Sürükle-bırak link: {cleaned}")
        elif Path(cleaned).exists():
            self.selected_convert_file = cleaned
            self.conv_file_label.configure(text=cleaned)
            self._show_page("tools")
            self._conv_log(f"🧲 Dosya bırakıldı: {Path(cleaned).name}")

    # -------------------------------------------------------------- Mini Mode
    def _toggle_mini_mode(self) -> None:
        if not self.is_mini:
            self.is_mini = True
            self.saved_geometry = self.geometry()
            if self.full_container:
                self.full_container.grid_forget()
            self.minsize(420, 125)
            self.geometry("460x132")
            self.attributes("-topmost", True)
            self._build_mini_frame()
        else:
            self.is_mini = False
            if self.mini_frame:
                self.mini_frame.destroy()
                self.mini_frame = None
            self.attributes("-topmost", False)
            self.minsize(900, 650)
            self.geometry(self.saved_geometry)
            if self.full_container:
                self.full_container.grid(row=0, column=0, sticky="nsew")

    def _build_mini_frame(self) -> None:
        if self.mini_frame:
            self.mini_frame.destroy()
        mf = ctk.CTkFrame(self, fg_color=CARD_BG, corner_radius=12)
        mf.grid(row=0, column=0, sticky="nsew", padx=8, pady=8)
        mf.grid_columnconfigure(0, weight=1)
        self.mini_frame = mf

        top = ctk.CTkFrame(mf, fg_color="transparent")
        top.grid(row=0, column=0, columnspan=3, sticky="ew", padx=10, pady=(8, 4))
        ctk.CTkLabel(top, text=f"⚡ {APP_NAME} — Mini", font=ctk.CTkFont(size=12, weight="bold"), text_color=TEXT_MAIN).pack(side="left")
        ctk.CTkButton(top, text="⤢ Büyüt", width=66, height=24, fg_color=self.accent, command=self._toggle_mini_mode).pack(side="right")

        ctk.CTkEntry(mf, textvariable=self.url_var, placeholder_text="Link yapıştır...", height=34).grid(
            row=1, column=0, padx=(10, 6), pady=(0, 8), sticky="ew"
        )
        ctk.CTkButton(mf, text="📋", width=36, height=34, fg_color=("#64748b", "#374151"), command=self._paste_url).grid(
            row=1, column=1, padx=(0, 6), pady=(0, 8)
        )
        ctk.CTkButton(mf, text="⬇ İndir", width=78, height=34, fg_color=self.accent, command=self._start_single_download).grid(
            row=1, column=2, padx=(0, 10), pady=(0, 8)
        )

    # ------------------------------------------------------------------ Layout
    def _build_layout(self) -> None:
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=1)

        fc = ctk.CTkFrame(self, fg_color="transparent")
        fc.grid(row=0, column=0, sticky="nsew")
        fc.grid_columnconfigure(1, weight=1)
        fc.grid_rowconfigure(0, weight=1)
        self.full_container = fc

        sidebar = ctk.CTkFrame(fc, width=224, corner_radius=0, fg_color=SIDEBAR_BG)
        sidebar.grid(row=0, column=0, sticky="nsew")
        sidebar.grid_propagate(False)

        ctk.CTkLabel(sidebar, text=f"⚡ {APP_NAME}", font=ctk.CTkFont(size=20, weight="bold"), text_color=TEXT_MAIN).pack(
            padx=18, pady=(24, 2), anchor="w"
        )
        ctk.CTkLabel(sidebar, text=f"Portable v{APP_VERSION}", font=ctk.CTkFont(size=12), text_color=SUBTLE).pack(
            padx=20, pady=(0, 20), anchor="w"
        )

        self.nav_buttons: dict[str, ctk.CTkButton] = {}
        for key, label_txt in [
            ("download", self.t("nav_download")),
            ("batch", self.t("nav_batch")),
            ("tools", self.t("nav_tools")),
            ("gallery", "🖼   Galeri"),
            ("history", self.t("nav_history")),
            ("settings", self.t("nav_settings")),
        ]:
            btn = ctk.CTkButton(
                sidebar, text=label_txt, anchor="w", height=38, corner_radius=10,
                font=ctk.CTkFont(size=13, weight="bold"), fg_color="transparent",
                hover_color=("#94a3b8", "#1f2430"), text_color=TEXT_MAIN,
                command=lambda k=key: self._show_page(k),
            )
            btn.pack(fill="x", padx=12, pady=2)
            self.nav_buttons[key] = btn

        ctk.CTkFrame(sidebar, fg_color="transparent").pack(fill="both", expand=True)

        ctk.CTkButton(
            sidebar, text="🗗 Mini Mod (Ctrl+M)", height=32, corner_radius=8,
            fg_color=("#94a3b8", "#1f2430"), hover_color=("#64748b", "#2a3140"), text_color=TEXT_MAIN,
            command=self._toggle_mini_mode,
        ).pack(fill="x", padx=14, pady=(0, 6))

        if HAS_TRAY:
            ctk.CTkButton(
                sidebar, text=self.t("minimize_tray"), height=32, corner_radius=8,
                fg_color=("#94a3b8", "#1f2430"), hover_color=("#64748b", "#2a3140"), text_color=TEXT_MAIN,
                command=self._minimize_to_tray,
            ).pack(fill="x", padx=14, pady=(0, 6))

        ctk.CTkButton(
            sidebar, text=self.t("dl_folder"), height=32, corner_radius=8,
            fg_color=("#94a3b8", "#1f2430"), hover_color=("#64748b", "#2a3140"), text_color=TEXT_MAIN,
            command=self._open_download_dir,
        ).pack(fill="x", padx=14, pady=(0, 10))

        ctk.CTkLabel(
            sidebar,
            text="FFmpeg: Hazır" if get_ffmpeg_location() else "FFmpeg: Yok",
            font=ctk.CTkFont(size=11),
            text_color=SUCCESS if get_ffmpeg_location() else WARNING,
        ).pack(padx=16, pady=(0, 14), anchor="w")

        self.main_area = ctk.CTkFrame(fc, fg_color="transparent")
        self.main_area.grid(row=0, column=1, sticky="nsew", padx=20, pady=16)
        self.main_area.grid_columnconfigure(0, weight=1)
        self.main_area.grid_rowconfigure(0, weight=1)

        self.pages: dict[str, ctk.CTkFrame] = {}
        self._build_download_page()
        self._build_batch_page()
        self._build_tools_page()
        self._build_gallery_page()
        self._build_history_page()
        self._build_settings_page()
        self._show_page(self.active_page)

    def _rebuild_ui(self) -> None:
        saved_url = self.url_var.get() if hasattr(self, "url_var") else ""
        if self.full_container:
            self.full_container.destroy()
        self._build_layout()
        self._load_settings_into_ui()
        self._refresh_history_list()
        self._refresh_engine_info()
        if saved_url:
            self.url_var.set(saved_url)

    def _show_page(self, key: str) -> None:
        self.active_page = key
        for k, frame in self.pages.items():
            if k == key:
                frame.grid(row=0, column=0, sticky="nsew")
                self.nav_buttons[k].configure(fg_color=self.accent, text_color="#ffffff")
            else:
                frame.grid_forget()
                self.nav_buttons[k].configure(fg_color="transparent", text_color=TEXT_MAIN)
        if key == "history":
            self._refresh_history_list()
        elif key == "gallery":
            self._refresh_gallery()

    # ----------------------------------------------------------- Download Page
    def _build_download_page(self) -> None:
        page = ctk.CTkFrame(self.main_area, fg_color="transparent")
        page.grid_columnconfigure(0, weight=1)
        page.grid_rowconfigure(4, weight=1)
        self.pages["download"] = page

        hdr = ctk.CTkFrame(page, fg_color="transparent")
        hdr.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        hdr.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(hdr, text=self.t("page_download_title"), font=ctk.CTkFont(size=22, weight="bold"), text_color=TEXT_MAIN).grid(
            row=0, column=0, sticky="w"
        )
        self.platform_badge = ctk.CTkLabel(
            hdr, text=self.t("platform_waiting"), font=ctk.CTkFont(size=12, weight="bold"),
            fg_color=("#cbd5e1", "#252a35"), text_color=TEXT_MAIN, corner_radius=8, padx=12, pady=4,
        )
        self.platform_badge.grid(row=0, column=1, sticky="e")

        # URL Card
        url_card = ctk.CTkFrame(page, fg_color=CARD_BG, corner_radius=12)
        url_card.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        url_card.grid_columnconfigure(0, weight=1)
        self.url_var = tk.StringVar()
        self.url_var.trace_add("write", lambda *_: self._on_url_changed())
        self.url_entry = ctk.CTkEntry(url_card, textvariable=self.url_var, placeholder_text=self.t("url_placeholder"), height=42, font=ctk.CTkFont(size=13))
        self.url_entry.grid(row=0, column=0, padx=(14, 8), pady=12, sticky="ew")
        self.url_entry.bind("<Return>", lambda _e: self._start_single_download())

        ctk.CTkButton(url_card, text=self.t("btn_paste"), width=100, height=42, fg_color=("#64748b", "#2a3140"), hover_color=("#475569", "#374151"), command=self._paste_url).grid(
            row=0, column=1, padx=(0, 8), pady=12
        )
        self.analyze_btn = ctk.CTkButton(
            url_card, text=self.t("btn_analyze"), width=110, height=42, fg_color=("#475569", "#374151"), hover_color=("#334155", "#4b5563"), command=self._start_analyze
        )
        self.analyze_btn.grid(row=0, column=2, padx=(0, 14), pady=12)

        # Preview Card
        preview_card = ctk.CTkFrame(page, fg_color=CARD_BG, corner_radius=12)
        preview_card.grid(row=2, column=0, sticky="ew", pady=(0, 10))
        preview_card.grid_columnconfigure(1, weight=1)
        self.thumb_label = ctk.CTkLabel(preview_card, text=self.t("preview_none"), width=164, height=92, fg_color=LOG_BG, corner_radius=8, text_color=SUBTLE, font=ctk.CTkFont(size=11))
        self.thumb_label.grid(row=0, column=0, rowspan=2, padx=14, pady=10)
        self.preview_title = ctk.CTkLabel(preview_card, text=self.t("preview_hint_title"), font=ctk.CTkFont(size=14, weight="bold"), text_color=TEXT_MAIN, anchor="w", justify="left", wraplength=540)
        self.preview_title.grid(row=0, column=1, padx=(0, 14), pady=(14, 2), sticky="sw")
        self.preview_meta = ctk.CTkLabel(preview_card, text=self.t("preview_hint_meta"), font=ctk.CTkFont(size=12), text_color=SUBTLE, anchor="w", justify="left", wraplength=540)
        self.preview_meta.grid(row=1, column=1, padx=(0, 14), pady=(0, 14), sticky="nw")

        # Options Card
        opts_card = ctk.CTkFrame(page, fg_color=CARD_BG, corner_radius=12)
        opts_card.grid(row=3, column=0, sticky="ew", pady=(0, 10))
        opts_card.grid_columnconfigure((0, 1, 2), weight=1)

        ctk.CTkLabel(opts_card, text=self.t("lbl_mode"), font=ctk.CTkFont(size=12), text_color=SUBTLE).grid(row=0, column=0, padx=14, pady=(10, 2), sticky="w")
        self.mode_menu = ctk.CTkOptionMenu(opts_card, values=list(MODE_MAP.keys()), command=self._on_mode_changed, height=34, fg_color=self.accent, button_color=self.accent_hover)
        self.mode_menu.grid(row=1, column=0, padx=14, pady=(0, 8), sticky="ew")

        self.quality_label = ctk.CTkLabel(opts_card, text=self.t("lbl_quality"), font=ctk.CTkFont(size=12), text_color=SUBTLE)
        self.quality_label.grid(row=0, column=1, padx=8, pady=(10, 2), sticky="w")
        self.quality_menu = ctk.CTkOptionMenu(opts_card, values=["En İyi", "4K (2160p)", "1440p", "1080p", "720p", "480p", "360p"], height=34, fg_color=self.accent, button_color=self.accent_hover)
        self.quality_menu.grid(row=1, column=1, padx=8, pady=(0, 8), sticky="ew")

        self.format_label = ctk.CTkLabel(opts_card, text=self.t("lbl_format"), font=ctk.CTkFont(size=12), text_color=SUBTLE)
        self.format_label.grid(row=0, column=2, padx=14, pady=(10, 2), sticky="w")
        self.format_menu = ctk.CTkOptionMenu(opts_card, values=["mp4", "mkv", "webm"], height=34, fg_color=self.accent, button_color=self.accent_hover)
        self.format_menu.grid(row=1, column=2, padx=14, pady=(0, 8), sticky="ew")

        # Clip + Scheduler row
        clip_row = ctk.CTkFrame(opts_card, fg_color="transparent")
        clip_row.grid(row=2, column=0, columnspan=3, sticky="ew", padx=14, pady=(0, 8))
        ctk.CTkLabel(clip_row, text=self.t("lbl_clip"), font=ctk.CTkFont(size=12), text_color=SUBTLE).pack(side="left", padx=(0, 6))
        self.clip_start_var = tk.StringVar()
        ctk.CTkEntry(clip_row, textvariable=self.clip_start_var, placeholder_text=self.t("clip_start_ph"), width=124, height=30).pack(side="left")
        ctk.CTkLabel(clip_row, text="→", text_color=SUBTLE).pack(side="left", padx=4)
        self.clip_end_var = tk.StringVar()
        ctk.CTkEntry(clip_row, textvariable=self.clip_end_var, placeholder_text=self.t("clip_end_ph"), width=124, height=30).pack(side="left", padx=(0, 18))
        ctk.CTkLabel(clip_row, text="⏱ Zamanla:", font=ctk.CTkFont(size=12), text_color=SUBTLE).pack(side="left", padx=(0, 6))
        self.delay_menu = ctk.CTkOptionMenu(clip_row, values=list(DELAY_MAP.keys()), width=96, height=30, fg_color=("#64748b", "#374151"))
        self.delay_menu.set("Şimdi")
        self.delay_menu.pack(side="left")

        # Checkboxes + Action buttons
        chk_row = ctk.CTkFrame(opts_card, fg_color="transparent")
        chk_row.grid(row=3, column=0, columnspan=3, sticky="ew", padx=14, pady=(0, 12))
        self.playlist_var = tk.BooleanVar(value=False)
        ctk.CTkCheckBox(chk_row, text=self.t("chk_playlist"), variable=self.playlist_var, font=ctk.CTkFont(size=12)).pack(side="left", padx=(0, 12))
        self.sub_var = tk.BooleanVar(value=False)
        ctk.CTkCheckBox(chk_row, text=self.t("chk_subtitles"), variable=self.sub_var, font=ctk.CTkFont(size=12)).pack(side="left", padx=(0, 12))
        self.clip_watch_var = tk.BooleanVar(value=bool(self.cfg.get("clipboard_watcher", False)))
        ctk.CTkCheckBox(
            chk_row, text=self.t("chk_clipboard"), variable=self.clip_watch_var, font=ctk.CTkFont(size=12),
            command=lambda: self.cfg.set("clipboard_watcher", bool(self.clip_watch_var.get())),
        ).pack(side="left", padx=(0, 12))
        self.live_var = tk.BooleanVar(value=False)
        ctk.CTkCheckBox(chk_row, text="🔴 Canlı", variable=self.live_var, font=ctk.CTkFont(size=12)).pack(side="left")

        self.cancel_btn = ctk.CTkButton(chk_row, text=self.t("btn_cancel"), width=90, height=38, fg_color=("#64748b", "#374151"), hover_color=DANGER, state="disabled", command=self._cancel_download)
        self.cancel_btn.pack(side="right", padx=(8, 0))
        self.download_btn = ctk.CTkButton(
            chk_row, text=self.t("btn_download"), width=180, height=38, font=ctk.CTkFont(size=14, weight="bold"),
            fg_color=self.accent, hover_color=self.accent_hover, command=self._start_single_download,
        )
        self.download_btn.pack(side="right")

        # Progress + Log Card
        log_card = ctk.CTkFrame(page, fg_color=CARD_BG, corner_radius=12)
        log_card.grid(row=4, column=0, sticky="nsew")
        log_card.grid_columnconfigure(0, weight=1)
        log_card.grid_rowconfigure(2, weight=1)

        log_hdr = ctk.CTkFrame(log_card, fg_color="transparent")
        log_hdr.grid(row=0, column=0, padx=14, pady=(10, 4), sticky="ew")
        log_hdr.grid_columnconfigure(0, weight=1)
        self.status_label = ctk.CTkLabel(log_hdr, text=self.t("status_ready"), font=ctk.CTkFont(size=13, weight="bold"), text_color=TEXT_MAIN, anchor="w")
        self.status_label.grid(row=0, column=0, sticky="w")
        ctk.CTkButton(log_hdr, text="💾 Logu Kaydet", width=110, height=26, fg_color=("#64748b", "#374151"), command=self._export_log).grid(row=0, column=1, sticky="e")

        self.progress_bar = ctk.CTkProgressBar(log_card, height=10, progress_color=self.accent)
        self.progress_bar.grid(row=1, column=0, padx=14, pady=(0, 8), sticky="ew")
        self.progress_bar.set(0)

        self.log_box = ctk.CTkTextbox(log_card, font=ctk.CTkFont(family="Consolas", size=12), fg_color=LOG_BG, text_color=TEXT_MAIN, corner_radius=8, state="disabled")
        self.log_box.grid(row=2, column=0, padx=14, pady=(0, 12), sticky="nsew")

    # -------------------------------------------------------- Batch & Profile
    def _build_batch_page(self) -> None:
        page = ctk.CTkFrame(self.main_area, fg_color="transparent")
        page.grid_columnconfigure(0, weight=1)
        page.grid_rowconfigure(2, weight=1)
        self.pages["batch"] = page

        ctk.CTkLabel(page, text=self.t("batch_title"), font=ctk.CTkFont(size=22, weight="bold"), text_color=TEXT_MAIN).grid(row=0, column=0, sticky="w", pady=(0, 2))
        ctk.CTkLabel(page, text=self.t("batch_sub"), font=ctk.CTkFont(size=12), text_color=SUBTLE).grid(row=1, column=0, sticky="w", pady=(0, 8))

        self.batch_textbox = ctk.CTkTextbox(page, font=ctk.CTkFont(family="Consolas", size=12), fg_color=CARD_BG, text_color=TEXT_MAIN, corner_radius=12)
        self.batch_textbox.grid(row=2, column=0, sticky="nsew", pady=(0, 10))

        bar = ctk.CTkFrame(page, fg_color="transparent")
        bar.grid(row=3, column=0, sticky="ew", pady=(0, 12))
        self.batch_status = ctk.CTkLabel(bar, text=self.t("status_ready"), text_color=SUBTLE, font=ctk.CTkFont(size=13))
        self.batch_status.pack(side="left")

        self.zip_var = tk.BooleanVar(value=False)
        ctk.CTkCheckBox(bar, text="ZIP yap", variable=self.zip_var, font=ctk.CTkFont(size=12)).pack(side="left", padx=16)

        self.batch_start_btn = ctk.CTkButton(bar, text=self.t("btn_batch_start"), width=148, height=38, font=ctk.CTkFont(size=13, weight="bold"), fg_color=self.accent, hover_color=self.accent_hover, command=self._start_batch_download)
        self.batch_start_btn.pack(side="right")
        ctk.CTkButton(bar, text="🔍 Link Ayıkla", width=106, height=38, fg_color=("#475569", "#252a35"), command=self._extract_batch_links_ui).pack(side="right", padx=(0, 6))
        ctk.CTkButton(bar, text=self.t("btn_clear"), width=80, height=38, fg_color=("#64748b", "#374151"), command=lambda: self.batch_textbox.delete("1.0", "end")).pack(side="right", padx=(0, 6))
        self.parallel_menu = ctk.CTkOptionMenu(bar, values=["1", "2", "3"], width=64, height=34, fg_color=self.accent, command=lambda v: self.cfg.set("parallel_downloads", int(v)))
        self.parallel_menu.set(str(self.cfg.get("parallel_downloads", 1)))
        self.parallel_menu.pack(side="right", padx=(4, 10))
        ctk.CTkLabel(bar, text=self.t("lbl_concurrency"), text_color=SUBTLE, font=ctk.CTkFont(size=12)).pack(side="right")

        # Profile downloader card
        prof_card = ctk.CTkFrame(page, fg_color=CARD_BG, corner_radius=12)
        prof_card.grid(row=4, column=0, sticky="ew", pady=(0, 10))
        prof_card.grid_columnconfigure(2, weight=1)
        ctk.CTkLabel(prof_card, text=self.t("profile_title"), font=ctk.CTkFont(size=14, weight="bold"), text_color=TEXT_MAIN).grid(row=0, column=0, columnspan=6, padx=14, pady=(12, 8), sticky="w")

        self.prof_platform = ctk.CTkOptionMenu(prof_card, values=["Instagram", "TikTok"], width=112, height=36, fg_color=self.accent)
        self.prof_platform.grid(row=1, column=0, padx=(14, 6), pady=(0, 14))
        self.prof_mode = ctk.CTkOptionMenu(prof_card, values=list(PROFILE_MODE_MAP.keys()), width=148, height=36, fg_color=("#64748b", "#374151"))
        self.prof_mode.grid(row=1, column=1, padx=(0, 6), pady=(0, 14))
        self.prof_user_var = tk.StringVar()
        ctk.CTkEntry(prof_card, textvariable=self.prof_user_var, placeholder_text=self.t("profile_ph"), height=36).grid(row=1, column=2, padx=(0, 6), pady=(0, 14), sticky="ew")
        self.prof_limit_menu = ctk.CTkOptionMenu(prof_card, values=["10", "25", "50", "Tümü"], width=78, height=36, fg_color=("#64748b", "#374151"))
        self.prof_limit_menu.set("10")
        self.prof_limit_menu.grid(row=1, column=3, padx=(0, 6), pady=(0, 14))
        self.prof_btn = ctk.CTkButton(prof_card, text=self.t("btn_profile_start"), width=136, height=36, font=ctk.CTkFont(size=13, weight="bold"), fg_color=SUCCESS, hover_color="#059669", command=self._start_profile_download)
        self.prof_btn.grid(row=1, column=4, padx=(0, 14), pady=(0, 14))

        # Favorites / Channel tracker card
        fav_card = ctk.CTkFrame(page, fg_color=CARD_BG, corner_radius=12)
        fav_card.grid(row=5, column=0, sticky="ew")
        fav_card.grid_columnconfigure(0, weight=1)
        self.fav_entry_var = tk.StringVar()
        ctk.CTkEntry(fav_card, textvariable=self.fav_entry_var, placeholder_text="⭐ Favori kanal / link ekle (ör. YouTube kanal veya @hesap)", height=32).grid(row=0, column=0, padx=(14, 6), pady=10, sticky="ew")
        ctk.CTkButton(fav_card, text="+ Ekle", width=70, height=32, fg_color=self.accent, command=self._add_favorite_ui).grid(row=0, column=1, padx=(0, 6), pady=10)
        ctk.CTkButton(fav_card, text="⭐ Favorileri Kuyruğa At", width=168, height=32, fg_color=("#64748b", "#374151"), command=self._load_favorites_to_batch).grid(row=0, column=2, padx=(0, 14), pady=10)
        self.fav_summary_lbl = ctk.CTkLabel(fav_card, text=f"Kayıtlı favori: {len(self.cfg.favorites)}", font=ctk.CTkFont(size=11), text_color=SUBTLE)
        self.fav_summary_lbl.grid(row=1, column=0, columnspan=3, padx=14, pady=(0, 8), sticky="w")

    # -------------------------------------------------------------- Tools Page
    def _build_tools_page(self) -> None:
        page = ctk.CTkFrame(self.main_area, fg_color="transparent")
        page.grid_columnconfigure(0, weight=1)
        page.grid_rowconfigure(4, weight=1)
        self.pages["tools"] = page

        ctk.CTkLabel(page, text=self.t("tools_title"), font=ctk.CTkFont(size=22, weight="bold"), text_color=TEXT_MAIN).grid(row=0, column=0, sticky="w", pady=(0, 2))
        ctk.CTkLabel(page, text=self.t("tools_sub"), font=ctk.CTkFont(size=12), text_color=SUBTLE).grid(row=1, column=0, sticky="w", pady=(0, 10))

        # Converter card
        card = ctk.CTkFrame(page, fg_color=CARD_BG, corner_radius=12)
        card.grid(row=2, column=0, sticky="ew", pady=(0, 10))
        card.grid_columnconfigure(0, weight=1)
        file_row = ctk.CTkFrame(card, fg_color="transparent")
        file_row.grid(row=0, column=0, padx=14, pady=(12, 8), sticky="ew")
        file_row.grid_columnconfigure(0, weight=1)
        self.conv_file_label = ctk.CTkLabel(file_row, text=self.t("tools_no_file"), anchor="w", text_color=TEXT_MAIN, fg_color=LOG_BG, corner_radius=8, padx=12, height=34)
        self.conv_file_label.grid(row=0, column=0, sticky="ew", padx=(0, 8))
        ctk.CTkButton(file_row, text=self.t("tools_pick"), width=116, height=34, fg_color=self.accent, command=self._pick_convert_file).grid(row=0, column=1)

        opts_row = ctk.CTkFrame(card, fg_color="transparent")
        opts_row.grid(row=1, column=0, padx=14, pady=(0, 8), sticky="ew")
        self.conv_format_menu = ctk.CTkOptionMenu(opts_row, values=list(CONVERT_MAP.keys()), width=210, height=34, fg_color=self.accent)
        self.conv_format_menu.pack(side="left", padx=(0, 8))
        self.conv_start_var = tk.StringVar()
        ctk.CTkEntry(opts_row, textvariable=self.conv_start_var, placeholder_text=self.t("tools_start_ph"), width=150, height=34).pack(side="left", padx=(0, 6))
        self.conv_end_var = tk.StringVar()
        ctk.CTkEntry(opts_row, textvariable=self.conv_end_var, placeholder_text=self.t("tools_end_ph"), width=150, height=34).pack(side="left", padx=(0, 10))
        self.norm_var = tk.BooleanVar(value=False)
        ctk.CTkCheckBox(opts_row, text="Ses Dengele", variable=self.norm_var, font=ctk.CTkFont(size=12)).pack(side="left")
        self.conv_btn = ctk.CTkButton(opts_row, text=self.t("tools_convert"), height=34, font=ctk.CTkFont(size=13, weight="bold"), fg_color=SUCCESS, hover_color="#059669", command=self._start_conversion)
        self.conv_btn.pack(side="right")

        # Quick Studio actions row
        studio_card = ctk.CTkFrame(page, fg_color=CARD_BG, corner_radius=12)
        studio_card.grid(row=3, column=0, sticky="ew", pady=(0, 10))
        ctk.CTkLabel(studio_card, text="Hızlı Video / Ses İşlemleri (FFmpeg)", font=ctk.CTkFont(size=13, weight="bold"), text_color=TEXT_MAIN).pack(padx=14, pady=(10, 6), anchor="w")
        s_row = ctk.CTkFrame(studio_card, fg_color="transparent")
        s_row.pack(fill="x", padx=14, pady=(0, 12))
        ctk.CTkButton(s_row, text="🔇 Sessiz Yap (Mute)", height=34, fg_color=("#64748b", "#374151"), command=self._tool_mute).pack(side="left", padx=(0, 6))
        ctk.CTkButton(s_row, text="🎵 Ses Ekle / Değiştir", height=34, fg_color=("#64748b", "#374151"), command=self._tool_add_audio).pack(side="left", padx=(0, 6))
        ctk.CTkButton(s_row, text="🎬 2 Videoyu Birleştir", height=34, fg_color=("#64748b", "#374151"), command=self._tool_concat).pack(side="left", padx=(0, 6))
        ctk.CTkButton(s_row, text="💬 Altyazı Göm (.srt)", height=34, fg_color=("#64748b", "#374151"), command=self._tool_burn_sub).pack(side="left", padx=(0, 6))
        ctk.CTkButton(s_row, text="🧠 Metin Çıkar (Whisper)", height=34, fg_color=("#475569", "#252a35"), command=self._tool_transcribe).pack(side="left")

        s_row2 = ctk.CTkFrame(studio_card, fg_color="transparent")
        s_row2.pack(fill="x", padx=14, pady=(0, 12))
        ctk.CTkButton(s_row2, text="🖼 Görsel → JPG (1080px)", height=32, fg_color=("#64748b", "#374151"), command=self._tool_img_jpg).pack(side="left", padx=(0, 6))
        ctk.CTkButton(s_row2, text="💧 Filigran Ekle", height=32, fg_color=("#64748b", "#374151"), command=self._tool_watermark).pack(side="left", padx=(0, 6))
        ctk.CTkButton(s_row2, text="🏷 MP3 Etiket (ID3)", height=32, fg_color=("#64748b", "#374151"), command=self._tool_edit_id3).pack(side="left", padx=(0, 6))
        ctk.CTkButton(s_row2, text="🔤 Toplu Yeniden Adlandır", height=32, fg_color=("#64748b", "#374151"), command=self._tool_batch_rename).pack(side="left")

        self.conv_log_box = ctk.CTkTextbox(page, font=ctk.CTkFont(family="Consolas", size=12), fg_color=CARD_BG, text_color=TEXT_MAIN, corner_radius=12, state="disabled")
        self.conv_log_box.grid(row=4, column=0, sticky="nsew")

    # ------------------------------------------------------------ Gallery Page
    def _build_gallery_page(self) -> None:
        page = ctk.CTkFrame(self.main_area, fg_color="transparent")
        page.grid_columnconfigure(0, weight=1)
        page.grid_rowconfigure(1, weight=1)
        self.pages["gallery"] = page

        hdr = ctk.CTkFrame(page, fg_color="transparent")
        hdr.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        ctk.CTkLabel(hdr, text="Dahili Galeri (İndirilen Görseller)", font=ctk.CTkFont(size=22, weight="bold"), text_color=TEXT_MAIN).pack(side="left")
        ctk.CTkButton(hdr, text="🔄 Yenile", width=96, height=34, fg_color=self.accent, command=self._refresh_gallery).pack(side="right")

        viewer = ctk.CTkFrame(page, fg_color=CARD_BG, corner_radius=12)
        viewer.grid(row=1, column=0, sticky="nsew", pady=(0, 10))
        viewer.grid_columnconfigure(0, weight=1)
        viewer.grid_rowconfigure(0, weight=1)
        self.gal_img_lbl = ctk.CTkLabel(viewer, text="Henüz indirilen görsel yok.", text_color=SUBTLE, font=ctk.CTkFont(size=14))
        self.gal_img_lbl.grid(row=0, column=0, padx=16, pady=16, sticky="nsew")

        ctrl = ctk.CTkFrame(page, fg_color="transparent")
        ctrl.grid(row=2, column=0, sticky="ew")
        ctk.CTkButton(ctrl, text="◀ Önceki", width=110, height=34, fg_color=("#64748b", "#374151"), command=lambda: self._step_gallery(-1)).pack(side="left")
        self.gal_info_lbl = ctk.CTkLabel(ctrl, text="0 / 0", text_color=SUBTLE, font=ctk.CTkFont(size=12))
        self.gal_info_lbl.pack(side="left", padx=16)
        ctk.CTkButton(ctrl, text="Sonraki ▶", width=110, height=34, fg_color=("#64748b", "#374151"), command=lambda: self._step_gallery(1)).pack(side="left")
        ctk.CTkButton(ctrl, text="Klasörde Göster", width=124, height=34, fg_color=("#64748b", "#374151"), command=self._gal_reveal).pack(side="right", padx=(6, 0))
        ctk.CTkButton(ctrl, text="Aç", width=70, height=34, fg_color=self.accent, command=self._gal_open).pack(side="right")

    def _refresh_gallery(self) -> None:
        self.gallery_images = scan_gallery_images(Path(self.cfg.get("download_dir")))
        self.gallery_index = 0
        self._render_gallery_current()

    def _step_gallery(self, delta: int) -> None:
        if not self.gallery_images:
            return
        self.gallery_index = (self.gallery_index + delta) % len(self.gallery_images)
        self._render_gallery_current()

    def _render_gallery_current(self) -> None:
        if not self.gallery_images:
            self.gal_img_lbl.configure(image=None, text="İndirme klasöründe henüz görsel bulunamadı.")
            self.gal_info_lbl.configure(text="0 / 0")
            return
        p = self.gallery_images[self.gallery_index]
        try:
            img = Image.open(p).convert("RGB")
            img.thumbnail((720, 470))
            cimg = ctk.CTkImage(light_image=img, dark_image=img, size=img.size)
            self.gallery_ctk_img = cimg
            self.gal_img_lbl.configure(image=cimg, text="")
        except Exception as exc:
            self.gal_img_lbl.configure(image=None, text=f"Açılamadı: {exc}")
        self.gal_info_lbl.configure(text=f"{self.gallery_index + 1} / {len(self.gallery_images)}  •  {p.name}")

    def _gal_open(self) -> None:
        if self.gallery_images:
            open_path(str(self.gallery_images[self.gallery_index]))

    def _gal_reveal(self) -> None:
        if self.gallery_images:
            reveal_in_explorer(str(self.gallery_images[self.gallery_index]))

    # ------------------------------------------------------------ History Page
    def _build_history_page(self) -> None:
        page = ctk.CTkFrame(self.main_area, fg_color="transparent")
        page.grid_columnconfigure(0, weight=1)
        page.grid_rowconfigure(2, weight=1)
        self.pages["history"] = page

        hdr = ctk.CTkFrame(page, fg_color="transparent")
        hdr.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        ctk.CTkLabel(hdr, text=self.t("history_title") + " & İstatistikler", font=ctk.CTkFont(size=22, weight="bold"), text_color=TEXT_MAIN).pack(side="left")
        ctk.CTkButton(hdr, text=self.t("history_clear"), width=130, height=34, fg_color=("#64748b", "#374151"), hover_color=DANGER, command=self._clear_history).pack(side="right")
        ctk.CTkButton(hdr, text="📤 CSV Dışa Aktar", width=136, height=34, fg_color=self.accent, hover_color=self.accent_hover, command=self._export_history_csv).pack(side="right", padx=(0, 8))

        self.stats_bar = ctk.CTkFrame(page, fg_color=CARD_BG, corner_radius=12)
        self.stats_bar.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        self.stats_lbl = ctk.CTkLabel(self.stats_bar, text="İstatistikler hesaplanıyor...", font=ctk.CTkFont(size=12, weight="bold"), text_color=TEXT_MAIN, anchor="w")
        self.stats_lbl.pack(fill="x", padx=14, pady=10)

        self.history_scroll = ctk.CTkScrollableFrame(page, fg_color=CARD_BG, corner_radius=12)
        self.history_scroll.grid(row=2, column=0, sticky="nsew")
        self.history_scroll.grid_columnconfigure(0, weight=1)

    # ----------------------------------------------------------- Settings Page
    def _build_settings_page(self) -> None:
        page = ctk.CTkScrollableFrame(self.main_area, fg_color="transparent")
        page.grid_columnconfigure(0, weight=1)
        self.pages["settings"] = page

        ctk.CTkLabel(page, text=self.t("settings_title"), font=ctk.CTkFont(size=22, weight="bold"), text_color=TEXT_MAIN).grid(row=0, column=0, sticky="w", pady=(0, 10))

        # Appearance & Language
        app_card = ctk.CTkFrame(page, fg_color=CARD_BG, corner_radius=12)
        app_card.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        ctk.CTkLabel(app_card, text=self.t("settings_appearance"), font=ctk.CTkFont(size=13, weight="bold"), text_color=TEXT_MAIN).pack(padx=16, pady=(12, 6), anchor="w")
        row_a = ctk.CTkFrame(app_card, fg_color="transparent")
        row_a.pack(fill="x", padx=16, pady=(0, 12))
        ctk.CTkLabel(row_a, text=self.t("settings_lang"), text_color=SUBTLE).pack(side="left", padx=(0, 6))
        self.lang_menu = ctk.CTkOptionMenu(row_a, values=list(LANG_MAP.keys()), width=104, height=32, fg_color=self.accent)
        self.lang_menu.pack(side="left", padx=(0, 14))
        ctk.CTkLabel(row_a, text=self.t("settings_theme"), text_color=SUBTLE).pack(side="left", padx=(0, 6))
        self.theme_menu = ctk.CTkOptionMenu(row_a, values=list(THEME_MODES.keys()), width=96, height=32, fg_color=self.accent)
        self.theme_menu.pack(side="left", padx=(0, 14))
        ctk.CTkLabel(row_a, text=self.t("settings_accent"), text_color=SUBTLE).pack(side="left", padx=(0, 6))
        self.accent_menu = ctk.CTkOptionMenu(row_a, values=list(ACCENT_PRESETS.keys()), width=104, height=32, fg_color=self.accent)
        self.accent_menu.pack(side="left", padx=(0, 14))
        ctk.CTkLabel(row_a, text="Hız:", text_color=SUBTLE).pack(side="left", padx=(0, 6))
        self.rate_menu = ctk.CTkOptionMenu(row_a, values=list(RATE_MAP.keys()), width=96, height=32, fg_color=("#64748b", "#374151"))
        self.rate_menu.pack(side="left")

        # Download & Behavior
        card = ctk.CTkFrame(page, fg_color=CARD_BG, corner_radius=12)
        card.grid(row=2, column=0, sticky="ew", pady=(0, 10))
        card.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(card, text=self.t("settings_dir"), font=ctk.CTkFont(size=13, weight="bold"), text_color=TEXT_MAIN).grid(row=0, column=0, padx=16, pady=(12, 4), sticky="w")
        dir_row = ctk.CTkFrame(card, fg_color="transparent")
        dir_row.grid(row=1, column=0, padx=16, pady=(0, 10), sticky="ew")
        dir_row.grid_columnconfigure(0, weight=1)
        self.dir_var = tk.StringVar()
        ctk.CTkEntry(dir_row, textvariable=self.dir_var, height=34).grid(row=0, column=0, sticky="ew", padx=(0, 8))
        ctk.CTkButton(dir_row, text=self.t("settings_pick"), width=90, height=34, command=self._choose_download_dir).grid(row=0, column=1)

        ctk.CTkLabel(card, text=self.t("settings_template"), font=ctk.CTkFont(size=13, weight="bold"), text_color=TEXT_MAIN).grid(row=2, column=0, padx=16, pady=(4, 4), sticky="w")
        tmpl_row = ctk.CTkFrame(card, fg_color="transparent")
        tmpl_row.grid(row=3, column=0, padx=16, pady=(0, 10), sticky="ew")
        tmpl_row.grid_columnconfigure(1, weight=1)
        self.tmpl_menu = ctk.CTkOptionMenu(tmpl_row, values=list(FILENAME_TEMPLATES.keys()) + ["Özel"], width=160, height=32, fg_color=self.accent, command=self._on_template_preset)
        self.tmpl_menu.grid(row=0, column=0, padx=(0, 8))
        self.custom_tmpl_var = tk.StringVar()
        ctk.CTkEntry(tmpl_row, textvariable=self.custom_tmpl_var, height=32).grid(row=0, column=1, sticky="ew")

        self.org_var = tk.BooleanVar(value=True)
        ctk.CTkCheckBox(card, text=self.t("settings_org"), variable=self.org_var).grid(row=4, column=0, padx=16, pady=3, sticky="w")
        self.embed_thumb_var = tk.BooleanVar(value=True)
        ctk.CTkCheckBox(card, text=self.t("settings_thumb"), variable=self.embed_thumb_var).grid(row=5, column=0, padx=16, pady=3, sticky="w")
        self.open_after_var = tk.BooleanVar(value=False)
        ctk.CTkCheckBox(card, text=self.t("settings_open_after"), variable=self.open_after_var).grid(row=6, column=0, padx=16, pady=3, sticky="w")

        arch_row = ctk.CTkFrame(card, fg_color="transparent")
        arch_row.grid(row=7, column=0, padx=16, pady=3, sticky="ew")
        self.skip_dup_var = tk.BooleanVar(value=True)
        ctk.CTkCheckBox(arch_row, text=self.t("settings_archive"), variable=self.skip_dup_var).pack(side="left")
        self.arch_count_lbl = ctk.CTkLabel(arch_row, text="", text_color=SUBTLE, font=ctk.CTkFont(size=11))
        self.arch_count_lbl.pack(side="left", padx=10)
        ctk.CTkButton(arch_row, text=self.t("settings_archive_clear"), width=110, height=26, fg_color=("#64748b", "#374151"), hover_color=DANGER, command=self._clear_archive).pack(side="right")

        self.tray_close_var = tk.BooleanVar(value=False)
        ctk.CTkCheckBox(card, text=self.t("settings_tray"), variable=self.tray_close_var).grid(row=8, column=0, padx=16, pady=(3, 12), sticky="w")

        # Cookies
        ck_card = ctk.CTkFrame(page, fg_color=CARD_BG, corner_radius=12)
        ck_card.grid(row=3, column=0, sticky="ew", pady=(0, 10))
        ck_card.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(ck_card, text=self.t("settings_cookies"), font=ctk.CTkFont(size=13, weight="bold"), text_color=TEXT_MAIN).grid(row=0, column=0, padx=16, pady=(12, 4), sticky="w")
        self.cookie_menu = ctk.CTkOptionMenu(ck_card, values=list(COOKIE_MAP.keys()), height=34, fg_color=self.accent)
        self.cookie_menu.grid(row=1, column=0, padx=16, pady=(0, 8), sticky="ew")
        cfile_row = ctk.CTkFrame(ck_card, fg_color="transparent")
        cfile_row.grid(row=2, column=0, padx=16, pady=(0, 12), sticky="ew")
        cfile_row.grid_columnconfigure(0, weight=1)
        self.cookie_file_var = tk.StringVar()
        ctk.CTkEntry(cfile_row, textvariable=self.cookie_file_var, placeholder_text="cookies.txt", height=32).grid(row=0, column=0, sticky="ew", padx=(0, 8))
        ctk.CTkButton(cfile_row, text=self.t("settings_pick"), width=90, height=32, command=self._choose_cookie_file).grid(row=0, column=1)

        # Engine & Desktop Shortcut
        eng_card = ctk.CTkFrame(page, fg_color=CARD_BG, corner_radius=12)
        eng_card.grid(row=4, column=0, sticky="ew", pady=(0, 10))
        eng_card.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(eng_card, text=self.t("settings_engine"), font=ctk.CTkFont(size=13, weight="bold"), text_color=TEXT_MAIN).grid(row=0, column=0, padx=16, pady=(12, 4), sticky="w")
        self.engine_info_lbl = ctk.CTkLabel(eng_card, text="...", text_color=SUBTLE, font=ctk.CTkFont(size=12), anchor="w")
        self.engine_info_lbl.grid(row=1, column=0, padx=16, pady=(0, 12), sticky="ew")
        ctk.CTkButton(eng_card, text="🖥 Masaüstü Kısayolu", width=155, height=34, fg_color=("#64748b", "#374151"), command=self._make_shortcut).grid(row=0, column=1, rowspan=2, padx=(0, 8), pady=12)
        self.update_btn = ctk.CTkButton(eng_card, text=self.t("settings_update_btn"), width=155, height=34, fg_color=self.accent, hover_color=self.accent_hover, command=self._start_ytdlp_update)
        self.update_btn.grid(row=0, column=2, rowspan=2, padx=(0, 16), pady=12)

        save_bar = ctk.CTkFrame(page, fg_color="transparent")
        save_bar.grid(row=5, column=0, sticky="ew", pady=(4, 10))
        ctk.CTkLabel(save_bar, text=f"Portable: {self.cfg.config_path}", font=ctk.CTkFont(size=11), text_color=SUBTLE).pack(side="left")
        ctk.CTkButton(save_bar, text=self.t("settings_save"), width=180, height=40, font=ctk.CTkFont(size=14, weight="bold"), fg_color=SUCCESS, hover_color="#059669", command=self._save_settings_from_ui).pack(side="right")
        ctk.CTkButton(save_bar, text="❓ Tanıtımı Göster", width=136, height=40, fg_color=("#64748b", "#374151"), command=self._show_welcome_dialog).pack(side="right", padx=(0, 8))

    # ------------------------------------------------------------ UI Helpers
    def _load_settings_into_ui(self) -> None:
        self.dir_var.set(self.cfg.get("download_dir"))
        self.org_var.set(bool(self.cfg.get("organize_by_platform", True)))
        self.embed_thumb_var.set(bool(self.cfg.get("embed_thumbnail", True)))
        self.open_after_var.set(bool(self.cfg.get("open_folder_after_download", False)))
        self.skip_dup_var.set(bool(self.cfg.get("skip_duplicates", True)))
        self.tray_close_var.set(bool(self.cfg.get("minimize_to_tray", False)))
        self.playlist_var.set(bool(self.cfg.get("allow_playlist", False)))
        self.sub_var.set(bool(self.cfg.get("download_subtitles", False)))
        self.clip_watch_var.set(bool(self.cfg.get("clipboard_watcher", False)))

        self.lang_menu.set(LANG_REVERSE.get(self.cfg.get("language", "tr"), "Türkçe"))
        self.theme_menu.set(self.cfg.get("theme_mode", "Koyu"))
        self.accent_menu.set(self.cfg.get("accent_color", "Mavi"))
        self.rate_menu.set(RATE_REVERSE.get(float(self.cfg.get("rate_limit_mbps", 0)), "Limitsiz"))

        preset = self.cfg.get("filename_template_preset", "Başlık [ID]")
        self.tmpl_menu.set(preset)
        self.custom_tmpl_var.set(self.cfg.get("custom_filename_template", FILENAME_TEMPLATES["Başlık [ID]"]))
        self.arch_count_lbl.configure(text=f"({len(self.cfg.archive)} kayıt)")

        mode_label = MODE_REVERSE.get(self.cfg.get("default_mode", "auto"), "Otomatik")
        self.mode_menu.set(mode_label)
        self._on_mode_changed(mode_label)
        self.cookie_menu.set(COOKIE_REVERSE.get(self.cfg.get("cookie_source", "none"), "Yok (Anonim)"))
        self.cookie_file_var.set(self.cfg.get("cookie_file", ""))

    def _on_template_preset(self, preset: str) -> None:
        if preset in FILENAME_TEMPLATES:
            self.custom_tmpl_var.set(FILENAME_TEMPLATES[preset])

    def _save_settings_from_ui(self) -> None:
        new_lang = LANG_MAP.get(self.lang_menu.get(), "tr")
        new_theme = self.theme_menu.get()
        new_accent = self.accent_menu.get()
        need_rebuild = (new_lang != self.lang) or (new_accent != self.cfg.get("accent_color", "Mavi"))

        self.cfg.set("download_dir", self.dir_var.get().strip())
        self.cfg.set("organize_by_platform", bool(self.org_var.get()))
        self.cfg.set("embed_thumbnail", bool(self.embed_thumb_var.get()))
        self.cfg.set("open_folder_after_download", bool(self.open_after_var.get()))
        self.cfg.set("skip_duplicates", bool(self.skip_dup_var.get()))
        self.cfg.set("minimize_to_tray", bool(self.tray_close_var.get()))
        self.cfg.set("allow_playlist", bool(self.playlist_var.get()))
        self.cfg.set("download_subtitles", bool(self.sub_var.get()))
        self.cfg.set("clipboard_watcher", bool(self.clip_watch_var.get()))
        self.cfg.set("cookie_source", COOKIE_MAP.get(self.cookie_menu.get(), "none"))
        self.cfg.set("cookie_file", self.cookie_file_var.get().strip())
        self.cfg.set("filename_template_preset", self.tmpl_menu.get())
        self.cfg.set("custom_filename_template", self.custom_tmpl_var.get().strip())
        self.cfg.set("language", new_lang)
        self.cfg.set("theme_mode", new_theme)
        self.cfg.set("accent_color", new_accent)
        self.cfg.set("rate_limit_mbps", RATE_MAP.get(self.rate_menu.get(), 0.0))

        self.lang = new_lang
        ctk.set_appearance_mode(THEME_MODES.get(new_theme, "dark"))
        self.accent, self.accent_hover = ACCENT_PRESETS.get(new_accent, ACCENT_PRESETS["Mavi"])
        if need_rebuild:
            self._rebuild_ui()
        messagebox.showinfo(APP_NAME, self.t("settings_saved_msg"))

    def _make_shortcut(self) -> None:
        target = Path(sys.executable) if getattr(sys, "frozen", False) else Path(__file__).resolve()
        try:
            lnk = create_desktop_shortcut(target, APP_NAME)
            messagebox.showinfo(APP_NAME, f"Masaüstü kısayolu oluşturuldu:\n{lnk}")
        except Exception as exc:
            messagebox.showerror(APP_NAME, str(exc))

    def _export_log(self) -> None:
        f = filedialog.asksaveasfilename(defaultextension=".txt", initialfile="exdownloader_log.txt", filetypes=[("Metin Dosyası", "*.txt")])
        if not f:
            return
        Path(f).write_text(self.log_box.get("1.0", "end"), encoding="utf-8")
        messagebox.showinfo(APP_NAME, f"Log kaydedildi:\n{f}")

    def _clear_archive(self) -> None:
        if messagebox.askyesno(APP_NAME, "Tekrar indirme arşivi sıfırlansın mı?"):
            self.cfg.clear_archive()
            self.arch_count_lbl.configure(text="(0 kayıt)")

    def _refresh_engine_info(self) -> None:
        try:
            import gallery_dl  # type: ignore
            import instaloader  # type: ignore
            import yt_dlp

            ext = get_external_ytdlp_path(self.cfg.app_dir)
            ext_txt = f" | Harici: v{get_external_ytdlp_version(ext)}" if ext else ""
            self.engine_info_lbl.configure(
                text=f"yt-dlp: {yt_dlp.version.__version__} • gallery-dl: {gallery_dl.__version__} • instaloader: {instaloader.__version__}{ext_txt}"
            )
        except Exception as exc:
            self.engine_info_lbl.configure(text=str(exc))

    def _start_ytdlp_update(self) -> None:
        self.update_btn.configure(state="disabled")
        self._show_page("download")

        def _worker() -> None:
            try:
                update_standalone_ytdlp(self.cfg.app_dir, log=self._log_message, progress=self._set_progress)
                self.after(0, self._refresh_engine_info)
                self.after(0, lambda: messagebox.showinfo(APP_NAME, "yt-dlp.exe başarıyla güncellendi!"))
            except Exception as exc:
                self._log_message(f"❌ Güncelleme hatası: {exc}")
                self.after(0, lambda m=str(exc): messagebox.showerror(APP_NAME, f"Güncelleme hatası:\n{m}"))
            finally:
                self.after(0, lambda: self.update_btn.configure(state="normal"))

        threading.Thread(target=_worker, daemon=True).start()

    # ------------------------------------------------------- Clipboard & Tray
    def _poll_clipboard(self) -> None:
        if self.clip_watch_var.get() and not self.is_busy:
            try:
                text = self.clipboard_get().strip()
                if text.startswith(("http://", "https://")) and text != self.last_clipboard_url and detect_platform(text) != "Diğer":
                    self.last_clipboard_url = text
                    self.url_var.set(text)
                    self._log_message(f"📋 Panodan algılandı ({detect_platform(text)}): {text}")
            except tk.TclError:
                pass
        self.after(1000, self._poll_clipboard)

    def _on_close_window(self) -> None:
        if HAS_TRAY and self.cfg.get("minimize_to_tray", False):
            self._minimize_to_tray()
        else:
            self._quit_app()

    def _minimize_to_tray(self) -> None:
        if not HAS_TRAY:
            return
        self.withdraw()
        if self.tray_icon is not None:
            return
        icon_img = Image.open(str(self.icon_path)).convert("RGBA") if self.icon_path.exists() else Image.new("RGBA", (64, 64), (59, 130, 246, 255))
        menu = pystray.Menu(
            pystray.MenuItem(self.t("tray_show"), lambda _i, _m: self.after(0, self._restore_from_tray), default=True),
            pystray.MenuItem(self.t("tray_paste_dl"), lambda _i, _m: self.after(0, self._tray_paste)),
            pystray.MenuItem(self.t("tray_quit"), lambda _i, _m: self.after(0, self._quit_app)),
        )
        self.tray_icon = pystray.Icon(APP_NAME, icon_img, APP_NAME, menu)
        threading.Thread(target=self.tray_icon.run, daemon=True).start()

    def _restore_from_tray(self) -> None:
        self.deiconify()
        self.lift()
        self.focus_force()

    def _tray_paste(self) -> None:
        self._restore_from_tray()
        self._paste_url()

    def _quit_app(self) -> None:
        try:
            if self.tray_icon is not None:
                self.tray_icon.stop()
                self.tray_icon = None
        except Exception:
            pass
        self.destroy()

    # ----------------------------------------------------------- Helpers
    def _choose_download_dir(self) -> None:
        folder = filedialog.askdirectory(initialdir=self.dir_var.get() or str(Path.home()))
        if folder:
            self.dir_var.set(folder)

    def _choose_cookie_file(self) -> None:
        f = filedialog.askopenfilename(title="cookies.txt Seç", filetypes=[("Netscape Cookie", "*.txt"), ("Tümü", "*.*")])
        if f:
            self.cookie_file_var.set(f)
            self.cookie_menu.set("cookies.txt Dosyası")

    def _open_download_dir(self) -> None:
        d = Path(self.cfg.get("download_dir"))
        d.mkdir(parents=True, exist_ok=True)
        open_path(str(d))

    def _paste_url(self) -> None:
        try:
            text = self.clipboard_get().strip()
            if text:
                self.last_clipboard_url = text
                self.url_var.set(text)
        except tk.TclError:
            pass

    def _on_url_changed(self) -> None:
        url = self.url_var.get().strip()
        if not url:
            self.platform_badge.configure(text=self.t("platform_waiting"), fg_color=("#cbd5e1", "#252a35"), text_color=TEXT_MAIN)
            return
        plat = detect_platform(url)
        self.platform_badge.configure(text=plat, fg_color=PLATFORM_COLORS.get(plat, "#6b7280"), text_color="#000000" if plat == "TikTok" else "#ffffff")

    def _on_mode_changed(self, mode_label: str) -> None:
        mode = MODE_MAP.get(mode_label, "auto")
        if mode == "audio":
            self.quality_label.configure(text=self.t("lbl_audio_quality"))
            self.quality_menu.configure(values=["320 kbps", "192 kbps", "128 kbps"])
            self.quality_menu.set("320 kbps")
            self.format_label.configure(text=self.t("lbl_audio_format"))
            self.format_menu.configure(values=["mp3", "m4a", "wav"])
            self.format_menu.set("mp3")
        elif mode == "photo":
            self.quality_label.configure(text=self.t("lbl_photo_res"))
            self.quality_menu.configure(values=["Orijinal (En İyi)"])
            self.quality_menu.set("Orijinal (En İyi)")
            self.format_label.configure(text=self.t("lbl_format"))
            self.format_menu.configure(values=["Orijinal (JPG/PNG)"])
            self.format_menu.set("Orijinal (JPG/PNG)")
        else:
            self.quality_label.configure(text=self.t("lbl_quality"))
            self.quality_menu.configure(values=["En İyi", "4K (2160p)", "1440p", "1080p", "720p", "480p", "360p"])
            self.quality_menu.set("En İyi")
            self.format_label.configure(text=self.t("lbl_format"))
            self.format_menu.configure(values=["mp4", "mkv", "webm"])
            self.format_menu.set("mp4")

    def _log_message(self, msg: str) -> None:
        def _append() -> None:
            if not hasattr(self, "log_box"):
                return
            self.log_box.configure(state="normal")
            self.log_box.insert("end", msg + "\n")
            self.log_box.see("end")
            self.log_box.configure(state="disabled")

        self.after(0, _append)

    def _conv_log(self, msg: str) -> None:
        def _append() -> None:
            self.conv_log_box.configure(state="normal")
            self.conv_log_box.insert("end", msg + "\n")
            self.conv_log_box.see("end")
            self.conv_log_box.configure(state="disabled")

        self.after(0, _append)

    def _set_progress(self, value: float, text: str) -> None:
        def _update() -> None:
            self.progress_bar.set(max(0.0, min(1.0, value)))
            self.status_label.configure(text=text)

        self.after(0, _update)

    def _set_busy(self, busy: bool) -> None:
        self.is_busy = busy

        def _update() -> None:
            state = "disabled" if busy else "normal"
            self.download_btn.configure(state=state)
            self.analyze_btn.configure(state=state)
            self.batch_start_btn.configure(state=state)
            self.prof_btn.configure(state=state)
            self.cancel_btn.configure(state="normal" if busy else "disabled")

        self.after(0, _update)

    def _cancel_download(self) -> None:
        self.cancel_event.set()
        self._log_message("İptal isteği gönderildi...")
        self._set_progress(0, "İptal ediliyor...")

    def _build_options(self) -> DownloadOptions:
        mode = MODE_MAP.get(self.mode_menu.get(), "auto")
        q_val = self.quality_menu.get()
        f_val = self.format_menu.get()
        bitrate = "192" if "192" in q_val else ("128" if "128" in q_val else "320")
        return DownloadOptions(
            mode=mode,
            quality=q_val,
            video_format=f_val if f_val in ("mp4", "mkv", "webm") else "mp4",
            audio_format=f_val if f_val in ("mp3", "m4a", "wav") else "mp3",
            audio_bitrate=bitrate,
            download_subtitles=bool(self.sub_var.get()),
            subtitle_lang=self.cfg.get("subtitle_lang", "tr,en"),
            embed_thumbnail=bool(self.cfg.get("embed_thumbnail", True)),
            allow_playlist=bool(self.playlist_var.get()),
            clip_start=self.clip_start_var.get().strip(),
            clip_end=self.clip_end_var.get().strip(),
            filename_template=self.cfg.get_active_template(),
            rate_limit_mbps=float(self.cfg.get("rate_limit_mbps", 0.0)),
            live_from_start=bool(self.live_var.get()),
        )

    # -------------------------------------------------------------- Analyze
    def _start_analyze(self) -> None:
        url = self.url_var.get().strip()
        if not url:
            messagebox.showwarning(APP_NAME, "Lütfen bir bağlantı girin.")
            return
        if self.is_busy:
            return
        self._set_busy(True)
        self._set_progress(0.2, "Bağlantı analiz ediliyor...")

        def _worker() -> None:
            try:
                info = analyze_url(url, cookie_source=self.cfg.get("cookie_source", "none"), cookie_file=self.cfg.get("cookie_file", ""))
                self.current_info = info
                self.after(0, lambda: self._display_info(info))
                if info.thumbnail_url:
                    self._fetch_thumbnail(info.thumbnail_url)
                self._set_progress(0, "Analiz tamamlandı.")
                self._log_message(f"Bulundu: [{info.platform}] {info.title} ({info.media_type})")
            except Exception as exc:
                self._log_message(f"Analiz hatası: {exc}")
                self._set_progress(0, "Analiz başarısız.")
            finally:
                self._set_busy(False)

        threading.Thread(target=_worker, daemon=True).start()

    def _display_info(self, info: MediaInfo) -> None:
        self.preview_title.configure(text=info.title)
        meta_parts = [info.platform, info.uploader]
        if info.duration_text:
            meta_parts.append(f"Süre: {info.duration_text}")
        if info.is_playlist:
            meta_parts.append(f"{info.playlist_count} video")
        self.preview_meta.configure(text="  •  ".join(p for p in meta_parts if p))
        if MODE_MAP.get(self.mode_menu.get(), "auto") in ("auto", "video") and info.qualities:
            self.quality_menu.configure(values=info.qualities)
            self.quality_menu.set(info.qualities[0])

    def _fetch_thumbnail(self, thumb_url: str) -> None:
        try:
            resp = requests.get(thumb_url, timeout=12, headers={"User-Agent": "Mozilla/5.0"})
            if resp.status_code == 200:
                img = Image.open(io.BytesIO(resp.content)).convert("RGB")
                img.thumbnail((164, 92))
                ctk_img = ctk.CTkImage(light_image=img, dark_image=img, size=img.size)
                self.thumb_image = ctk_img
                self.after(0, lambda: self.thumb_label.configure(image=ctk_img, text=""))
        except Exception:
            pass

    # ------------------------------------------------------- Single Download
    def _start_single_download(self) -> None:
        url = self.url_var.get().strip()
        if not url:
            messagebox.showwarning(APP_NAME, "Lütfen indirmek için bir bağlantı girin.")
            return
        if self.is_busy:
            return
        if self.cfg.get("skip_duplicates", True) and self.cfg.is_archived(url):
            if not messagebox.askyesno(APP_NAME, "Bu bağlantı daha önce indirilmiş (Arşiv). Yine de indirilsin mi?"):
                self._log_message(f"⏭ Arşivde mevcut, atlandı: {url}")
                return

        delay_sec = DELAY_MAP.get(self.delay_menu.get(), 0)
        self.cancel_event.clear()
        self._set_busy(True)
        opts = self._build_options()
        base_dir = Path(self.cfg.get("download_dir"))
        org = bool(self.cfg.get("organize_by_platform", True))
        c_src = self.cfg.get("cookie_source", "none")
        c_file = self.cfg.get("cookie_file", "")

        def _worker() -> None:
            try:
                if delay_sec > 0:
                    self._log_message(f"⏱ Zamanlayıcı aktif: {delay_sec // 60} dk sonra başlayacak...")
                    for rem in range(delay_sec, 0, -1):
                        if self.cancel_event.is_set():
                            raise DownloadCancelled("Zamanlayıcı iptal edildi.")
                        m, s = divmod(rem, 60)
                        self._set_progress(0, f"Başlamaya kalan: {m:02d}:{s:02d}")
                        time.sleep(1)

                self._set_progress(0.05, "İndirme başlatılıyor...")
                self._log_message("─" * 56)
                self._log_message(f"Başlatıldı: {url}")
                files, title, plat, m_type = download_media(
                    url=url, options=opts, base_download_dir=base_dir, organize_by_platform=org,
                    cookie_source=c_src, cookie_file=c_file, log=self._log_message,
                    progress=self._set_progress, cancel_event=self.cancel_event,
                )
                self.cfg.add_history(title, url, plat, m_type, files)
                self.cfg.mark_archived(url)
                self.after(0, lambda: self.arch_count_lbl.configure(text=f"({len(self.cfg.archive)} kayıt)"))
                self._set_progress(1.0, f"Tamamlandı! ({len(files)} dosya)")
                self._log_message(f"✅ Başarılı! {len(files)} dosya kaydedildi.")
                if self.cfg.get("open_folder_after_download") and files:
                    self.after(0, lambda: reveal_in_explorer(files[0]))
            except DownloadCancelled:
                self._set_progress(0, "İndirme iptal edildi.")
                self._log_message("⚠ İndirme iptal edildi.")
            except Exception as exc:
                self._set_progress(0, "Hata oluştu!")
                self._log_message(f"❌ Hata: {exc}")
                self.after(0, lambda m=str(exc): messagebox.showerror(APP_NAME, f"İndirme tamamlanamadı:\n\n{m[:500]}"))
            finally:
                self._set_busy(False)

        threading.Thread(target=_worker, daemon=True).start()

    def _extract_batch_links_ui(self) -> None:
        raw = self.batch_textbox.get("1.0", "end")
        urls = extract_urls_from_text(raw)
        if not urls:
            messagebox.showwarning(APP_NAME, "Metin içinde geçerli http/https bağlantısı bulunamadı.")
            return
        self.batch_textbox.delete("1.0", "end")
        self.batch_textbox.insert("1.0", "\n".join(urls))
        summary = summarize_url_platforms(urls)
        parts = " • ".join(f"{k}: {v}" for k, v in summary.items())
        self.batch_status.configure(text=f"{len(urls)} link ayıklandı ({parts})")

    def _add_favorite_ui(self) -> None:
        raw = self.fav_entry_var.get().strip()
        if not raw:
            return
        plat = detect_platform(raw) if raw.startswith("http") else "Instagram"
        self.cfg.add_favorite(raw[:40], raw, plat)
        self.fav_entry_var.set("")
        self.fav_summary_lbl.configure(text=f"Kayıtlı favori: {len(self.cfg.favorites)}  •  Son eklenen: {raw[:45]}")

    def _load_favorites_to_batch(self) -> None:
        if not self.cfg.favorites:
            messagebox.showinfo(APP_NAME, "Henüz kayıtlı favori yok.")
            return
        lines = []
        for f in self.cfg.favorites:
            tgt = f.get("target", "").strip()
            if tgt.startswith("http"):
                lines.append(tgt)
            elif tgt:
                lines.append(f"https://www.instagram.com/{tgt.lstrip('@')}/")
        cur = self.batch_textbox.get("1.0", "end").strip()
        merged = (cur + "\n" if cur else "") + "\n".join(lines)
        self.batch_textbox.delete("1.0", "end")
        self.batch_textbox.insert("1.0", merged)
        self.batch_status.configure(text=f"{len(lines)} favori kuyruğa eklendi.")

    # ---------------------------------------------- Parallel Batch & Profile
    def _start_batch_download(self) -> None:
        raw = self.batch_textbox.get("1.0", "end").strip()
        urls = extract_urls_from_text(raw)
        if not urls:
            messagebox.showwarning(APP_NAME, "Lütfen en az bir geçerli bağlantı (http/https) girin.")
            return
        if self.is_busy:
            return
        skip_dup = bool(self.cfg.get("skip_duplicates", True))
        workers = int(self.parallel_menu.get() or 1)
        make_zip = bool(self.zip_var.get())
        self.cancel_event.clear()
        self._set_busy(True)
        self._show_page("download")
        plat_info = " • ".join(f"{k}: {v}" for k, v in summarize_url_platforms(urls).items())
        self._log_message(f"Karışık/toplu indirme: {len(urls)} link ({plat_info})")
        opts = self._build_options()
        base_dir = Path(self.cfg.get("download_dir"))
        org = bool(self.cfg.get("organize_by_platform", True))
        c_src = self.cfg.get("cookie_source", "none")
        c_file = self.cfg.get("cookie_file", "")

        def _worker() -> None:
            ok = fail = skipped = done_count = 0
            all_files: list[str] = []
            lock = threading.Lock()

            def _run_one(url: str) -> None:
                nonlocal ok, fail, skipped, done_count
                if self.cancel_event.is_set():
                    return
                if skip_dup and self.cfg.is_archived(url):
                    with lock:
                        skipped += 1
                        done_count += 1
                    self._log_message(f"⏭ Arşivde mevcut, atlandı: {url}")
                    return
                try:
                    files, title, plat, m_type = download_media(
                        url=url, options=opts, base_download_dir=base_dir, organize_by_platform=org,
                        cookie_source=c_src, cookie_file=c_file, log=self._log_message,
                        progress=lambda v, m: self._set_progress((done_count + v) / len(urls), m),
                        cancel_event=self.cancel_event,
                    )
                    with lock:
                        all_files.extend(files)
                        self.cfg.add_history(title, url, plat, m_type, files)
                        self.cfg.mark_archived(url)
                        ok += 1
                except DownloadCancelled:
                    pass
                except Exception as exc:
                    with lock:
                        fail += 1
                    self._log_message(f"❌ Hata ({url}): {exc}")
                finally:
                    with lock:
                        done_count += 1
                    self._set_progress(done_count / len(urls), f"Toplu: {done_count}/{len(urls)}")

            try:
                with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
                    list(ex.map(_run_one, urls))
                if make_zip and all_files:
                    zp = create_zip_bundle(all_files, base_dir, "Toplu_Indirme")
                    if zp:
                        self._log_message(f"📦 ZIP paketi oluşturuldu: {zp}")
                summary = f"Toplu bitti: {ok} başarılı, {skipped} atlandı, {fail} hatalı."
                self._set_progress(1.0 if ok else 0.0, summary)
                self._log_message(summary)
                self.after(0, lambda: self.batch_status.configure(text=summary))
                self.after(0, lambda: self.arch_count_lbl.configure(text=f"({len(self.cfg.archive)} kayıt)"))
            finally:
                self._set_busy(False)

        threading.Thread(target=_worker, daemon=True).start()

    def _start_profile_download(self) -> None:
        user = self.prof_user_var.get().strip()
        if not user:
            messagebox.showwarning(APP_NAME, "Lütfen bir @kullaniciadi girin.")
            return
        if self.is_busy:
            return
        plat = self.prof_platform.get()
        p_mode = PROFILE_MODE_MAP.get(self.prof_mode.get(), "posts")
        limit = 0 if self.prof_limit_menu.get() == "Tümü" else int(self.prof_limit_menu.get())
        make_zip = bool(self.zip_var.get())
        self.cancel_event.clear()
        self._set_busy(True)
        self._show_page("download")
        base_dir = Path(self.cfg.get("download_dir"))
        c_src = self.cfg.get("cookie_source", "none")
        c_file = self.cfg.get("cookie_file", "")

        def _worker() -> None:
            try:
                files = download_profile_media(
                    platform=plat, username=user, limit=limit, output_dir=base_dir, profile_mode=p_mode,
                    cookie_source=c_src, cookie_file=c_file, log=self._log_message,
                    progress=self._set_progress, cancel_event=self.cancel_event,
                )
                if make_zip and files:
                    zp = create_zip_bundle(files, base_dir, f"{plat}_{user.lstrip('@')}")
                    if zp:
                        self._log_message(f"📦 ZIP paketi oluşturuldu: {zp}")
                self.cfg.add_history(f"{plat} @{user.lstrip('@')} ({p_mode})", f"@{user.lstrip('@')}", plat, p_mode, files)
                self._log_message(f"✅ Profil tamamlandı: {len(files)} dosya kaydedildi.")
                self._set_progress(1.0, f"Profil tamamlandı ({len(files)} dosya)")
            except Exception as exc:
                self._log_message(f"❌ Profil hatası: {exc}")
                self._set_progress(0, "Profil indirme hatası")
                self.after(0, lambda m=str(exc): messagebox.showerror(APP_NAME, f"Profil indirilemedi:\n{m}"))
            finally:
                self._set_busy(False)

        threading.Thread(target=_worker, daemon=True).start()

    # ------------------------------------------------------------ Local Tools
    def _pick_convert_file(self) -> None:
        f = filedialog.askopenfilename(title="Video / Ses Dosyası Seç", filetypes=[("Medya Dosyaları", "*.mp4 *.mkv *.webm *.mov *.avi *.mp3 *.m4a *.wav *.flac"), ("Tüm Dosyalar", "*.*")])
        if f:
            self.selected_convert_file = f
            self.conv_file_label.configure(text=f)

    def _run_tool_bg(self, fn) -> None:
        ff = get_ffmpeg_location()
        if not ff:
            messagebox.showerror(APP_NAME, "FFmpeg bulunamadı!")
            return
        out_dir = Path(self.cfg.get("download_dir")) / "Donusturulenler"

        def _worker() -> None:
            try:
                out_file = fn(ff, out_dir)
                self.cfg.add_history(out_file.name, str(out_file), "FFmpeg", out_file.suffix.lstrip("."), [str(out_file)])
                self.after(0, lambda: reveal_in_explorer(str(out_file)))
            except Exception as exc:
                self._conv_log(f"❌ Hata: {exc}")
                self.after(0, lambda m=str(exc): messagebox.showerror(APP_NAME, f"İşlem hatası:\n{m}"))

        threading.Thread(target=_worker, daemon=True).start()

    def _start_conversion(self) -> None:
        if not self.selected_convert_file:
            messagebox.showwarning(APP_NAME, "Lütfen önce dönüştürülecek bir dosya seçin.")
            return
        in_path = Path(self.selected_convert_file)
        target = CONVERT_MAP.get(self.conv_format_menu.get(), "mp3")
        s_t = self.conv_start_var.get().strip()
        e_t = self.conv_end_var.get().strip()
        norm = bool(self.norm_var.get())
        self._run_tool_bg(
            lambda ff, od: convert_media_file(in_path, target, od, ff, start_time=s_t, end_time=e_t, normalize_audio=norm, log=self._conv_log)
        )

    def _tool_mute(self) -> None:
        if not self.selected_convert_file:
            messagebox.showwarning(APP_NAME, "Önce yukarıdan bir video seçin.")
            return
        self._run_tool_bg(lambda ff, od: mute_video(Path(self.selected_convert_file), od, ff, log=self._conv_log))

    def _tool_add_audio(self) -> None:
        if not self.selected_convert_file:
            messagebox.showwarning(APP_NAME, "Önce yukarıdan bir video seçin.")
            return
        audio = filedialog.askopenfilename(title="Eklenecek Ses Dosyasını Seç", filetypes=[("Ses", "*.mp3 *.m4a *.wav *.aac *.ogg"), ("Tümü", "*.*")])
        if not audio:
            return
        self._run_tool_bg(lambda ff, od: add_or_replace_audio(Path(self.selected_convert_file), Path(audio), od, ff, log=self._conv_log))

    def _tool_concat(self) -> None:
        if not self.selected_convert_file:
            messagebox.showwarning(APP_NAME, "Önce yukarıdan 1. videoyu seçin.")
            return
        v2 = filedialog.askopenfilename(title="Birleştirilecek 2. Videoyu Seç", filetypes=[("Video", "*.mp4 *.mkv *.webm *.mov *.avi"), ("Tümü", "*.*")])
        if not v2:
            return
        self._run_tool_bg(lambda ff, od: concat_two_videos(Path(self.selected_convert_file), Path(v2), od, ff, log=self._conv_log))

    def _tool_burn_sub(self) -> None:
        if not self.selected_convert_file:
            messagebox.showwarning(APP_NAME, "Önce yukarıdan bir video seçin.")
            return
        sub = filedialog.askopenfilename(title="Altyazı Dosyasını Seç (.srt / .vtt)", filetypes=[("Altyazı", "*.srt *.vtt"), ("Tümü", "*.*")])
        if not sub:
            return
        self._run_tool_bg(lambda ff, od: burn_subtitles(Path(self.selected_convert_file), Path(sub), od, ff, log=self._conv_log))

    def _tool_transcribe(self) -> None:
        if not self.selected_convert_file:
            messagebox.showwarning(APP_NAME, "Önce yukarıdan bir video/ses dosyası seçin.")
            return
        self._run_tool_bg(lambda _ff, od: transcribe_media_optional(Path(self.selected_convert_file), od, log=self._conv_log))

    def _tool_img_jpg(self) -> None:
        files = filedialog.askopenfilenames(title="Görsel Seç (WEBP/PNG/BMP/JPG)", filetypes=[("Görseller", "*.webp *.png *.bmp *.jpg *.jpeg"), ("Tümü", "*.*")])
        if not files:
            return
        out_dir = Path(self.cfg.get("download_dir")) / "Donusturulenler"
        try:
            saved = convert_images_to_jpg([Path(f) for f in files], out_dir, max_width=1080)
            self._conv_log(f"✅ {len(saved)} görsel JPG (1080px max) olarak kaydedildi: {out_dir}")
            if saved:
                reveal_in_explorer(str(saved[0]))
        except Exception as exc:
            self._conv_log(f"❌ Görsel dönüştürme hatası: {exc}")

    def _tool_watermark(self) -> None:
        if not self.selected_convert_file:
            messagebox.showwarning(APP_NAME, "Önce yukarıdan bir görsel seçin.")
            return
        dialog = ctk.CTkInputDialog(text="Filigran yazısını girin:", title="Filigran Ekle")
        txt = dialog.get_input() or ""
        if not txt.strip():
            return
        out_dir = Path(self.cfg.get("download_dir")) / "Donusturulenler"
        try:
            out = apply_watermark_to_image(Path(self.selected_convert_file), out_dir, text=txt)
            self._conv_log(f"✅ Filigran eklendi: {out.name}")
            reveal_in_explorer(str(out))
        except Exception as exc:
            self._conv_log(f"❌ Filigran hatası: {exc}")

    def _tool_edit_id3(self) -> None:
        if not self.selected_convert_file:
            messagebox.showwarning(APP_NAME, "Önce yukarıdan bir MP3/M4A dosyası seçin.")
            return
        ff = get_ffmpeg_location()
        if not ff:
            return
        win = ctk.CTkToplevel(self)
        win.title("MP3 / Medya Etiket Düzenleyici (ID3)")
        win.geometry("420x310")
        win.transient(self)
        win.grab_set()
        v_title, v_artist, v_album, v_year = tk.StringVar(), tk.StringVar(), tk.StringVar(), tk.StringVar()
        for label, var in (("Başlık:", v_title), ("Sanatçı:", v_artist), ("Albüm:", v_album), ("Yıl:", v_year)):
            row = ctk.CTkFrame(win, fg_color="transparent")
            row.pack(fill="x", padx=16, pady=6)
            ctk.CTkLabel(row, text=label, width=70, anchor="w").pack(side="left")
            ctk.CTkEntry(row, textvariable=var).pack(side="left", fill="x", expand=True)

        def _save() -> None:
            try:
                out_dir = Path(self.cfg.get("download_dir")) / "Donusturulenler"
                out = edit_audio_metadata(Path(self.selected_convert_file), out_dir, ff, v_title.get(), v_artist.get(), v_album.get(), v_year.get())
                self._conv_log(f"✅ Etiket güncellendi: {out.name}")
                win.destroy()
                reveal_in_explorer(str(out))
            except Exception as exc:
                messagebox.showerror(APP_NAME, str(exc))

        ctk.CTkButton(win, text="💾 Kaydet", height=36, fg_color=SUCCESS, command=_save).pack(pady=14)

    def _tool_batch_rename(self) -> None:
        folder = filedialog.askdirectory(title="Toplu Yeniden Adlandırılacak Klasör", initialdir=self.cfg.get("download_dir"))
        if not folder:
            return
        dialog = ctk.CTkInputDialog(text="Dosya ön ekini girin (ör. Tatil):", title="Toplu Yeniden Adlandır")
        prefix = (dialog.get_input() or "").strip()
        if not prefix:
            return
        try:
            res = batch_rename_files(Path(folder), prefix)
            self._conv_log(f"✅ {len(res)} dosya yeniden adlandırıldı ({prefix}_001...).")
            open_path(folder)
        except Exception as exc:
            self._conv_log(f"❌ Yeniden adlandırma hatası: {exc}")

    # --------------------------------------------------------------- History
    def _refresh_history_list(self) -> None:
        if hasattr(self, "stats_lbl"):
            st = compute_download_stats(self.cfg.history, Path(self.cfg.get("download_dir")))
            size_txt = f"{st['disk_mb'] / 1024:.2f} GB" if st["disk_mb"] >= 1024 else f"{st['disk_mb']:.1f} MB"
            top_plat = next(iter(st["platforms"].items()), ("-", 0))
            self.stats_lbl.configure(
                text=f"📊 İndirme: {st['total_downloads']}  •  Dosya (Disk): {st['disk_files']}  •  Boyut: {size_txt}  •  Favori Platform: {top_plat[0]} ({top_plat[1]})"
            )
        for child in self.history_scroll.winfo_children():
            child.destroy()
        if not self.cfg.history:
            ctk.CTkLabel(self.history_scroll, text=self.t("history_empty"), text_color=SUBTLE, font=ctk.CTkFont(size=13)).grid(row=0, column=0, pady=30)
            return
        for idx, item in enumerate(self.cfg.history[:100]):
            row = ctk.CTkFrame(self.history_scroll, fg_color=("#e2e8f0", "#232732"), corner_radius=8)
            row.grid(row=idx, column=0, sticky="ew", padx=8, pady=4)
            row.grid_columnconfigure(0, weight=1)
            title = str(item.get("title", "Medya"))[:70]
            meta = f"{item.get('time', '')}  •  {item.get('platform', '')}  •  {item.get('media_type', '')}  •  {item.get('count', 0)} dosya"
            ctk.CTkLabel(row, text=title, font=ctk.CTkFont(size=13, weight="bold"), text_color=TEXT_MAIN, anchor="w").grid(row=0, column=0, padx=12, pady=(8, 0), sticky="w")
            ctk.CTkLabel(row, text=meta, font=ctk.CTkFont(size=11), text_color=SUBTLE, anchor="w").grid(row=1, column=0, padx=12, pady=(0, 8), sticky="w")
            files = item.get("files") or []
            if files:
                first = files[0]
                ctk.CTkButton(row, text=self.t("btn_open"), width=56, height=28, fg_color=self.accent, hover_color=self.accent_hover, command=lambda f=first: open_path(f)).grid(row=0, column=1, rowspan=2, padx=(4, 4), pady=8)
                ctk.CTkButton(row, text=self.t("btn_folder"), width=68, height=28, fg_color=("#64748b", "#374151"), command=lambda f=first: reveal_in_explorer(f)).grid(row=0, column=2, rowspan=2, padx=(0, 10), pady=8)

    def _export_history_csv(self) -> None:
        if not self.cfg.history:
            messagebox.showinfo(APP_NAME, "Dışa aktarılacak indirme geçmişi yok.")
            return
        f = filedialog.asksaveasfilename(
            defaultextension=".csv",
            initialfile="exdownloader_gecmis.csv",
            filetypes=[("CSV (Excel)", "*.csv")],
        )
        if not f:
            return
        export_history_csv(self.cfg.history, Path(f))
        messagebox.showinfo(APP_NAME, f"Geçmiş CSV olarak kaydedildi:\n{f}")

    def _clear_history(self) -> None:
        if messagebox.askyesno(APP_NAME, "İndirme geçmişi temizlensin mi? (Dosyalarınız silinmez)"):
            self.cfg.clear_history()
            self._refresh_history_list()


def _run_cli(argv: list[str]) -> int:
    import argparse

    parser = argparse.ArgumentParser(prog=APP_NAME, description="ExDownloader CLI Medya İndirici")
    parser.add_argument("--cli", action="store_true", help="Komut satırı modunda çalıştır")
    parser.add_argument("urls", nargs="*", help="İndirilecek bağlantılar veya karışık metin")
    parser.add_argument("--mode", choices=["auto", "video", "audio", "photo"], default="auto")
    parser.add_argument("--quality", default="En İyi")
    parser.add_argument("--out", default="")
    args = parser.parse_args(argv)

    cfg = ConfigManager()
    urls = extract_urls_from_text(" ".join(args.urls))
    if not urls:
        print("Geçerli URL bulunamadı.")
        return 1

    out_dir = Path(args.out) if args.out else Path(cfg.get("download_dir"))
    opts = DownloadOptions(mode=args.mode, quality=args.quality)
    exit_code = 0
    for url in urls:
        try:
            files, title, plat, m_type = download_media(
                url=url,
                options=opts,
                base_download_dir=out_dir,
                organize_by_platform=True,
                cookie_source=cfg.get("cookie_source", "none"),
                cookie_file=cfg.get("cookie_file", ""),
                log=print,
            )
            cfg.add_history(title, url, plat, m_type, files)
            cfg.mark_archived(url)
            print(f"[OK] {plat} -> {len(files)} dosya indirildi.")
        except Exception as exc:
            print(f"[HATA] {url}: {exc}")
            exit_code = 1
    return exit_code


def main() -> None:
    if "--cli" in sys.argv:
        raise SystemExit(_run_cli(sys.argv[1:]))
    app = ExDownloaderApp()
    app.mainloop()


if __name__ == "__main__":
    main()
