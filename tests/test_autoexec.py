"""A USB drive with a program for the console (bridge/autoexec.py), without a firmware: the drive and the console around it are made up.
What the program then does to the player can only be tried with the real one."""
import os, shutil, stat, subprocess, sys, tempfile, threading, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "engine"), os.path.join(ROOT, "bridge")]
from autoexec import Autoexec, process                              # noqa: E402
from tests.test_provision import KEY, TOOLS, encrypt                # noqa: E402
from tests.test_usb import get, load, put                           # noqa: E402
import provision                                                    # noqa: E402

SCRIPT = b"#!/bin/sh\n./rbp &\n    NEW=$!\necho \"NEW=$!\"\n"


class Player:
    """The part of rx3_web.Player that Autoexec uses, with nothing behind it."""
    def __init__(self, chroot):
        self.chroot, self.lock, self.on, self.back = chroot, threading.Lock(), True, 0
        self.proc = subprocess.Popen(["sleep", "60"])

    def taken_back(self):
        self.back += 1


class Control:
    shift = set()


class Program(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)
        self.ch, self.usb = os.path.join(self.dir, "ch"), os.path.join(self.dir, "usb")
        for d in ("proc", "tmp", "dev", "root/pdj", "mnt/iso"):
            os.makedirs(os.path.join(self.ch, d))
        os.makedirs(self.usb)
        put(self.ch, "usr/local/pdj/aes256.key", KEY)
        self.player = Player(self.ch)
        self.addCleanup(self.player.proc.wait)
        self.addCleanup(self.player.proc.kill)
        self.program = Autoexec(self.player, Control(), os.path.join(self.dir, "layer"))

    def drive(self, files, key=KEY):
        """autoexec.bin as rx3-toolkit makes it: an ISO image, encrypted like the firmware's update but with nothing after it."""
        if not TOOLS[0]:
            if os.environ.get("CI"):
                self.fail("genisoimage is missing")
            self.skipTest("needs genisoimage")
        src, iso = os.path.join(self.dir, "src"), os.path.join(self.dir, "a.iso")
        shutil.rmtree(src, ignore_errors=True)
        for name, (data, mode) in files.items():
            put(src, name, data)
            os.chmod(os.path.join(src, name), mode)
        subprocess.run([TOOLS[0], "-quiet", "-R", "-o", iso, src], check=True, capture_output=True)
        put(self.usb, "autoexec.bin", encrypt(get(self.dir, "a.iso"), provision.read_key(key)))
        return os.path.join(self.usb, "autoexec.bin")

    def test_opens_what_the_console_opens(self):
        name = "modules/theme-white/a-name-longer-than-iso-9660-allows.sh"
        path = self.drive({"autoexec.sh": (SCRIPT, 0o644), name: (b"x" * 5000, 0o644), "lib/tool": (b"t", 0o755)})
        self.assertTrue(self.program.on(self.usb))
        put(self.ch, "mnt/iso/left", b"from the drive before")
        self.program.unpack(self.program.open_image(path))
        iso = os.path.join(self.ch, "mnt/iso")
        self.assertEqual(sorted(os.listdir(iso)), ["autoexec.sh", "lib", "modules"])
        self.assertEqual(get(iso, name), b"x" * 5000)
        self.assertEqual([os.stat(os.path.join(iso, f)).st_mode & 0o777 for f in ("autoexec.sh", "lib/tool", name)], [0o755, 0o755, 0o644])
        script = get(iso, "autoexec.sh").decode()
        self.assertIn("\n    NEW=$!; _seen=0; while ", script, "waits to see the player it has started")
        self.assertIn('\necho "NEW=$!"\n', script, "and nothing else is changed")
        self.assertEqual(subprocess.run(["sh", "-n", os.path.join(iso, "autoexec.sh")]).returncode, 0)

    def refused(self, why):
        self.program.run(self.usb, "/media/usb1/sda1", threading.Event())
        self.assertEqual(self.program.state, "not started: " + why)
        self.assertEqual(self.player.back, 1, "the player is ours again")
        self.assertFalse(os.path.exists(self.program.layer), "nothing was touched")

    def test_another_key(self):
        self.drive({"autoexec.sh": (SCRIPT, 0o755)}, key=KEY[::-1].strip() + b"\n")
        self.refused("it is not for this console")

    def test_not_an_image(self):
        put(self.usb, "autoexec.bin", b"MZ")
        self.refused("it is not for this console")

    def test_too_large(self):
        put(self.usb, "autoexec.bin", b"")
        os.truncate(os.path.join(self.usb, "autoexec.bin"), Autoexec.LARGEST + 1)
        self.refused("it is too large")

    def test_without_a_script(self):
        self.drive({"readme.txt": (b"", 0o644)})
        self.refused("there is no autoexec.sh inside")

    def test_a_drive_without_a_program(self):
        self.program.run(self.usb, "/media/usb1/sda1", threading.Event())
        self.assertEqual((self.program.state, self.player.back), ("", 0))

    def test_shift_on_the_panel(self):
        pipe = os.path.join(self.ch, "dev/subucom_spi1.0")
        os.mkfifo(pipe)
        for held, seen in ((set(), (0, 0)), ({1}, (1, 0)), ({2}, (0, 1))):
            self.program._frame(held)
            frame = get(self.ch, "dev/subucom_spi1.0")
            self.assertEqual((len(frame), frame[3], frame[18], frame[34]), (104, 1, *seen))
        self.program._pipe()
        self.assertEqual(os.listdir(os.path.dirname(pipe)), ["subucom_spi1.0"])
        self.assertTrue(stat.S_ISFIFO(os.stat(pipe).st_mode), "the pipe is back")

    def test_nothing_is_left_at_power_off(self):
        for name in ("tmp/rx3-runtime/a", "tmp/rx3-patch.state", "tmp/rx3-frame", "tmp/smdj.rev", "proc/12/stat", "proc/.12/stat", "proc/mounts", "mnt/iso/autoexec.sh"):
            put(self.ch, name, b"x")
        put(self.program.layer, "written/rbp", b"changed by the mod")
        self.program.state = "active"
        self.program.kill()
        self.program.clear()
        self.assertEqual(self.program.state, "")
        self.assertEqual(sorted(os.listdir(os.path.join(self.ch, "tmp"))), ["rx3-frame", "smdj.rev"], "the emulator's own files stay")
        self.assertEqual(os.listdir(os.path.join(self.ch, "proc")), ["mounts"])
        self.assertFalse(os.path.exists(os.path.join(self.ch, "mnt/iso")) or os.path.exists(self.program.layer))

    def test_kills_what_the_script_left_running(self):
        script = subprocess.Popen(["sh", "-c", "sleep 60 & sleep 60; true"], start_new_session=True)
        self.program.sessions.add(script.pid)
        self.program.kill()
        self.assertEqual(script.wait(5), -9)
        left = [p for p in map(process, filter(str.isdigit, os.listdir("/proc"))) if p and p[3] == script.pid and p[1] not in "ZX"]
        self.assertEqual((left, self.program.sessions), ([], set()))


