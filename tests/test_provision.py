"""The preparation of the console, with an update made up on the spot: same container, same encryption, none of the firmware."""
import io, json, os, shutil, struct, subprocess, sys, tarfile, tempfile, threading, unittest, urllib.error, urllib.request, zipfile, zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(ROOT, "engine"), os.path.join(ROOT, "bridge")]
import logos                                                        # noqa: E402
import provision                                                    # noqa: E402
import setup_server                                                 # noqa: E402
from server import make_server                                      # noqa: E402
from PIL import Image, ImageDraw                                    # noqa: E402

KEY = b"0123456789abcdefghijklmnopqrstuvwxyz\n"
TOOLS = [shutil.which(t) or shutil.which(t, path="/usr/sbin:/sbin") for t in ("genisoimage", "mkfs.cramfs")]


def encrypt(plain, key):
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    out = b""
    for at in range(0, len(plain), 512):
        e = Cipher(algorithms.AES(key), modes.CBC(struct.pack("<I12x", at // 512))).encryptor()
        out += e.update(plain[at:at + 512])
    return out


def tar(files):
    b = io.BytesIO()
    with tarfile.open(fileobj=b, mode="w:gz") as t:
        for name, data in files.items():
            i = tarfile.TarInfo(name)
            i.size, i.mode = len(data), 0o755
            t.addfile(i, io.BytesIO(data))
    return b.getvalue()


@unittest.skipUnless(all(TOOLS) or os.environ.get("CI"), "needs genisoimage and mkfs.cramfs")
class Update(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp()
        fs = os.path.join(cls.dir, "fs")
        for d in ("etc", "usr/lib/directfb-1.4-0/gfxdrivers", "root", "empty", "dev", "lib"):
            os.makedirs(os.path.join(fs, d))
        cls.big = os.urandom(5000) + bytes(9000) + b"end" * 1500       # more than a page, with a hole
        for name, data in (("etc/big", cls.big), ("etc/none", b""), ("usr/lib/directfb-1.4-0/gfxdrivers/libdirectfb_gal.so", b"x")):
            with open(os.path.join(fs, name), "wb") as f:
                f.write(data)
        os.symlink("/proc/mounts", os.path.join(fs, "etc/mtab"))
        os.symlink("big", os.path.join(fs, "etc/link"))
        images = os.path.join(cls.dir, "iso", "images")
        os.makedirs(images)
        subprocess.run([TOOLS[1], fs, os.path.join(images, "rootfs.cramfs")], check=True, capture_output=True)
        for name, data in (("pdj.tar.gz", tar({"pdj/rbp": b"player"})), ("gui.tar.gz", tar({"gui.xml": b"<gui/>"})), ("uImage", b"kernel" * 400000)):
            with open(os.path.join(images, name), "wb") as f:
                f.write(data)
        iso = os.path.join(cls.dir, "u.iso")
        subprocess.run([TOOLS[0], "-quiet", "-R", "-o", iso, os.path.join(cls.dir, "iso")], check=True, capture_output=True)
        with open(iso, "rb") as f:
            cls.iso = f.read()
        body = encrypt(cls.iso, provision.read_key(KEY))
        cls.upd = body + b"XDJ-RX31.20\0" + struct.pack("<I", zlib.crc32(body))
        cls.file = os.path.join(cls.dir, "u.zip")
        with zipfile.ZipFile(cls.file, "w") as z:
            z.writestr("XDJ-RX3v120/XDJRX3.UPD", cls.upd)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir)

    def refused(self, code, call, *args):
        with self.assertRaises(provision.SetupError) as e:
            call(*args)
        self.assertEqual(e.exception.code, code)

    def test_reads_what_it_should(self):
        upd = provision.read_update(self.file)
        self.assertEqual(provision.check_update(upd), "1.20")
        iso = provision.decrypt(upd, provision.read_key(KEY))
        self.assertEqual(iso, self.iso)
        files = provision.iso_files(iso)
        self.assertEqual(sorted(files), ["gui.tar.gz", "pdj.tar.gz", "rootfs.cramfs", "uimage"])
        out = os.path.join(self.dir, "out")
        provision.uncramfs(files["rootfs.cramfs"], out)
        with open(os.path.join(out, "etc/big"), "rb") as f:
            self.assertEqual(f.read(), self.big)
        self.assertEqual(os.path.getsize(os.path.join(out, "etc/none")), 0)
        self.assertEqual(os.readlink(os.path.join(out, "etc/link")), "big")
        self.assertTrue(os.path.isdir(os.path.join(out, "empty")))

    def test_refuses_the_rest(self):
        self.refused("wrong-key", provision.decrypt, self.upd, provision.read_key(KEY[::-1].strip() + b"\n"))
        self.refused("bad-key", provision.read_key, b"short\n")
        self.refused("damaged", provision.check_update, self.upd[:-600] + self.upd[-600:-300] + b"?" + self.upd[-299:])
        self.refused("not-rx3", provision.check_update, self.upd[:-16] + b"XDJ-XZ".ljust(16))
        with zipfile.ZipFile(os.path.join(self.dir, "other.zip"), "w") as z:
            z.writestr("photo.jpg", b"")
        self.refused("not-rx3", provision.read_update, os.path.join(self.dir, "other.zip"))

    def test_another_player_leaves_everything_as_it_was(self):
        data = os.path.join(self.dir, "data")
        os.makedirs(os.path.join(data, "console"))
        self.refused("version", provision.provision, self.file, KEY, data, "/nowhere")
        self.assertEqual(os.listdir(data), ["console"])

    def test_stand_ins(self):
        root = os.path.join(self.dir, "stand")
        os.makedirs(os.path.join(root, "etc"))
        provision.stand_ins(root, "1.20")
        self.assertEqual(os.readlink(os.path.join(root, "etc/mtab")), "/proc/mounts")
        with open(os.path.join(root, "dev/fb0"), "wb") as f:                     # a console made by version 1.0.3
            f.write(bytes(1280 * 800 * 4))
        provision.screen(root)
        self.assertEqual(os.path.getsize(os.path.join(root, "dev/fb0")), 1280 * 800 * 2)
        with open(os.path.join(root, "etc/directfbrc")) as f:
            self.assertIn("pixelformat=RGB16\n", f.read())

    def test_first_start_page(self):
        data = os.path.join(self.dir, "page")
        os.makedirs(data)
        setup = setup_server.Setup(data, "/nowhere")
        srv = make_server("127.0.0.1", 0, setup_server.make_handler(setup, os.path.join(ROOT, "bridge")))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{srv.server_port}"

        def call(path, body=None, **headers):
            try:
                with urllib.request.urlopen(urllib.request.Request(base + path, data=body, headers=headers), timeout=10) as r:
                    return r.status, r.read()
            except urllib.error.HTTPError as e:
                return e.code, e.read()
        self.assertIn(b"Set up the console", call("/")[1])
        self.assertEqual(call("/../provision.py")[0], 404)
        self.assertEqual(call("/api/status", Host="evil.example")[0], 403)
        self.assertEqual(call("/api/setup/key", KEY, Origin="http://evil.example")[0], 403)
        self.assertEqual(json.loads(call("/api/setup/key", b"no")[1])["error"]["code"], "bad-key")
        self.assertEqual(json.loads(call("/api/setup/start", b"")[1]), {"ok": False})
        with open(self.file, "rb") as f:
            self.assertEqual(json.loads(call("/api/setup/update", f.read(), **{"X-Name": "u.zip"})[1])["status"]["update"], {"name": "u.zip", "version": "1.20"})
        self.assertEqual(call("/api/setup/key", KEY)[0], 200)
        self.assertEqual(json.loads(call("/api/setup/start", b"")[1]), {"ok": True})
        for _ in range(100):
            status = json.loads(call("/api/status")[1])
            if status["error"]:
                break
            threading.Event().wait(.1)
        self.assertEqual(status["error"]["code"], "version")          # it got as far as looking at the player
        srv.shutdown()


class Brands(unittest.TestCase):
    def test_a_small_ring_is_traced_with_its_hole(self):
        """The marks of the console are traced from pictures: here one made up, with soft edges like those."""
        big = Image.new("L", (640, 320))
        d = ImageDraw.Draw(big)
        d.ellipse((40, 40, 279, 279), fill=255)
        d.ellipse((100, 100, 219, 219), fill=0)
        d.rectangle((360, 40, 599, 279), fill=255)
        width, height, path = logos.mark(big.resize((80, 40), Image.BOX), 6)
        self.assertEqual((round(width / height, 1), path.count("M")), (2.3, 3))

        def area(line):
            p = [tuple(map(float, q.split())) for q in line.strip("Z").split("L")]
            return sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(p, p[1:] + p[:1])) / 2
        areas = sorted((area(c) / (100 / 30) ** 2 for c in path.split("M")[1:]), key=abs)          # 30 pixels high, drawn 100
        for value, true in zip(areas, (177, 707, 900)):
            self.assertLess(abs(abs(value) - true) / true, .03)
        self.assertEqual([v > 0 for v in areas].count(areas[0] > 0), 1)                            # only the hole turns the other way

    def test_an_empty_picture_is_refused(self):
        self.assertRaises(ValueError, logos.mark, Image.new("L", (50, 20), 30), 4)


class Pages(unittest.TestCase):
    def test_no_trademarks_nor_personal_data(self):
        """What must never be published: logos, keys, firmware, anything about whoever works on it."""
        for base, dirs, files in os.walk(ROOT):
            dirs[:] = [d for d in dirs if d not in (".git", "build", "dist", "__pycache__")]
            for f in files:
                self.assertFalse(f.lower().endswith((".upd", ".key", ".cramfs")) or f in ("logos.js", "logo.svg", "uImage"), os.path.join(base, f))


if __name__ == "__main__":
    unittest.main()
