#!/usr/bin/env python3
"""provision.py - from the firmware update file the user supplies to a console that can be switched on.

  provision.py <XDJRX3.UPD or its .zip> <key file> [--data /data] [--lib /opt/rx3/lib]
  provision.py --refresh [--data /data] [--lib /opt/rx3/lib]      what may change with a new version of the emulator

Nothing of the firmware is shipped with this project, nor is the key. The update is read here, on the user's computer, and what
comes out stays in the data folder:

  console/        the console's own root file system, with stand-ins for the devices a PC does not have
  console.json    version and SHA-256 of what was installed
  uImage          the console's kernel: only its boot picture and progress bar are used (boot-screen.py)

The update (XDJRX3.UPD) is an ISO 9660 image, encrypted with AES-256-CBC in sectors of 512 bytes, each on its own (IV = number of
the sector), followed by 16 bytes: model and version, CRC32. Inside: rootfs.cramfs, pdj.tar.gz (the player), gui.tar.gz, uImage.
"""
import argparse, hashlib, io, json, os, shutil, stat, struct, subprocess, sys, tarfile, zipfile, zlib

HERE = os.path.dirname(os.path.abspath(__file__))
SECTOR, TRAILER, PAGE = 512, 16, 4096
PLAYERS = {"3f0a1a9c4d107fcb856eb59bd77b39139b239b111f431d40d11b5c7e66dffddb": "1.20"}      # SHA-256 of `rbp`


class SetupError(Exception):
    """`code` is what the setup page translates; the text is for the log."""
    def __init__(self, code, text=""):
        super().__init__(text or code)
        self.code = code


# ---------------------------------------------------------------- the update file
def read_update(path):
    """The bytes of XDJRX3.UPD, taken out of the .zip if needed."""
    if not zipfile.is_zipfile(path):
        with open(path, "rb") as f:
            return f.read()
    with zipfile.ZipFile(path) as z:
        name = next((n for n in z.namelist() if n.upper().endswith("XDJRX3.UPD")), None)
        if not name:
            raise SetupError("not-rx3", "no XDJRX3.UPD in the archive")
        return z.read(name)


def check_update(upd):
    """Model and version, from the 16 bytes at the end."""
    if len(upd) < 1 << 20 or len(upd) % SECTOR != TRAILER or not upd[-TRAILER:].startswith(b"XDJ-RX3"):
        raise SetupError("not-rx3", "not an XDJ-RX3 update")
    if struct.unpack("<I", upd[-4:])[0] != zlib.crc32(memoryview(upd)[:-TRAILER]):
        raise SetupError("damaged", "wrong CRC32")
    return upd[-TRAILER:-4].rstrip(b"\0").decode("ascii", "replace")[len("XDJ-RX3"):].strip()


def read_key(data):
    """The console uses the first 31 characters of the first line, and a zero."""
    line = data.split(b"\n", 1)[0].rstrip(b"\r")
    if len(line) < 31 or len(data) > 4096:
        raise SetupError("bad-key", "not a key file")
    return line[:31] + b"\0"


