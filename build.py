"""Build script to compile Yüksel Çınar into a single portable Windows EXE."""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def find_ffmpeg() -> Path | None:
    try:
        import imageio_ffmpeg  # type: ignore

        p = Path(imageio_ffmpeg.get_ffmpeg_exe())
        if p.exists():
            return p
    except Exception:
        pass
    which = shutil.which("ffmpeg")
    return Path(which) if which else None


def main() -> int:
    dist_dir = ROOT / "dist"
    build_dir = ROOT / "build"
    ffmpeg_path = find_ffmpeg()
    if ffmpeg_path:
        # Copy to local build staging name ffmpeg.exe so bundled binary has standard name
        staged_ffmpeg = ROOT / "ffmpeg.exe"
        if ffmpeg_path.resolve() != staged_ffmpeg.resolve():
            shutil.copy2(ffmpeg_path, staged_ffmpeg)
        print(f"[BUILD] Bundling FFmpeg: {staged_ffmpeg} ({staged_ffmpeg.stat().st_size / 1024 / 1024:.1f} MB)")
    else:
        staged_ffmpeg = None
        print("[BUILD] WARNING: FFmpeg not found, building without bundled ffmpeg.")

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--windowed",
        "--name",
        "YukselCinar",
        "--collect-all",
        "customtkinter",
        "--collect-all",
        "yt_dlp",
        "--collect-all",
        "gallery_dl",
        "--collect-all",
        "instaloader",
        "--collect-all",
        "certifi",
        "--collect-all",
        "truststore",
        "--collect-all",
        "pystray",
        "--collect-all",
        "tkinterdnd2",
        "--hidden-import",
        "PIL._tkinter_finder",
        "--hidden-import",
        "imageio_ffmpeg",
        "--distpath",
        str(dist_dir),
        "--workpath",
        str(build_dir),
    ]

    icon_path = ROOT / "app_icon.ico"
    if icon_path.exists():
        cmd += ["--icon", str(icon_path), "--add-data", f"{icon_path};."]

    if staged_ffmpeg and staged_ffmpeg.exists():
        cmd += ["--add-binary", f"{staged_ffmpeg};."]

    cmd.append(str(ROOT / "app.py"))

    print("[BUILD] Running PyInstaller...")
    result = subprocess.run(cmd, cwd=str(ROOT))
    if result.returncode == 0:
        built_exe = dist_dir / "YukselCinar.exe"
        final_exe = dist_dir / "Yüksel Çınar.exe"
        if built_exe.exists():
            if final_exe.exists():
                final_exe.unlink()
            built_exe.rename(final_exe)
            size_mb = final_exe.stat().st_size / (1024 * 1024)
            print(f"[BUILD] SUCCESS: {final_exe} ({size_mb:.1f} MB)")
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
