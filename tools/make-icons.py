#!/usr/bin/env python3
"""make-icons.py - the emulator's icon, bridge/icon.svg, and the formats the systems want. Needs Pillow.
  make-icons.py <output folder>      app.ico (Windows), app.icns (macOS), app.png (Linux, 512 px), wizard-*.bmp (the installer)

A white shape on a colour of its own, for the whole family: the console on blue for the emulator, the USB drive on orange for the mods,
the crate with a record on green for the toolkit. The small sizes have a drawing of their own, on the pixel grid.
"""
import math
import os
import sys

from PIL import Image, ImageColor, ImageDraw

S = 8  # drawn this many times larger, then reduced
CORNER = 61 / 256


# Every shape is (kind, 1 white or 0 cut out, numbers). A half is the upper half of a disc.
def box(c, x, y, w, h, r=0):
    return "box", c, (x, y, w, h, r)


def disc(c, x, y, r):
    return "disc", c, (x, y, r)


def half(c, x, y, r):
    return "half", c, (x, y, r)


TOP, BOTTOM = "#1fbcf7", "#0a6cff"

# The console: two jogs, the screen, the faders and the pads.
FULL = [box(1, 42, 72, 172, 112, 24), box(0, 119, 88, 18, 13, 3.5), box(0, 125.5, 111, 5, 58, 2.5), box(0, 119, 134, 18, 11, 4)]
for jog in (86, 170):
    FULL += [disc(0, jog, 118, 29), disc(1, jog, 118, 21), box(0, jog - 3, 101, 6, 13, 3)]
    FULL += [box(0, jog + k * 21.5 - 7.5, 159, 15, 10, 3) for k in (-1, 0, 1)]
SMALL = {
    16: [box(1, 2, 4, 12, 8, 2), disc(0, 5, 8, 2), disc(0, 11, 8, 2)],
    20: [box(1, 2, 5, 16, 10, 2.5), disc(0, 6, 10, 3), disc(0, 14, 10, 3), disc(1, 6, 10, 1), disc(1, 14, 10, 1)],
    24: [box(1, 3, 5, 18, 14, 3)] + [s for x in (8, 16) for s in (disc(0, x, 10, 3), disc(1, x, 10, 1))]
        + [box(0, x, 15, 2, 2) for x in (5, 9, 13, 17)],
    32: [box(1, 4, 8, 24, 16, 3.5), box(0, 15, 10, 2, 2), box(0, 15, 14, 2, 8, 1)]
        + [s for x in (10, 22) for s in (disc(0, x, 14, 4), disc(1, x, 14, 2))]
        + [box(0, x, 20, 2, 2) for x in (6, 9, 12, 18, 21, 24)],
    40: [box(1, 6, 11, 28, 18, 4), box(0, 18, 13, 4, 2), box(0, 19, 17, 2, 10, 1), box(0, 18, 21, 4, 2)]
        + [s for x in (12.5, 27.5) for s in (disc(0, x, 17.5, 4.5), disc(1, x, 17.5, 3.5), box(0, x - .5, 15, 1, 2))]
        + [box(0, x, 24, 2, 2) for x in (8, 12, 16, 22, 26, 30)],
    48: [box(1, 7, 13, 34, 22, 5), box(0, 22, 16, 4, 3, .5), box(0, 23, 21, 2, 11, 1), box(0, 22, 25, 4, 3, 1)]
        + [s for x in (15, 33) for s in (disc(0, x, 21, 6), disc(1, x, 21, 4), box(0, x - 1, 17, 2, 3))]
        + [box(0, x, 30, 3, 2) for x in (9, 13, 17, 28, 32, 36)],
}


def tile_outline(size=256.0):
    """The tile on `size` units: straight sides, corners a little fuller than a quarter of a circle."""
    c = CORNER * size
    angles = [math.pi / 2 * k / 40 for k in range(41)]
    corner = [(c * (1 - math.cos(a) ** .95), c * (1 - math.sin(a) ** .95)) for a in angles]
    points = []
    for turn in range(4):
        for x, y in corner:
            for _ in range(turn):
                x, y = size - y, x
            points.append((x, y))
    return points