def unlock(data, key, start, stop):
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    aes = algorithms.AES(key)
    return b"".join(Cipher(aes, modes.CBC(struct.pack("<I12x", at // SECTOR))).decryptor().update(data[at:at + SECTOR])
                    for at in range(start, stop, SECTOR))


def decrypt(upd, key, progress=lambda part: None):
    end = len(upd) - TRAILER
    if unlock(upd, key, 64 * SECTOR, 65 * SECTOR)[1:6] != b"CD001":         # the volume descriptor: no need to decrypt it all to know
        raise SetupError("wrong-key", "the key does not open this update")
    out = bytearray()
    for at in range(0, end, 1 << 20):
        out += unlock(upd, key, at, min(at + (1 << 20), end))
        progress(at / end)
    return bytes(out)


# ---------------------------------------------------------------- the image inside
def iso_tree(iso):
    """(path, permissions or 0, contents or None for a folder) of everything in an ISO 9660 image, folders first."""
    def folder(lba, size, inside="", depth=0):
        at, end = lba * 2048, lba * 2048 + size
        while at < end:
            n = iso[at]
            if not n:                                       # records do not cross sectors
                at = (at // 2048 + 1) * 2048
                continue
            r = iso[at:at + n]
            at += n
            where, length, name = struct.unpack_from("<I", r, 2)[0], struct.unpack_from("<I", r, 10)[0], r[33:33 + r[32]]
            if name in (b"\0", b"\1"):
                continue
            mode = 0
            rest = r[33 + r[32] + (r[32] + 1) % 2:]         # Rock Ridge: the true name
            while len(rest) > 4 and rest[2] > 4:
                if rest[:2] == b"NM":
                    name = rest[5:rest[2]]
                elif rest[:2] == b"PX":
                    mode = struct.unpack_from("<I", rest, 4)[0] & 0o777
                rest = rest[rest[2]:]
            name = name.decode("latin-1").split(";")[0]
            if not name or "/" in name or name in (".", ".."):
                raise SetupError("damaged", "a bad name in the image")
            if not r[25] & 2:
                yield inside + name, mode, iso[where * 2048:where * 2048 + length]
            elif depth < 8:
                yield inside + name, mode, None
                yield from folder(where, length, inside + name + "/", depth + 1)
    yield from folder(struct.unpack_from("<I", iso, 0x8000 + 158)[0], struct.unpack_from("<I", iso, 0x8000 + 166)[0])


def iso_files(iso):
    """{lower-case name: contents}. Folders are not told apart: in the update the names are all different."""
    return {path.rsplit("/", 1)[-1].lower(): data for path, _, data in iso_tree(iso) if data is not None}


def uncramfs(img, dest, progress=lambda part: None):
    """The console's root file system. No mount and no external tool: this also runs without privileges."""
    if struct.unpack_from("<I", img)[0] != 0x28CD3D45:
        raise SetupError("damaged", "rootfs.cramfs: wrong magic")

    def inode(at):
        a, b, c = struct.unpack_from("<3I", img, at)
        return a & 0xFFFF, b & 0xFFFFFF, c & 0x3F, (c >> 6) * 4       # mode, size, length of the name / 4, offset

    def contents(size, at):
        n, out = (size + PAGE - 1) // PAGE, []
        ends = struct.unpack_from(f"<{n}I", img, at)
        start = at + 4 * n
        for i, end in enumerate(ends):
            page = zlib.decompress(img[start:end]) if end > start else bytes(min(PAGE, size - i * PAGE))
            out.append(page)
            start = end
        data = b"".join(out)
        if len(data) != size:
            raise SetupError("damaged", "rootfs.cramfs: a file is incomplete")
        return data

    def folder(at, size, path):
        os.makedirs(path, exist_ok=True)
        end = at + size
        while at < end:
            mode, length, words, data = inode(at)
            name = img[at + 12:at + 12 + words * 4].rstrip(b"\0").decode("utf-8", "surrogateescape")
            at += 12 + words * 4
            if not name or "/" in name or name in (".", ".."):
                raise SetupError("damaged", "rootfs.cramfs: bad name")
            p = os.path.join(path, name)
            if stat.S_ISDIR(mode):
                folder(data, length, p)
                os.chmod(p, stat.S_IMODE(mode) | 0o700)
            elif stat.S_ISLNK(mode):
                os.symlink(contents(length, data).decode("utf-8", "surrogateescape"), p)
            elif stat.S_ISREG(mode):
                with open(p, "wb") as f:
                    f.write(contents(length, data) if length else b"")
                os.chmod(p, stat.S_IMODE(mode))
            progress(at / len(img))                          # device nodes and the like are made anew in stand_ins()
    mode, size, _, at = inode(64)
    folder(at, size, dest)


def untar(data, dest):
    os.makedirs(dest, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:*") as t:
        for m in t.getmembers():                             # whoever runs this owns the files
            m.uid = m.gid = 0
            m.uname = m.gname = ""
        t.extractall(dest, filter="tar")


# ---------------------------------------------------------------- the devices a PC does not have
CPUINFO = "".join(f"processor\t: {n}\nBogoMIPS\t: 1581.05\n\n" for n in (0, 1)) + """Features\t: swp half thumb fastmult vfp edsp neon vfpv3
CPU implementer\t: 0x41
CPU architecture: 7
CPU part\t: 0xc09

Hardware\t: Freescale i.MX 6Quad/DualLite (Device Tree)
Revision\t: 63012
"""
MOUNTS = """rootfs / rootfs rw 0 0
proc /proc proc rw,relatime 0 0
sysfs /sys sysfs rw,relatime 0 0
tmpfs /tmp tmpfs rw,relatime 0 0
ubi6:settings /root/settings ubifs rw,relatime 0 0
ubi10:gui /root/gui ubifs ro,relatime 0 0
"""
DIRECTFB = "".join(line + "\n" for line in ("system=fbdev", "fbdev=/dev/fb0", "no-vt", "no-vt-switch", "no-cursor", "no-sighandler",
                                             "no-deinit-check", "mode=1280x800", "depth=16", "pixelformat=RGB16"))
# rx3-pcm.c opens these two in place of the mixer's sound card
ASOUND = "".join("pcm.%s {\n type plug\n slave { pcm { type null } format S16_LE rate 44100 channels 2 }\n}\n" % n for n in ("rx3out", "rx3cue"))


def stand_ins(root, version):
    """Method of nanocodium/xdj-rx3-emu (MIT): DirectFB in software, and plain files and pipes where the drivers would be."""
    def put(path, data=b""):
        p = os.path.join(root, path)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f:
            f.write(data.encode() if isinstance(data, str) else data)

    def pipe(path):
        p = os.path.join(root, path)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        os.mkfifo(p)
        os.chmod(p, 0o666)
    for d in ("dev", "proc", "sys"):
        shutil.rmtree(os.path.join(root, d), ignore_errors=True)
    for d in ("dev/snd", "dev/shm", "dev/pts", "proc/self", "root/settings", "root/rbp", "root/gui", "tmp", "var/tmp", "mnt", "run",
              "media/usb1", "media/usb2", "media/usb3", "media/usb4", "usr/lib/disabled"):
        os.makedirs(os.path.join(root, d), exist_ok=True)
    os.chmod(os.path.join(root, "tmp"), 0o1777)
    gpu = os.path.join(root, "usr/lib/directfb-1.4-0/gfxdrivers/libdirectfb_gal.so")          # the driver of the i.MX6 graphics chip
    if os.path.exists(gpu):
        os.replace(gpu, os.path.join(root, "usr/lib/disabled/libdirectfb_gal.so"))
    put("dev/gpiodrv", bytes([1]) * 4096)                    # every contact of the board at rest
    put("dev/printkdrv0")
    for name in ("tsc2007_2-0048", "rx3-control", "subucom_spi1.0", "subucom_spi2.0", "subucom_spi_rdy3.0", "subucom_spi_rdy4.0"):
        pipe("dev/" + name)
    for name in ("udev_usb1", "udev_usb2", "udev_usbctn1", "udev_usbctn2"):
        pipe("proc/" + name)
    for name in ("pulse.0", "pulse.1", "result.0", "result.1", "slow.0", "slow.1", "start"):
        put("proc/jog/" + name, "0\n")
    put("proc/cpuinfo", CPUINFO)
    put("proc/mounts", MOUNTS)
    mtab = os.path.join(root, "etc/mtab")
    if os.path.lexists(mtab):
        os.unlink(mtab)
    os.symlink("/proc/mounts", mtab)
    light = "sys/devices/platform/pwm-backlight.1/backlight/pwm-backlight.1/"
    put("sys/class/paudiog/paudiog0/connect", "0\n")
    put(light + "brightness", "255\n")
    put(light + "max_brightness", "255\n")
    put("tmp/smdj.rev", version + "\n")
    put("tmp/smdj2.rev", f"{version} [{version}:{version}]\n")
    put("etc/asound.conf", ASOUND)


def screen(root):
    """The screen has 16 bits for each pixel, as the firmware wants. Up to version 1.0.3 it had 32: a console made then is changed here."""
    with open(os.path.join(root, "etc/directfbrc"), "w") as f:
        f.write(DIRECTFB)
    with open(os.path.join(root, "dev/fb0"), "wb") as f:
        f.write(bytes(1280 * 800 * 2))


# ---------------------------------------------------------------- the two jobs
def sha256(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def provision(update, key, data, lib, progress=lambda step, part: None):
    """`progress(step, part)`: read, open, unpack, prepare; part 0..1. The console in use is replaced only when the new one is complete."""
    progress("read", 0)
    upd = read_update(update)
    version = check_update(upd)
    key = read_key(key)
    iso = decrypt(upd, key, lambda part: progress("open", part))
    del upd
    files = iso_files(iso)
    del iso
    for name in ("rootfs.cramfs", "pdj.tar.gz", "gui.tar.gz", "uimage"):
        if name not in files:
            raise SetupError("damaged", name + " is missing")
    new = os.path.join(data, "console.new")
    shutil.rmtree(new, ignore_errors=True)
    uncramfs(files["rootfs.cramfs"], new, lambda part: progress("unpack", part * .7))
    untar(files["pdj.tar.gz"], os.path.join(new, "root"))
    progress("unpack", .8)
    untar(files["gui.tar.gz"], os.path.join(new, "root/gui"))
    progress("prepare", 0)
    player = os.path.join(new, "root/pdj/rbp")
    digest = sha256(player) if os.path.exists(player) else ""
    if digest not in PLAYERS:
        shutil.rmtree(new, ignore_errors=True)
        raise SetupError("version", f"firmware {version or '?'}: this emulator knows {', '.join(PLAYERS.values())}")
    stand_ins(new, PLAYERS[digest])
    with open(os.path.join(data, "uImage"), "wb") as f:
        f.write(files["uimage"])
    dress(new, data, lib)
    old, here = os.path.join(data, "console.old"), os.path.join(data, "console")
    shutil.rmtree(old, ignore_errors=True)
    if os.path.exists(here):
        os.rename(here, old)
    os.rename(new, here)
    with open(os.path.join(data, "console.json"), "w") as f:
        json.dump({"version": PLAYERS[digest], "rbp_sha256": digest}, f)
    shutil.rmtree(old, ignore_errors=True)
    progress("prepare", 1)


def dress(root, data, lib):
    """What the emulator adds to the console: its libraries, the player adapted to them, the boot picture."""
    def run(script, *args):
        r = subprocess.run([sys.executable, "-I", os.path.join(HERE, script), *args], capture_output=True, text=True)
        print((r.stdout + r.stderr).strip(), flush=True)
        return r.returncode == 0
    screen(root)
    for name in ("rx3shim.so", "rx3-boot.so"):               # a new file and a rename: qemu may still be reading the old one
        shutil.copyfile(os.path.join(lib, name), os.path.join(root, "lib", name + ".new"))
        os.replace(os.path.join(root, "lib", name + ".new"), os.path.join(root, "lib", name))
    if not run("patch-player.py", os.path.join(root, "root/pdj/rbp"), os.path.join(lib, "rx3-clock.bin"), os.path.join(root, "root/pdj/rbp-pi.new"),
               os.path.join(root, "root/pdj/rbp-pi.words")):
        raise SetupError("version", "the player is not the one expected")
    os.replace(os.path.join(root, "root/pdj/rbp-pi.new"), os.path.join(root, "root/pdj/rbp-pi"))
    if not os.path.exists(os.path.join(root, "opt/rx3-boot/boot.json")):
        run("boot-screen.py", os.path.join(data, "uImage"), os.path.join(root, "opt/rx3-boot"))      # without it the console starts all the same
    if not os.path.exists(os.path.join(root, "opt/rx3-boot/logos.js")):                              # and without these the names are written
        run("logos.py", *(os.path.join(root, p) for p in ("opt/rx3-boot/logo.565", "root/gui/pset/imagedata/imagedata.dat", "opt/rx3-boot/logos.js")))


def installed(data):
    return all(os.path.exists(os.path.join(data, p)) for p in ("console.json", "console/root/pdj/rbp"))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("update", nargs="?")
    ap.add_argument("key", nargs="?")
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--data", default="/data")
    ap.add_argument("--lib", default="/opt/rx3/lib")
    a = ap.parse_args()
    try:
        if a.refresh:
            dress(os.path.join(a.data, "console"), a.data, a.lib)
        elif a.update and a.key:
            with open(a.key, "rb") as f:
                key = f.read(8192)
            provision(a.update, key, a.data, a.lib, lambda step, part: print(f"{step} {part:.0%}", end="\r", file=sys.stderr))
        else:
            ap.error("the update file and the key file are needed")
    except SetupError as e:
        sys.exit(f"{e.code}: {e}")


if __name__ == "__main__":
    main()
