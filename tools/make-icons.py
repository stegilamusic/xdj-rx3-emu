#!/usr/bin/env python3
"""make-icons.py - bridge/icon.svg as the formats the systems want. Needs Pillow.
  make-icons.py <output folder>      app.ico (Windows), app.icns (macOS), app.png (Linux, 512 px)"""
import os, sys
from PIL import Image, ImageDraw

S = 8                       # drawn this many times larger, then reduced


def icon(size):
    k = size * S / 64
    im = Image.new("RGBA", (size * S, size * S))
    d = ImageDraw.Draw(im)
    def ring(r, width, color, start=0, end=360):
        d.arc([(32 - r - width / 2) * k, (32 - r - width / 2) * k, (32 + r + width / 2) * k, (32 + r + width / 2) * k], start, end, fill=color, width=max(1, round(width * k)))
    def disc(r, color):
        d.ellipse([(32 - r) * k, (32 - r) * k, (32 + r) * k, (32 + r) * k], fill=color)
    d.rounded_rectangle([0, 0, 64 * k - 1, 64 * k - 1], 14 * k, fill="#101114")
    disc(21, "#1b1d22")
    ring(21, 1.6, "#4a4e58")
    ring(13.5, 3.4, "#2f7dff", -70, -70 + 74 / 85 * 360)      # the dash of the SVG: 74 on, 11 off
    disc(5, "#eef0f4")
    return im.resize((size, size), Image.LANCZOS)


out = sys.argv[1]
os.makedirs(out, exist_ok=True)
sizes = (16, 20, 24, 32, 40, 48, 64, 128, 256)
icon(256).save(os.path.join(out, "app.ico"), sizes=[(s, s) for s in sizes], append_images=[icon(s) for s in sizes[:-1]])
icon(1024).save(os.path.join(out, "app.icns"))
icon(512).save(os.path.join(out, "app.png"))
