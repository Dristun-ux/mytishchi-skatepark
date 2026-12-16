"""Crop of a photo enlarged with a pixel grid, for picking calibration points by eye (camcal.py).

    python map/tools/grid_crop.py <photo> <out.jpg> [x0,y0,x1,y1]

Grid every 25 px (labels every 100) on wide crops, every 10 px (labels every 50) on crops up to 300 px;
labels are pixel coordinates of the original photo.
"""
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

FONT = str(Path(__import__("matplotlib").__file__).parent / "mpl-data/fonts/ttf/DejaVuSans.ttf")


def main(a):
    im = Image.open(a[0]).convert("RGB")
    W, H = im.size
    x0, y0, x1, y1 = [int(v) for v in a[2].split(",")] if len(a) > 2 else [0, 0, W, H]
    im = im.crop((x0, y0, x1, y1))
    s = max(1, int(1400 / (x1 - x0)))
    im = im.resize(((x1 - x0) * s, (y1 - y0) * s), Image.LANCZOS)
    d = ImageDraw.Draw(im)
    f = ImageFont.truetype(FONT, 11)
    step, label = (25, 100) if (x1 - x0) > 300 else (10, 50)
    for x in range(-(-x0 // step) * step, x1, step):
        X = (x - x0) * s
        big = x % label == 0
        d.line([(X, 0), (X, im.size[1])], fill=(255, 255, 0) if big else (0, 255, 255), width=1)
        if big:
            d.text((X + 2, 2), str(x), fill=(255, 255, 0), font=f)
    for y in range(-(-y0 // step) * step, y1, step):
        Y = (y - y0) * s
        big = y % label == 0
        d.line([(0, Y), (im.size[0], Y)], fill=(255, 255, 0) if big else (0, 255, 255), width=1)
        if big:
            d.text((2, Y + 2), str(y), fill=(255, 255, 0), font=f)
    im.save(a[1], quality=90)


if __name__ == "__main__":
    main(sys.argv[1:])
