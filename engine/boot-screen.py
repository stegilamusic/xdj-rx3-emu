#!/usr/bin/env python3
"""boot-screen.py - prende dal firmware la schermata di accensione della console, cosi' com'e'.

Sulla console vera la schermata "PIONEER DJ / rekordbox" con la barra non e' del player: sta nel kernel (uImage).
  - l'immagine e' il logo di avvio di Linux (logo_pdj_clut224, 1280x800): il kernel la disegna appena parte;
  - la barra la disegna sopra /usr/bin/progressbar, un programma del disco di avvio (initramfs) dentro il kernel: /init lo
    lancia con la durata in millesimi di secondo ("progressbar 10000 &"; 23000 solo alla prima accensione in assoluto).
Qui si tirano fuori immagine, programma e durata; il bridge (rx3_web.py) fa girare il programma originale. Non si ridisegna
niente. Sono file di Pioneer DJ: restano nel chroot, mai nel repository.

Uso: scripts/boot-screen.py <uImage> <cartella di uscita>
  scrive logo.565 (lo schermo a 16 bit come lo lascia il kernel), progressbar e boot.json {"msec": 10000}
"""
import json, os, re, struct, sys, zlib

W, H = 1280, 800


def kernel(path):
    """Il kernel decompresso: dentro uImage c'e' un avviatore, poi il kernel in gzip."""
    data = open(path, "rb").read()
    for m in re.finditer(rb"\x1f\x8b\x08", data):
        try:
            out = zlib.decompressobj(31).decompress(data[m.start():])
        except zlib.error:
            continue
        if len(out) > 1 << 20:
            return out
    raise SystemExit("kernel non trovato in " + path)


def logo(k):
    """struct linux_logo { int type; unsigned width, height, clutsize; const u8 *clut, *data }: i puntatori sono indirizzi
    del kernel, che comincia a 0x8000 dalla sua base (2 GB o 3 GB). I numeri di colore partono da 32 (fbmem.c)."""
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
    raise SystemExit("logo di avvio non trovato nel kernel")


def ramdisk_file(k, name):
    """Un file del disco di avvio: archivio cpio "newc", intestazione di 110 cifre, nome, dati allineati a 4."""
    for m in re.finditer(re.escape(name.encode() + b"\0"), k):
        o = m.start() - 110
        if o < 0 or k[o:o + 6] != b"070701":
            continue
        try:
            f = [int(k[o + 6 + 8 * i:o + 14 + 8 * i], 16) for i in range(13)]
        except ValueError:
            continue
        # l'inizio dell'archivio e' allineato a 4 nel kernel, quindi l'allineamento conta da li'
        data = o + ((110 + f[11] + 3) & ~3)
        if f[11] == len(name) + 1 and f[0] and data + f[6] <= len(k):
            return k[data:data + f[6]]
    raise SystemExit(name + " non trovato nel disco di avvio")


def main():
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    k, out = kernel(sys.argv[1]), sys.argv[2]
    screen, prog, init = logo(k), ramdisk_file(k, "usr/bin/progressbar"), ramdisk_file(k, "init")
    if prog[:4] != b"\x7fELF":
        raise SystemExit("progressbar non e' un programma")
    times = [int(v) for v in re.findall(rb"^\s*progressbar (\d+) &", init, re.M)]
    if not times:
        raise SystemExit("durata della barra non trovata in /init")
    os.makedirs(out, exist_ok=True)
    for name, data, mode in (("logo.565", screen, 0o644), ("progressbar", prog, 0o755),
                             ("boot.json", json.dumps({"msec": min(times)}).encode(), 0o644)):
        p = os.path.join(out, name)
        with open(p + ".new", "wb") as f:
            f.write(data)
        os.chmod(p + ".new", mode)
        os.replace(p + ".new", p)
    print(f"schermata di avvio presa dal kernel: logo {W}x{H}, progressbar {len(prog)} byte, {min(times) / 1000:g} secondi")


if __name__ == "__main__":
    main()
