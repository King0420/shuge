"""生成 Android 启动图标：深绿底 + 「书」字，与桌面版 brand-mark 同一套气质。"""

from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

SIZES = {"mdpi": 48, "hdpi": 72, "xhdpi": 96, "xxhdpi": 144, "xxxhdpi": 192}
FONT_CANDIDATES = [
    r"C:\Windows\Fonts\msyhbd.ttc",
    r"C:\Windows\Fonts\msyh.ttc",
    r"C:\Windows\Fonts\simhei.ttf",
    r"C:\Windows\Fonts\simsun.ttc",
]


def font_for(size: int) -> ImageFont.FreeTypeFont:
    for path in FONT_CANDIDATES:
        if Path(path).is_file():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def rounded_mask(size: int, radius: int) -> Image.Image:
    mask = Image.new("L", (size, size), 0)
    draw = ImageDraw.Draw(mask)
    draw.rounded_rectangle((0, 0, size - 1, size - 1), radius=radius, fill=255)
    return mask


def make_icon(size: int) -> Image.Image:
    scale = 4
    big = size * scale
    # 底色：深墨绿到暖纸色的对角渐变，和桌面版侧栏呼应
    base = Image.new("RGB", (big, big), "#1c211f")
    draw = ImageDraw.Draw(base)
    for i in range(big):
        ratio = i / max(1, big - 1)
        r = int(28 + (232 - 28) * ratio * 0.55)
        g = int(33 + (226 - 33) * ratio * 0.55)
        b = int(31 + (211 - 31) * ratio * 0.55)
        draw.line([(0, i), (big, i)], fill=(r, g, b))
    # 米色书页方块
    pad = int(big * 0.22)
    draw.rounded_rectangle(
        (pad, pad, big - pad, big - pad),
        radius=int(big * 0.10),
        fill=(245, 242, 236),
    )
    font = font_for(int((big - 2 * pad) * 0.78))
    text = "书"
    bbox = draw.textbbox((0, 0), text, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    draw.text(
        ((big - tw) / 2 - bbox[0], (big - th) / 2 - bbox[1]),
        text,
        font=font,
        fill=(32, 60, 49),
    )
    icon = base.resize((size, size), Image.LANCZOS)
    icon.putalpha(rounded_mask(size, int(size * 0.22)))
    return icon


def main() -> int:
    res = Path(__file__).resolve().parent / "res"
    for name, size in SIZES.items():
        folder = res / f"mipmap-{name}"
        folder.mkdir(parents=True, exist_ok=True)
        icon = make_icon(size)
        icon.save(folder / "ic_launcher.png")
        print(f"mipmap-{name}/ic_launcher.png {size}x{size}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
