#!/usr/bin/env python3
"""make-icons.py - the emulator's mark, bridge/icon.svg, as the formats the systems want. Needs Pillow.
  make-icons.py <output folder>      app.ico (Windows), app.icns (macOS), app.png (Linux, 512 px), wizard-*.bmp (the installer)

A waveform in three bands, as the console draws it. Up to 32 pixels it is drawn again on the pixel grid, with fewer bars below that:
only reduced, the bars would melt into one another."""
import os, sys
from PIL import Image, ImageDraw

S = 8                                                    # drawn this many times larger, then reduced
BANDS = ((1, "#2f7dff"), (.58, "#ff9f0a"), (.24, "#f4f3ef"))
BARS = (.34, .7, .5, 1, .62, .84, .4)
SMALL = {16: (2, 1, (6, 10, 8, 12, 6)), 20: (2, 1, (6, 12, 8, 14, 8)), 24: (2, 2, (6, 14, 10, 18, 8)), 32: (2, 2, (8, 16, 12, 22, 14, 18, 8))}       # size: width, gap, heights


def back(size):
    """The rounded square, a little lighter at the top."""
    n = size * S
    shade = Image.linear_gradient("L").resize((n, n))
    im = Image.composite(Image.new("RGBA", (n, n), "#08090b"), Image.new("RGBA", (n, n), "#1a1c21"), shade)
    mask = Image.new("L", (n, n))
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, n - 1, n - 1], n * 14.25 / 64, fill=255)
    im.putalpha(mask)
    return im


def icon(size):
    im = back(size)
    d = ImageDraw.Draw(im)

    def bar(x, width, height, color, round_ends=True):
        d.rounded_rectangle([x * S, (size - height) * S / 2, (x + width) * S - 1, (size + height) * S / 2 - 1], width * S / 2 if round_ends else 0, fill=color)
    if size in SMALL:
        width, gap, heights = SMALL[size]
        left = (size - len(heights) * width - (len(heights) - 1) * gap) / 2
        for i, h in enumerate(heights):
            white = max(2, 2 * round(h * .24 / 2))
            for height, (_, color) in zip((h, max(white + 2, 2 * round(h * .58 / 2)), white), BANDS):
                bar(left + i * (width + gap), width, height, color, height == h)
    else:
        k = size / 64
        for share, color in BANDS:
            for i, h in enumerate(BARS):
                bar((32 + (i - 3) * 6.75 - 2.375) * k, 4.75 * k, max(4.75, 41.25 * h * share) * k, color)
    return im.resize((size, size), Image.LANCZOS)


def framed(width, height, content, color=(0, 0, 0, 0)):
    """The mark with some room around it."""
    im = Image.new("RGBA", (width, height), color)
    im.alpha_composite(icon(content), ((width - content) // 2, (height - content) // 2))
    return im


if __name__ == "__main__":
    out = sys.argv[1]
    os.makedirs(out, exist_ok=True)
    sizes = (16, 20, 24, 32, 40, 48, 64, 128, 256)
    icon(256).save(os.path.join(out, "app.ico"), sizes=[(s, s) for s in sizes], append_images=[icon(s) for s in sizes[:-1]])
    framed(1024, 1024, 824).save(os.path.join(out, "app.icns"))                                              # the margin macOS's own icons have
    icon(512).save(os.path.join(out, "app.png"))
    for s in (55, 83, 110, 138):                                                                        # the Windows installer, at 100, 150, 200 and 250%: the corner of its pages
        framed(s, s, s - 4, "white").convert("RGB").save(os.path.join(out, f"wizard-small-{s}.bmp"))
    for w, h in ((164, 314), (246, 459), (328, 604), (410, 797)):                                       # and the side of the last one
        framed(w, h, round(w * .62), "#23252b").convert("RGB").save(os.path.join(out, f"wizard-side-{w}.bmp"))