class Around(unittest.TestCase):
    """What rx3_web.py does for it."""
    @classmethod
    def setUpClass(cls):
        cls.web = load()

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)

    def test_the_folder_takes_the_mod_along(self):
        os.makedirs(os.path.join(self.dir, "ch/proc"))
        for fifo in ("udev_usb1", "udev_usbctn1"):
            os.mkfifo(os.path.join(self.dir, "ch/proc", fifo))
        taken = ["RX3_RUNTIME/settings.txt", "RX3_STEMS/a.rx3stem", "PIONEER/rekordbox/export.pdb", "Contents/x.mp3", "autoexec.bin"]
        for name in taken + ["Contents/autoexec.bin", "notes.txt"]:
            put(os.path.join(self.dir, "usb"), name, b"x")
        stick = self.web.UsbStick(os.path.join(self.dir, "ch"), 1, os.path.join(self.dir, "usb"), "", None, "", "")
        self.assertEqual(sorted(rel for _, rel in stick._sources()), sorted(taken))

    def test_which_shift_is_held(self):
        class Fifo:
            def write(self, data):
                return True
        control = self.web.Control(Fifo())
        for op, ch, held in ((0, 1, {1}), (0, 2, {1, 2}), (2, 1, {2}), (2, 2, set())):
            control.key(control.SHIFT, op, ch)
            self.assertEqual(control.shift, held)
        control.key(0x4101, 0, 1)
        self.assertEqual(control.shift, set())


if __name__ == "__main__":
    unittest.main()
