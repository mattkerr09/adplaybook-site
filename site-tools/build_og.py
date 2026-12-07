#!/usr/bin/env python3
"""Build the social preview and favicon sizes using Pillow."""

import argparse
import re
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("font", type=Path, help="TrueType or OpenType font file")
    parser.add_argument("--font-index", type=int, default=0, help="Face index for the title")
    args = parser.parse_args()
    site = Path(__file__).resolve().parents[1] / "site"

    css = (site / "starter-critical.css").read_text()
    palette = dict(re.findall(r"--(accent(?:-lo|-2)?):\s*(#[0-9a-fA-F]{6});", css))
    background = palette["accent-lo"]
    icon = Image.open(site / "apple-touch-icon.png").convert("RGB")
    icon.resize((192, 192), Image.Resampling.LANCZOS).save(site / "icon-192.png")
    icon.save(site / "favicon.ico", sizes=[(16, 16), (32, 32), (48, 48)])

    preview = Image.new("RGB", (1200, 630), background)
    draw = ImageDraw.Draw(preview)
    draw.rounded_rectangle((40, 40, 1159, 589), radius=32, outline="#313130", width=2)
    preview.paste(icon.resize((104, 104), Image.Resampling.LANCZOS), (92, 122))
    title_font = ImageFont.truetype(str(args.font), 108, index=args.font_index)
    subtitle_font = ImageFont.truetype(str(args.font), 34)
    draw.text((102, 265), "AdPlaybook", font=title_font, anchor="lt", fill=palette["accent"])
    draw.text((106, 410), "Make ads from your website and product photos.",
              font=subtitle_font, anchor="lt", fill=palette["accent-2"])
    preview.save(site / "og.png", optimize=True)


if __name__ == "__main__":
    main()
