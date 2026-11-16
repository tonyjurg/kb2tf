"""Render a synthetic 'early print style' test page (modern serif font, no real blackletter).

It exists so you can run the whole pipeline end to end without a scan:

    python examples/make_sample_page.py sample.png
    page2fabric ocr projects/demo sample.png --doc demo

The page has a running head, a hyphenated line break, a signature mark and a
catchword. Use --skew to rotate it and exercise deskewing. Replace it with real
scans for anything that matters: Tesseract's modern Dutch model will not read
real Gothic type well (see README).
"""

import argparse
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HEAD = "Van de Practijcke"
LINES = [
    "Dese saecke is van groot belang voor de ghe-",
    "meyne luyden in alle steden ende dorpen van",
    "dit lant, want daer moet wel op gelet worden",
    "dat niemant en werde bedroghen door quade",
    "raet ofte door swacke gronden. Ende alsoo",
    "hebben de wyse mannen ghesproken ende ghe-",
    "schreven tot nut van allen die het lesen",
    "ofte hooren souden, op dat sy daer uyt mochten",
    "leeren wat recht is ende wat onrecht ghenoemt",
    "wort in de handelinghe der menschen onder",
    "malcanderen, soo in vrede als in oorloghe.",
    "Maer dit en is niet ghenoegh gheweest voor",
    "die ghene die den ganschen handel verstaen",
    "wilden, daerom is het noodich dat wy voort-",
]
SIGNATURE = "A2"
CATCHWORD = "varen"

_FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf",
    "/Library/Fonts/Times New Roman.ttf",
    "/System/Library/Fonts/Supplemental/Times New Roman.ttf",
    "C:\\Windows\\Fonts\\times.ttf",
    "DejaVuSerif.ttf",
]


def find_font(size: int):
    for cand in _FONT_CANDIDATES:
        try:
            return ImageFont.truetype(cand, size)
        except OSError:
            continue
    return ImageFont.load_default(size=size)


def render(width=1500, height=2100, size=42, skew=0.0) -> Image.Image:
    img = Image.new("L", (width, height), 244)
    d = ImageDraw.Draw(img)
    font = find_font(size)
    d.text((width * 0.30, 130), HEAD, font=font, fill=20)
    y = 300
    for line in LINES:
        d.text((170, y), line, font=font, fill=20)
        y += int(size * 1.55)
    d.text((170, height - 190), SIGNATURE, font=font, fill=20)
    d.text((width - 420, height - 190), CATCHWORD, font=font, fill=20)
    if skew:
        img = img.rotate(skew, resample=Image.BICUBIC, expand=True, fillcolor=244)
    return img


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out", type=Path)
    ap.add_argument("--skew", type=float, default=0.0, help="rotate by this many degrees")
    args = ap.parse_args()
    render(skew=args.skew).save(args.out)
    print(f"wrote {args.out}")
