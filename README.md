# ⚡ ExDownloader — Portable Medya İndirici & FFmpeg Stüdyosu

**🇹🇷 Türkçe** | [🇬🇧 English](README.en.md)

![Version](https://img.shields.io/badge/version-4.1.0-3b82f6)
![Platform](https://img.shields.io/badge/platform-Windows-0078d4)
![Python](https://img.shields.io/badge/python-3.12-3776ab)
![License](https://img.shields.io/badge/license-MIT-10b981)

Instagram (fotoğraf, çoklu galeri/carousel, Reels, HD PP, hikaye), TikTok (filigransız video & fotoğraf slaytları), YouTube (4K, Shorts, oynatma listesi, MP3, altyazı, canlı yayın) ve **1000+ site** için tek EXE, %100 portable medya indirici, dönüştürücü ve düzenleme stüdyosu.

> **English Summary:** *ExDownloader* is an all-in-one portable Windows media downloader and FFmpeg studio built with Python, CustomTkinter, `yt-dlp`, `gallery-dl`, `instaloader`, and bundled FFmpeg. Supports single/carousel Instagram photos, watermark-free TikTok videos & slideshows, YouTube 4K/MP3/playlists, messy mixed-link batch extraction, local media conversion/editing, gallery preview, system tray, mini mode, TR/EN UI, and CLI mode.

---

## Özellikler

### İndirme Motorları
- **Instagram (3 Katmanlı Fotoğraf & Galeri Motoru):**
  1. `embed/captioned` JSON/HTML çıkarıcısı (herkese açık tekli foto ve çoklu carousel gönderiler).
  2. `instaloader` (tam çözünürlüklü sidecar/galeri yedek katmanı).
  3. `gallery-dl` (`truststore` SSL desteğiyle aynı işlem içinde).
  - Ayrıca kullanıcı adından **Gönderiler**, **HD Profil Fotoğrafı (PP)** ve çerezli **Hikaye (Stories)** indirme.
- **TikTok:** Filigransız video, ses (MP3/M4A/WAV) ve `/photo/` slayt gönderileri.
- **YouTube & 1000+ Site:** `En İyi / 4K / 1440p / 1080p / 720p / 480p / 360p`, MP4/MKV/WEBM, MP3 (320/192/128 kbps), M4A, WAV, altyazı, oynatma listesi ve canlı yayın kayıt (`--live-from-start`).
- **Karışık / Kirli Metinden Toplu İndirme:** Cümlelerin, virgüllerin, parantezlerin veya aynı satırın içine yapıştırılan karışık linkleri otomatik ayıklar, tekrar edenleri eler ve **1–3 eşzamanlı** indirir.
- **Tek Tık `yt-dlp Güncelle`:** Portable olarak exe yanına en güncel `yt-dlp.exe`'yi indirir.

### Araçlar & FFmpeg Stüdyosu
- **Kesme / Kırpma & Zamanlayıcı:** İndirmeden önce `Başlangıç → Bitiş` zaman aralığı ve `5 dk – 1 saat` gecikmeli başlatma.
- **Dönüştürücü:** `MP3 (320k)`, `M4A`, `WAV`, `GIF`, `MP4 (Sıkıştırılmış)` ve hedef boyut sıkıştırma (**WhatsApp `<16 MB`**, **Discord `<25 MB`**, **`50 MB` altı**).
- **Video & Ses İşlemleri:** Ses dengeleme (`loudnorm`), Sessiz yap (`Mute`), Ses ekle/değiştir, 2 video birleştirme, Altyazı gömme (`.srt` / `.vtt` hardsub), opsiyonel yerel `Whisper` altyazı çıkarıcı.
- **Fotoğraf & Dosya Araçları:** `WEBP/PNG → JPG (1080px)`, yazı filigranı, kayıpsız `MP3/M4A` ID3 etiket düzenleyici, toplu yeniden adlandırma ve `ZIP` paketleme.

### Kullanım Kolaylığı
- **Dahili Galeri** (`◀ Önceki / Sonraki ▶`), **İstatistik Paneli** ve **CSV Geçmiş Dışa Aktarma**.
- **Favori / Kanal Takip** listesi ve **Tekrar İndirme Engeli (Arşiv)**.
- **Pano İzleyici**, **Sürükle-Bırak** (`tkinterdnd2`), **Mini Mod (`Ctrl+M`)**, **Sistem Tepsisi** (`pystray`), **Özel Açılış Tanıtımı**.
- **Türkçe / English** dil desteği, **Koyu / Açık / Sistem** tema ve **6 vurgu rengi**.
- **Windows Yerel SSL (`truststore`)** ve otomatik `Node.js / Deno` JS runtime algılama.

---

## Kurulum & Kaynak Koddan Çalıştırma

```bash
git clone https://github.com/ExperKiller5724/ExDownloader.git
cd ExDownloader
pip install -r requirements.txt
python app.py
```

### Tek Portable EXE Derleme

```bash
python make_icon.py
python build.py
```

Çıktı: `dist/ExDownloader.exe` (FFmpeg gömülü, kurulumsuz).

---

## CLI (Komut Satırı) Kullanımı

```bash
python app.py --cli "https://www.instagram.com/p/XXXX/" --mode photo
python app.py --cli "https://youtu.be/XXXX" --mode audio --out C:\Muzik
```

Derlenmiş exe ile de aynı şekilde `--cli` parametresi çalışır.

---

## Çerez (Cookies) Notu

Herkese açık bağlantılar çerez gerektirmeden indirilir. Giriş gerektiren Instagram gönderileri, hikayeler veya bot doğrulaması isteyen YouTube bağlantıları için **Ayarlar > Çerezler** bölümünden isteğe bağlı olarak `cookies.txt` dosyası veya tarayıcı (`Chrome / Edge / Firefox / Opera / Brave`) seçilebilir.

---

## Yasal Uyarı

Bu araç yalnızca kişisel kullanım ve herkese açık içeriklerin yedeklenmesi amacıyla geliştirilmiştir. Telif hakkı bulunan içerikleri izinsiz indirmeyiniz veya dağıtmayınız; ilgili platformların kullanım şartlarına uymak kullanıcının sorumluluğundadır.

## Lisans

[MIT](LICENSE)
