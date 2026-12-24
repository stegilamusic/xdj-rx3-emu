#!/usr/bin/env python3
"""logos.py - the brands printed on the console, traced from the pictures in the firmware.

They are trademarks of their owners, so they are not part of this project: without this file's output the page writes the names in a plain
typeface. The firmware has them as pictures: Pioneer DJ and rekordbox in the start-up screen, Serato among the pictures of the player's
interface. Their outlines are traced here, on the computer of whoever supplied the firmware, and stay in the console's folder.

Usage: logos.py <logo.565, from boot-screen.py> <imagedata.dat> <output logos.js>
  writes window.LOGOS = {"pioneer": [width, height, "outline"], "rekordbox": ..., "serato": ...}
"""
import json, os, struct, sys
from array import array
from PIL import Image

W, H = 1280, 800
SERATO = 1969                                                # its number among the pictures of version 1.20


def grey(data, w, h):
    """A 16-bit picture as grey: the marks are white on black, green has the finest steps."""
    px = struct.unpack(f"<{w * h}H", data)
    return Image.frombytes("L", (w, h), bytes((v >> 5 & 63) * 255 // 63 for v in px))


def picture(path, number):
    """imagedata.dat: a table of 44 bytes for each picture (width, height at 4; position at 32), then the 16-bit pictures."""
    with open(path, "rb") as f:
        f.seek(number * 44)
        row = f.read(44)
        w, h = struct.unpack_from("<HH", row, 4)
        f.seek(struct.unpack_from("<I", row, 32)[0])
        return grey(f.read(w * h * 2), w, h)


def ink(im):
    """Cut to the mark: background to 0, mark to 255, two empty pixels all around."""
    low, high = im.getextrema()
    if high - low < 100:
        raise ValueError("an empty picture")
    im = im.point([max(0, min(255, round((v - low) * 255 / (high - low)))) for v in range(256)])
    box = im.point([255 * (v > 40) for v in range(256)]).getbbox()
    out = Image.new("L", (box[2] - box[0] + 4, box[3] - box[1] + 4))
    out.paste(im.crop(box), (2, 2))
    return out


def bands(im):
    """The rows of marks of the start-up screen, from the top."""
    rows = [im.crop((0, y, im.width, y + 1)).getextrema()[1] > 60 for y in range(im.height)] + [False]
    start, out = None, []
    for y, on in enumerate(rows):
        if on and start is None:
            start = y
        elif not on and start is not None:
            if y - start > 8:
                out.append(im.crop((0, start, im.width, y)))
            start = None
    return out


def sharpen(im, zoom, rounds=24):
    """The picture `zoom` times larger, with its edges where they were before it was made small. Enlarging alone rounds the corners and fills
    the small openings. So the enlarged picture is reduced again, compared with the original, and corrected by the difference, some times."""
    size = (im.width * zoom, im.height * zoom)
    want = array("f", (v / 255 for v in im.tobytes()))

    def scaled(values, start, end, how):
        return array("f", Image.frombytes("F", start, values.tobytes()).resize(end, how).tobytes())
    big = scaled(want, im.size, size, Image.BICUBIC)
    for _ in range(rounds):
        edges = array("f", (0. if v < .42 else 1. if v > .58 else (v - .42) / .16 for v in big))
        small = scaled(edges, size, im.size, Image.BOX)
        more = scaled(array("f", (a - b for a, b in zip(want, small))), im.size, size, Image.BICUBIC)
        big = array("f", (a + .8 * b for a, b in zip(big, more)))
    return size, big


def outline(im, zoom):
    """The line where the picture crosses one half (marching squares), as closed curves with the mark on the same side: holes turn the other
    way, so they stay empty."""
    (w, h), px = sharpen(im, zoom)
    mid = .5
    step = {}                                                # from an edge of the grid to the next; an edge is (x, y, vertical)
    for y in range(h - 1):
        row, below = px[y * w:(y + 1) * w], px[(y + 1) * w:(y + 2) * w]
        for x in range(w - 1):
            a, b, c, d = row[x] > mid, row[x + 1] > mid, below[x + 1] > mid, below[x] > mid
            if a == b == c == d:
                continue
            top, right, bottom, left = (x, y, 0), (x + 1, y, 1), (x, y + 1, 0), (x, y, 1)
            sides = ((a, b, top), (b, c, right), (c, d, bottom), (d, a, left))
            into = [e for p, q, e in sides if p and not q]          # going around the square, the mark ends here...
            out = [e for p, q, e in sides if not p and q]           # ...and starts again here
            if len(into) == 2 and top in out:                       # two corners across: kept apart
                out.reverse()
            for p, q in zip(into, out):
                step[p] = q

    def point(e):
        x, y, vertical = e
        p = px[y * w + x]
        q = px[(y + 1) * w + x] if vertical else px[y * w + x + 1]
        t = (mid - p) / (q - p)
        return (x + .5, y + .5 + t) if vertical else (x + .5 + t, y + .5)
    curves = []
    while step:
        first = e = next(iter(step))
        line = []
        while e in step:
            line.append(point(e))
            e = step.pop(e)
        if e == first and len(line) > 8:
            curves.append([(x / zoom - 2, y / zoom - 2) for x, y in line])
    return curves


def simpler(line, error):
    """Douglas-Peucker, without recursion: leaves out the points nearer than `error` to the line without them."""
    far = max(range(len(line)), key=lambda i: (line[i][0] - line[0][0]) ** 2 + (line[i][1] - line[0][1]) ** 2)
    line = line + line[:1]
    keep, todo = {0, far}, [(0, far), (far, len(line) - 1)]
    while todo:
        i, j = todo.pop()
        (ax, ay), (bx, by) = line[i], line[j]
        dx, dy = bx - ax, by - ay
        length = (dx * dx + dy * dy) ** .5 or 1
        worst, at = error, None
        for k in range(i + 1, j):
            d = abs((line[k][0] - ax) * dy - (line[k][1] - ay) * dx) / length
            if d > worst:
                worst, at = d, k
        if at:
            keep.add(at)
            todo += [(i, at), (at, j)]
    return [line[i] for i in sorted(keep)]


def mark(im, zoom):
    im = ink(im)
    k = 100 / (im.height - 4)                                # every mark 100 high
    lines = [simpler(c, .04 / k * 1.2) for c in outline(im, zoom)]
    if not lines:
        raise ValueError("no outline")
    path = "".join("M" + "L".join(f"{x * k:.1f} {y * k:.1f}" for x, y in c) + "Z" for c in lines)
    return [round((im.width - 4) * k, 1), 100, path]


def main():
    if len(sys.argv) != 4:
        raise SystemExit(__doc__)
    boot, images, out = sys.argv[1:]
    with open(boot, "rb") as f:
        rows = bands(grey(f.read(W * H * 2), W, H))
    marks = {}
    for name, find, zoom in (("pioneer", lambda: rows[0], 2), ("rekordbox", lambda: rows[1], 4), ("serato", lambda: picture(images, SERATO), 8)):
        try:
            marks[name] = mark(find(), zoom)
        except (OSError, ValueError, IndexError, struct.error) as e:
            print(f"{name}: not found in the firmware ({e}), its name will be written", flush=True)
    with open(out + ".new", "w") as f:
        f.write("// made by engine/logos.py from this computer's copy of the firmware: trademarks of their owners, not to be published\n"
                "window.LOGOS = " + json.dumps(marks) + ";\n")
    os.replace(out + ".new", out)
    print("brands traced from the firmware: " + (", ".join(marks) or "none"))


if __name__ == "__main__":
    main()
