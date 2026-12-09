"""Draws the Windows app's icon (icon.ico: installer, Start menu, tray): the suite's green crosshair on
its dark square, as on the iPhone app and the project page (design: dgsgc.github.io design/README.md).
Small sizes get a heavier line so the tray icon stays crisp at 16 px.

    python windows/make_icon.py out.ico [preview.png]
"""

import sys

from PIL import Image, ImageDraw

BG = (23, 27, 33, 255)          # the iPhone icon's background
GREEN = (79, 176, 109, 255)     # the monitor's green, #4fb06d
SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)
SS = 8                          # drawn this many times larger, then shrunk (smooth edges)


def draw(size: int) -> Image.Image:
    n = size * SS
    img = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, n - 1, n - 1), radius=round(n * 0.2), fill=BG)
    small = size <= 24
    c = n / 2
    stroke = n * (0.095 if small else 0.068)          # the iPhone icon's line is 70/1024
    ring = n * (0.27 if small else 0.25)              # ring radius, to the middle of the line
    tick_out, tick_in = n * (0.42 if small else 0.32), n * (0.15 if small else 0.137)
    d.ellipse((c - ring - stroke / 2, c - ring - stroke / 2, c + ring + stroke / 2, c + ring + stroke / 2),
              outline=GREEN, width=round(stroke))
    h = stroke / 2
    for sx, sy in ((0, -1), (0, 1), (-1, 0), (1, 0)):
        a, b = tick_in, tick_out
        if sx == 0:
            y0, y1 = sorted((c + sy * a, c + sy * b))
            d.rectangle((c - h, y0, c + h, y1), fill=GREEN)
        else:
            x0, x1 = sorted((c + sx * a, c + sx * b))
            d.rectangle((x0, c - h, x1, c + h), fill=GREEN)
    return img.resize((size, size), Image.LANCZOS)


def main(argv):
    out = argv[1]
    images = [draw(s) for s in SIZES]
    images[-1].save(out, format="ICO", sizes=[(s, s) for s in SIZES], append_images=images[:-1])
    if len(argv) > 2:          # a strip of every size, for checking by eye
        strip = Image.new("RGBA", (sum(SIZES) + 10 * len(SIZES), 256), (240, 240, 240, 255))
        x = 0
        for im in images:
            strip.paste(im, (x, 0), im)
            x += im.width + 10
        strip.save(argv[2])


if __name__ == "__main__":
    main(sys.argv)
