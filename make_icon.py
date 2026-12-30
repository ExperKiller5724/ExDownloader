"""Generate a sleek multi-size ICO icon for Yüksel Çınar using Pillow."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw


def generate_icon(out_path: Path) -> Path:
    size = 512
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Rounded square gradient background (deep blue -> electric cyan-blue)
    mask = Image.new("L", (size, size), 0)
    mask_draw = ImageDraw.Draw(mask)
    mask_draw.rounded_rectangle((16, 16, size - 16, size - 16), radius=112, fill=255)

    grad = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    for y in range(size):
        t = y / (size - 1)
        r = int(20 * (1 - t) + 15 * t)
        g = int(42 * (1 - t) + 118 * t)
        b = int(95 * (1 - t) + 235 * t)
        ImageDraw.Draw(grad).line([(0, y), (size, y)], fill=(r, g, b, 255))

    img.paste(grad, (0, 0), mask)

    # Subtle glowing inner border
    draw.rounded_rectangle(
        (24, 24, size - 24, size - 24),
        radius=106,
        outline=(140, 220, 255, 110),
        width=6,
    )

    # Crisp white download arrow glyph
    # Vertical stem
    draw.rounded_rectangle((222, 112, 290, 286), radius=24, fill=(255, 255, 255, 255))
    # Arrowhead triangle
    draw.polygon(
        [(136, 254), (376, 254), (256, 376)],
        fill=(255, 255, 255, 255),
    )
    # Bottom tray bar (accent cyan-white)
    draw.rounded_rectangle((128, 392, 384, 426), radius=17, fill=(190, 242, 255, 255))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(
        out_path,
        format="ICO",
        sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)],
    )
    return out_path


if __name__ == "__main__":
    p = Path(__file__).resolve().parent / "app_icon.ico"
    generate_icon(p)
    print(f"Generated icon: {p} ({p.stat().st_size} bytes)")