def icon(size):
    """The tile with the mark, `size` pixels wide."""
    n = size * S
    shapes, unit = (SMALL[size], S) if size in SMALL else (FULL, n / 256)
    mark = Image.new("L", (n, n))
    draw = ImageDraw.Draw(mark)
    for kind, white, numbers in shapes:
        x, y, *rest = [v * unit for v in numbers]
        fill = 255 * white
        if kind == "box":
            w, h, r = rest
            draw.rounded_rectangle([x, y, x + w - 1, y + h - 1], r, fill=fill)
        elif kind == "disc":
            draw.ellipse([x - rest[0], y - rest[0], x + rest[0] - 1, y + rest[0] - 1], fill=fill)
        else:
            draw.pieslice([x - rest[0], y - rest[0], x + rest[0] - 1, y + rest[0] - 1], 180, 360, fill=fill)
    top, bottom = ImageColor.getrgb(TOP), ImageColor.getrgb(BOTTOM)
    column = Image.new("RGB", (1, n))
    column.putdata([tuple(round(a + (b - a) * y / (n - 1)) for a, b in zip(top, bottom)) for y in range(n)])
    tile = column.resize((n, n))
    tile.paste("white", (0, 0), mark)
    mask = Image.new("L", (n, n))
    ImageDraw.Draw(mask).polygon([(x * S, y * S) for x, y in tile_outline(size)], fill=255)
    small = tile.resize((size, size), Image.LANCZOS).convert("RGBA")
    small.putalpha(mask.resize((size, size), Image.LANCZOS))
    return small


def svg():
    """The same drawing as a vector."""
    out = []
    for kind, white, numbers in FULL:
        fill = "#fff" if white else "#000"
        if kind == "box":
            out.append('<rect x="{:g}" y="{:g}" width="{:g}" height="{:g}" rx="{:g}" fill="{}"/>'.format(*numbers, fill))
        elif kind == "disc":
            out.append('<circle cx="{:g}" cy="{:g}" r="{:g}" fill="{}"/>'.format(*numbers, fill))
        else:
            x, y, r = numbers
            out.append(f'<path d="M{x - r:g} {y:g}a{r:g} {r:g} 0 0 1 {2 * r:g} 0z" fill="{fill}"/>')
    outline = "M" + "L".join(f"{x:.2f} {y:.2f}" for x, y in tile_outline()) + "Z"
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256"><defs><linearGradient id="g" x2="0" y2="1">'
            f'<stop stop-color="{TOP}"/><stop offset="1" stop-color="{BOTTOM}"/></linearGradient><mask id="m">{"".join(out)}</mask></defs>'
            f'<path d="{outline}" fill="url(#g)"/><path d="M0 0h256v256H0z" fill="#fff" mask="url(#m)"/></svg>\n')


def framed(width, height, content, color=(0, 0, 0, 0)):
    """The icon with some room around it."""
    im = Image.new("RGBA", (width, height), color)
    im.alpha_composite(icon(content), ((width - content) // 2, (height - content) // 2))
    return im


if __name__ == "__main__":
    out = sys.argv[1]
    os.makedirs(out, exist_ok=True)
    sizes = (16, 20, 24, 32, 40, 48, 64, 128, 256)
    icon(256).save(os.path.join(out, "app.ico"), sizes=[(s, s) for s in sizes], append_images=[icon(s) for s in sizes[:-1]])
    framed(1024, 1024, 824).save(os.path.join(out, "app.icns"))  # the margin macOS's own icons have
    icon(512).save(os.path.join(out, "app.png"))
    for s in (55, 83, 110, 138):  # the Windows installer, at 100, 150, 200 and 250%: the corner of its pages
        framed(s, s, s - 4, "white").convert("RGB").save(os.path.join(out, f"wizard-small-{s}.bmp"))
    for w, h in ((164, 314), (246, 459), (328, 604), (410, 797)):  # and the side of the last one
        framed(w, h, round(w * .62), "#23252b").convert("RGB").save(os.path.join(out, f"wizard-side-{w}.bmp"))
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "bridge", "icon.svg"), "w", encoding="utf-8", newline="\n") as file:
        file.write(svg())
