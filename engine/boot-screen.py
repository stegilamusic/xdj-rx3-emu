#!/usr/bin/env python3
"""boot-screen.py - takes the console's start-up screen from the firmware, as it is.

On the real console the start-up screen with the bar does not come from the player: it is in the kernel (uImage).
  - the picture is Linux's boot logo (logo_pdj_clut224, 1280x800): the kernel draws it as soon as it starts;
  - the bar is drawn over it by /usr/bin/progressbar, a program of the start-up disk (initramfs) inside the kernel: /init runs it with the
    duration in milliseconds ("progressbar 10000 &"; 23000 only the very first time the console is switched on).
Picture, program and duration are taken out here; the bridge (rx3_web.py) runs the original program. They are the manufacturer's files: they
stay in the console's folder on this computer.

Usage: boot-screen.py <uImage> <output folder>
  writes logo.565 (the 16-bit screen as the kernel leaves it), progressbar and boot.json {"msec": 10000}
"""
import json, os, re, struct, sys, zlib

W, H = 1280, 800


def kernel(path):
    """The decompressed kernel: uImage holds a loader, then the kernel in gzip."""
    data = open(path, "rb").read()
    for m in re.finditer(rb"\x1f\x8b\x08", data):
        try:
            out = zlib.decompressobj(31).decompress(data[m.start():])
        except zlib.error:
            continue
        if len(out) > 1 << 20:
            return out
    raise SystemExit("no kernel found in " + path)


def logo(k):
    """struct linux_logo { int type; unsigned width, height, clutsize; const u8 *clut, *data }: the pointers are
    addresses of the kernel, which starts 0x8000 after its base (2 GB or 3 GB). The colour numbers start from 32 (fbmem.c)."""
    for base in (0x80008000, 0xC0008000):
        for m in re.finditer(re.escape(struct.pack("<II", W, H)), k):
            o = m.start() - 4
            if o < 0 or o % 4 or o + 24 > len(k):
                continue
            _, w, h, n, clut, px = struct.unpack_from("<6I", k, o)
            clut, px = clut - base, px - base
            if not 0 < n <= 224 or not 0 <= clut <= len(k) - 3 * n or not 0 <= px <= len(k) - w * h:
                continue
            pix = k[px:px + w * h]
            if min(pix) < 32 or max(pix) >= 32 + n:
                continue
            pal = [bytes(2)] * 256
            for i in range(n):
                r, g, b = k[clut + 3 * i:clut + 3 * i + 3]
                pal[32 + i] = struct.pack("<H", (r >> 3) << 11 | (g >> 2) << 5 | b >> 3)
            return b"".join(pal[v] for v in pix)
    raise SystemExit("no boot logo found in the kernel")


def ramdisk_file(k, name):
    """A file of the start-up disk: cpio archive "newc", a header of 110 digits, the name, the data aligned to 4."""
    for m in re.finditer(re.escape(name.encode() + b"\0"), k):
        o = m.start() - 110
        if o < 0 or k[o:o + 6] != b"070701":
            continue
        try:
            f = [int(k[o + 6 + 8 * i:o + 14 + 8 * i], 16) for i in range(13)]
        except ValueError:
            continue
        # the archive starts at a multiple of 4 in the kernel, so the alignment counts from there
        data = o + ((110 + f[11] + 3) & ~3)
        if f[11] == len(name) + 1 and f[0] and data + f[6] <= len(k):
            return k[data:data + f[6]]
    raise SystemExit(name + " not found in the start-up disk")


def main():
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    k, out = kernel(sys.argv[1]), sys.argv[2]
    screen, prog, init = logo(k), ramdisk_file(k, "usr/bin/progressbar"), ramdisk_file(k, "init")
    if prog[:4] != b"\x7fELF":
        raise SystemExit("progressbar is not a program")
    times = [int(v) for v in re.findall(rb"^\s*progressbar (\d+) &", init, re.M)]
    if not times:
        raise SystemExit("the bar's duration was not found in /init")
    os.makedirs(out, exist_ok=True)
    for name, data, mode in (("logo.565", screen, 0o644), ("progressbar", prog, 0o755),
                             ("boot.json", json.dumps({"msec": min(times)}).encode(), 0o644)):
        p = os.path.join(out, name)
        with open(p + ".new", "wb") as f:
            f.write(data)
        os.chmod(p + ".new", mode)
        os.replace(p + ".new", p)
    print(f"start-up screen taken from the kernel: logo {W}x{H}, progressbar {len(prog)} bytes, {min(times) / 1000:g} seconds")


if __name__ == "__main__":
    main()
