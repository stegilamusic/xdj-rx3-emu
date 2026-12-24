"""Saving to the USB drives (UsbStick, UsbSave, LocalDrives) without a firmware: the test writes what the firmware would write.
Needs root and overlayfs: sudo python3 -m unittest tests.test_usb. RX3_TEST_DIR: a folder on a disk that overlayfs accepts."""
import importlib.util, os, shutil, struct, subprocess, sys, tempfile, threading, time, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOT_CUES, DATABASE = "PIONEER/USBANLZ/P001/00000001/ANLZ0000.EXT", "PIONEER/rekordbox/export.pdb"
SETTINGS, RECORDING = "PIONEER/DEVSETTING.DAT", "PIONEER REC/REC001.WAV"


def load():
    os.environ.setdefault("RX3_RT", "")
    spec = importlib.util.spec_from_file_location("rx3_web", os.path.join(ROOT, "bridge", "rx3_web.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def cues(size, tag=b"A"):
    return b"PMAI" + struct.pack(">II", 28, size) + tag * (size - 12)


def database(pages, tag=b"P"):
    return struct.pack("<II", 0, 4096) + tag * (pages * 4096 - 8)


def wav(size, declared=None):
    return b"RIFF" + struct.pack("<I", size - 8 if declared is None else declared) + b"w" * (size - 8)


def put(root, rel, data, age=0):
    path = os.path.join(root, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)
    if age:
        os.utime(path, (time.time() - age,) * 2)


def get(root, rel):
    try:
        with open(os.path.join(root, rel), "rb") as f:
            return f.read()
    except OSError:
        return None


def export(root, tag=b"1", age=9000):
    """What rekordbox leaves on a drive, as far as saving is concerned."""
    put(root, HOT_CUES, cues(500, tag), age)
    put(root, DATABASE, database(3, tag), age)
    put(root, "Contents/x.mp3", b"m" * 5000, age)


class Computer:
    """A computer with one drive, X."""
    def __init__(self, root):
        self.root = root

    def list(self):
        return [{"key": "X", "letter": "X", "label": "TEST: 1", "serial": "S1"}]

    def online(self):
        return True

    def mount(self, key):
        return self.root, self.root

    def release(self, key):
        pass


class Silent:
    def write(self, data):
        pass

    def reset(self):
        pass


@unittest.skipUnless(hasattr(os, "geteuid") and os.geteuid() == 0, "needs root")
class Saving(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.web = load()

    def setUp(self):
        self.dir = tempfile.mkdtemp(dir=os.environ.get("RX3_TEST_DIR"))
        self.addCleanup(self.clean)

    def clean(self):
        with open("/proc/self/mounts") as f:
            for path in reversed([line.split()[1] for line in f if line.split()[1].startswith(self.dir)]):
                subprocess.run(["umount", "-l", path])
        shutil.rmtree(self.dir, ignore_errors=True)

    def stick(self, name, src, computer=None):
        d = os.path.join(self.dir, name)
        for sub in ("ch/proc", "ch/dev"):
            os.makedirs(os.path.join(d, sub), exist_ok=True)
        for fifo in ("udev_usb1", "udev_usbctn1"):
            if not os.path.exists(f"{d}/ch/proc/{fifo}"):
                os.mkfifo(f"{d}/ch/proc/{fifo}")
        s = self.web.UsbStick(d + "/ch", 1, src or "/nonexistent", d + "/tracks", computer or Computer(src), d + "/layers", d + "/copies")
        s.ctn = s.mnt = Silent()
        open(d + "/ch/dev/sda1", "wb").close()
        return s

    def drive(self, name="drive"):
        src = os.path.join(self.dir, name)
        os.makedirs(src)
        export(src)
        return src

    @staticmethod
    def rounds(s, n=3):
        for _ in range(n):
            s.keep()
            time.sleep(0.6)

    def _whole_story(self, source):
        src = self.drive()
        s = self.stick("story", src)
        s.insert(source)
        self.assertTrue(s.inserted)
        self.assertEqual(get(s.dst, HOT_CUES), cues(500, b"1"))
        copies = os.path.join(self.dir, "story/copies")
        self.rounds(s, 2)
        self.assertFalse(os.path.isdir(copies), "nothing written, nothing touched")

        put(s.dst, HOT_CUES, cues(620, b"2")); put(s.dst, DATABASE, database(3, b"2")); put(s.dst, SETTINGS, b"D" * 140)
        self.rounds(s, 4)
        self.assertEqual((get(src, HOT_CUES), get(src, DATABASE), get(src, SETTINGS)), (cues(620, b"2"), database(3, b"2"), b"D" * 140))
        kept = [os.path.join(base, f) for base, _, files in os.walk(copies) for f in files]
        self.assertEqual({get("/", k) for k in kept}, {cues(500, b"1"), database(3, b"1")}, "the originals are put aside")

        s.eject()
        self.assertEqual(s.state, "ejected")
        self.assertFalse(os.path.ismount(s.dst))
        s.insert(source)
        self.assertEqual(get(s.dst, HOT_CUES), cues(620, b"2"))
        put(s.dst, HOT_CUES, cues(700, b"3"))
        s.eject()
        self.assertEqual(get(src, HOT_CUES), cues(700, b"3"), "written a moment before ejecting")

        s.insert(source)
        put(s.dst, HOT_CUES, cues(700, b"4"))
        s.reset()                                                    # the console is switched off
        s.insert(source)
        self.assertEqual(get(s.dst, HOT_CUES), cues(700, b"4"))
        self.rounds(s)
        self.assertEqual(get(src, HOT_CUES), cues(700, b"4"))

        put(s.dst, HOT_CUES, cues(900, b"5")[:300])                  # left halfway
        self.rounds(s)
        self.assertEqual((get(src, HOT_CUES), s.info()["unsaved"]), (cues(700, b"4"), 1))
        s.reset()
        s.insert(source)
        self.assertEqual(get(s.dst, HOT_CUES), cues(700, b"4"), "back to the last good one")

        put(s.dst, HOT_CUES, cues(710, b"6"))                        # the engine is killed
        subprocess.run(["umount", "-l", s.dst])
        s = self.stick("story", src)
        s.insert(source)
        self.rounds(s)
        self.assertEqual((get(s.dst, HOT_CUES), get(src, HOT_CUES)), (cues(710, b"6"),) * 2)

        size = 3 << 20
        put(s.dst, "PIONEER REC/REC.tmp", b"RIFF")
        self.rounds(s)
        os.rename(s.dst + "/PIONEER REC/REC.tmp", os.path.join(s.dst, RECORDING))
        put(s.dst, RECORDING, wav(size, 0))
        self.rounds(s)
        self.assertIsNone(get(src, RECORDING), "an unfinished recording waits")
        put(s.dst, RECORDING, wav(size))
        self.rounds(s)
        self.assertEqual(len(get(src, RECORDING) or b""), size)
        self.assertIsNone(get(src, "PIONEER REC/REC.tmp"))
        os.unlink(s.dst + "/Contents/x.mp3")
        self.rounds(s)
        self.assertTrue(get(src, "Contents/x.mp3"), "a track is never deleted from the drive")

        export(src, b"9", 100)                                       # rekordbox exports while it is inserted
        put(src, DATABASE, database(4, b"9"))
        put(s.dst, HOT_CUES, cues(800, b"7"))
        self.rounds(s)
        self.assertEqual(get(src, HOT_CUES), cues(500, b"9"))
        self.assertIn("rekordbox", s.info()["save_error"])
        s.eject()
        self.assertTrue(s.state.startswith("error: "), s.state)
        s.insert(source)
        self.assertEqual((get(s.dst, HOT_CUES), get(s.dst, DATABASE)), (cues(500, b"9"), database(4, b"9")), "the new export counts")
        put(s.dst, HOT_CUES, cues(510, b"8"))
        self.rounds(s)
        self.assertEqual((get(src, HOT_CUES), s.info()["save_error"], s.info()["unsaved"]), (cues(510, b"8"), "", 0))
        self.assertFalse([f for _, _, files in os.walk(src) for f in files if f.endswith(".rx3-tmp")])
        s.eject()

    def test_folder(self):
        self._whole_story("folder")

    def test_drive(self):
        self._whole_story("pc:X")

    def test_empty_folder_gets_only_recordings(self):
        src = os.path.join(self.dir, "empty")
        os.makedirs(src)
        s = self.stick("test-tracks", src)
        s.insert("folder")
        put(s.dst, SETTINGS, b"D" * 140)
        self.rounds(s)
        self.assertTrue(s.using_tests)
        self.assertEqual(os.listdir(src), [])
        put(s.dst, RECORDING, wav(9000))
        self.rounds(s)
        self.assertTrue(get(src, RECORDING))
        s.eject()
        s.insert("folder")
        self.assertEqual((s.using_tests, s.count), (False, 1))
        s.eject()

    def test_pulled_out(self):
        src = self.drive()
        s = self.stick("pulled", src)
        s.insert("pc:X")
        put(s.dst, HOT_CUES, cues(520, b"S"))
        os.rename(src, src + "-away")
        os.makedirs(src)
        self.rounds(s)
        self.assertTrue(s.info()["save_error"])
        s.eject(gone=True)
        self.assertTrue(s.state.startswith("error: "), s.state)
        os.rmdir(src)
        os.rename(src + "-away", src)
        self.assertEqual(get(src, HOT_CUES), cues(500, b"1"), "the original is still on it")
        s.insert("pc:X")
        self.rounds(s)
        self.assertEqual(get(src, HOT_CUES), cues(520, b"S"))
        s.eject()

    def test_full_and_write_protected(self):
        small, protected = os.path.join(self.dir, "small"), os.path.join(self.dir, "protected")
        os.makedirs(small)
        os.makedirs(protected)
        subprocess.run(["mount", "-t", "tmpfs", "-o", "size=1m", "tmpfs", small], check=True)
        export(small)
        s = self.stick("full", small)
        s.insert("pc:X")
        put(s.dst, RECORDING, wav(2 << 20))
        put(s.dst, HOT_CUES, cues(530, b"T"))
        self.rounds(s, 4)
        self.assertTrue(s.info()["save_error"])
        self.assertEqual(get(small, HOT_CUES), cues(530, b"T"), "the hot cue gets through all the same")
        os.unlink(os.path.join(s.dst, RECORDING))
        self.rounds(s, 2)
        self.assertEqual(s.info()["save_error"], "")
        s.eject()

        subprocess.run(["mount", "--bind", small, protected], check=True)
        subprocess.run(["mount", "-o", "remount,bind,ro", protected], check=True)
        s.pc.root = protected
        s.insert("pc:X")
        put(s.dst, HOT_CUES, cues(540, b"U"))
        self.rounds(s)
        self.assertTrue(s.info()["save_error"])
        s.eject()
        self.assertTrue(s.state.startswith("error: "), s.state)
        s.pc.root = small
        s.insert("pc:X")
        self.rounds(s)
        self.assertEqual((get(small, HOT_CUES), s.info()["save_error"]), (cues(540, b"U"), ""))
        s.eject()

    def test_switching_off_does_not_wait_for_a_long_recording(self):
        src = self.drive()
        s = self.stick("long", src)
        s.insert("pc:X")
        size = 200 << 20
        put(s.dst, RECORDING, wav(size))
        os.sync()                           # the console records for minutes, so it is already on the computer's disk: umount would wait for that too
        s.keep()
        time.sleep(1.1)
        # a drive that writes 50 MB per second: whatever is still in memory is waited for in fsync, which cannot be interrupted
        real, synced = os.fsync, {}

        def slow(fd):
            real(fd)
            now = os.fstat(fd).st_size
            time.sleep(max(0, now - synced.get(fd, 0)) / 50e6)
            synced[fd] = now
        os.fsync = slow
        try:
            copying = threading.Thread(target=s.keep)
            copying.start()
            time.sleep(0.3)
            t = time.time()
            s.reset()
            waited = time.time() - t
            copying.join()
        finally:
            os.fsync = real
        self.assertLess(waited, 1.5)
        self.assertFalse(os.path.exists(os.path.join(src, RECORDING)), "it was still being copied")
        s.insert("pc:X")
        s.eject()
        self.assertEqual(os.path.getsize(os.path.join(src, RECORDING)), size, "finished when it is ejected")

    @unittest.skipUnless(shutil.which("mkfs.vfat", path="/usr/sbin:/usr/bin:/sbin:/bin") and shutil.which("bindfs"), "needs dosfstools and bindfs")
    def test_a_real_fat_drive_on_linux(self):
        """overlayfs refuses FAT: the drive is seen through bindfs, and written directly."""
        place, image = os.path.join(self.dir, "media"), os.path.join(self.dir, "fat.img")
        path = os.path.join(place, "MY DRIVE")
        os.makedirs(path)
        with open(image, "wb") as f:
            f.truncate(64 << 20)
        subprocess.run(["mkfs.vfat", "-n", "MYDRIVE", image], check=True, capture_output=True, env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin"})
        subprocess.run(["mount", "-o", "loop", image, path], check=True)
        export(path)
        drives = self.web.LocalDrives([place])
        for _ in range(30):
            if drives.list():
                break
            time.sleep(0.2)
        self.assertEqual([(d["key"], d["fs"]) for d in drives.list()], [("MY DRIVE", "FAT32")])
        s = self.stick("fat", None, drives)
        s.insert("pc:MY DRIVE")
        self.assertTrue(s.inserted, s.state)
        self.assertEqual(get(s.dst, HOT_CUES), cues(500, b"1"))
        put(s.dst, HOT_CUES, cues(620, b"2"))
        self.rounds(s, 4)
        self.assertEqual(get(path, HOT_CUES), cues(620, b"2"))
        s.eject()
        self.assertEqual(s.state, "ejected")
        subprocess.run(["umount", path], check=True)
        for _ in range(30):
            if not drives.list():
                break
            time.sleep(0.2)
        self.assertEqual(drives.list(), [])


if __name__ == "__main__":
    unittest.main()
