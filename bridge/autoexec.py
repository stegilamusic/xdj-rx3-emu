"""autoexec.py - a USB drive that carries a program for the console, started as the real console starts it.

When a drive with a file `autoexec.bin` is inserted, the firmware (/root/pdj/decrypt_autoexec.sh) opens it with the console's own key,
mounts the ISO 9660 image inside on /mnt/iso and runs its autoexec.sh, giving it the drive's folder. That is how the maker's service
programs work, and the mods too: they change the player in memory and start it again. Nothing stays: at power-off everything is as before.

Here it is the same, with the very script that is on the drive. What it finds around it is made to look like the console:

  /root/pdj          everything it writes there goes into a layer (overlayfs), thrown away when the console is switched off or on again
  /proc/<pid>        the console's /proc is a folder of pretended files: while the script runs, the player's process is shown there
  subucom_spi1.0     one frame of the front panel, from which a mod reads whether SHIFT is held (then it does not start)
  /proc/meminfo, /proc/uptime, /proc/net/udp

The player that the script starts is /root/pdj/rbp, not our rbp-pi: shims/rx3-guest.c adapts it to the emulator in memory. It is not a
child of ours (Adopted); its log goes into the usual file through an open descriptor, RX3_LOG_FD.
"""
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "engine"))
import provision                                     # noqa: E402

PLAYERS = (b"rbp", b"rbp-pi")
OURS = re.compile(r"rx3-(boot|frame|master|cue|leds|art|g2d|query|keycodes)")          # in /tmp: the emulator's own files
# what a console of this kind says: a mod decides from here how much memory it may use
MEMINFO = "MemTotal: 2064000 kB\nMemFree: 1300000 kB\nBuffers: 2000 kB\nCached: 90000 kB\n"
# The console's system shows a new process at once, here it takes a moment: whoever has just started the player waits to see it
STARTED = re.compile(r"^([ \t]*)NEW=\$![ \t]*$", re.M)
WAIT = r"\1NEW=$!; _seen=0; while [ ! -e /proc/$NEW/stat ] && [ $_seen -lt 100 ]; do _seen=$((_seen + 1)); usleep 20000; done"


def process(pid):
    """(name, state, parent, session, start time) of a process, or None."""
    try:
        with open(f"/proc/{pid}/stat", "rb") as f:
            s = f.read()
    except OSError:
        return None
    end = s.rindex(b")")
    v = s[end + 2:].split()
    return s[s.index(b"(") + 1:end], v[0].decode(), int(v[1]), int(v[3]), v[19]


def alive(p):
    return p is not None and p[1] not in "ZX"


class Adopted:
    """The player started by the drive's program, with the part of subprocess.Popen that Player uses."""

    def __init__(self, pid):
        self.pid, self.returncode, self.born = pid, None, (process(pid) or (0,) * 5)[4]

    def poll(self):
        if self.returncode is None:
            p = process(self.pid)
            if not alive(p) or p[4] != self.born:
                self.returncode = -1
        return self.returncode

    def wait(self):
        while self.poll() is None:
            time.sleep(.02)


class Autoexec:
    """`state` is for the page: "", "starting", "active", or why it did not start. Everything that changes is protected by player.lock;
    `gen` changes when the console is switched off or on again, and whoever was following the old one stops."""

    NAME, LONGEST, LARGEST = "autoexec.bin", 180.0, 64 << 20

    def __init__(self, player, control, layer, overlay=""):
        self.player, self.control, self.layer, self.overlay = player, control, layer, overlay
        self.chroot = os.path.realpath(player.chroot)
        self.pdj, self.iso, self.panel = (os.path.join(self.chroot, p) for p in ("root/pdj", "mnt/iso", "dev/subucom_spi1.0"))
        self.state, self.gen, self.sessions, self.pid = "", 0, set(), None
        self.on_start = []                  # to be called when another player has taken the place of the one before

    def on(self, root):
        return os.path.isfile(os.path.join(root, self.NAME))

    # ---- the image
    def open_image(self, path):
        with open(os.path.join(self.chroot, "usr/local/pdj/aes256.key"), "rb") as f:
            key = provision.read_key(f.read(4096))
        if os.path.getsize(path) > self.LARGEST:
            raise ValueError("it is too large")
        with open(path, "rb") as f:
            data = f.read()
        data = data[:len(data) // provision.SECTOR * provision.SECTOR]
        if provision.unlock(data, key, 0x8000, 0x8200)[1:6] != b"CD001":
            raise ValueError("it is not for this console")
        return provision.unlock(data, key, 0, len(data))

    def unpack(self, image):
        shutil.rmtree(self.iso, ignore_errors=True)
        os.makedirs(self.iso)
        for name, mode, data in provision.iso_tree(image):
            path = os.path.join(self.iso, name)
            if data is None:
                os.makedirs(path, exist_ok=True)
                continue
            if name == "autoexec.sh":
                data, mode = STARTED.sub(WAIT, data.decode("latin-1")).encode("latin-1"), 0o755
            with open(path, "wb") as f:
                f.write(data)
            os.chmod(path, mode or 0o755)
        if not os.path.exists(os.path.join(self.iso, "autoexec.sh")):
            raise ValueError("there is no autoexec.sh inside")

    # ---- the console around the script
    def _cover(self):
        """From now on what is written in /root/pdj is only in the layer."""
        if os.path.ismount(self.pdj):
            return                          # the drive was taken out and put in again: the mod is still there, as on the console
        shutil.rmtree(self.layer, ignore_errors=True)
        for d in ("written", "work"):
            os.makedirs(os.path.join(self.layer, d))
        r = subprocess.run(["mount", "-t", "overlay", "overlay", "-o",
                            f"lowerdir={self.pdj},upperdir={self.layer}/written,workdir={self.layer}/work{self.overlay}", self.pdj],
                           capture_output=True, text=True)
        if r.returncode:
            raise OSError(r.stderr.strip())

    def _frame(self, shift):
        """A frame of the panel in place of the pipe: byte 18 and 34, bit 0, are the two SHIFT keys."""
        frame = bytearray(104)
        frame[3], frame[18], frame[34] = 1, 1 in shift, 2 in shift
        if not os.path.exists(self.panel + ".pipe"):
            os.rename(self.panel, self.panel + ".pipe")
        with open(self.panel, "wb") as f:
            f.write(frame)

    def _pipe(self):
        if os.path.exists(self.panel + ".pipe"):
            os.replace(self.panel + ".pipe", self.panel)

    def _write(self, rel, data):
        with open(os.path.join(self.chroot, "proc", rel), "wb") as f:
            f.write(data if isinstance(data, bytes) else data.encode())

    def _show(self, pid, state):
        """The player in the console's /proc, under the name and with the options that it has on the console."""
        real, new, dest = f"/proc/{pid}/", f".{pid}", os.path.join(self.chroot, "proc", str(pid))

        def read(name):
            with open(real + name, "rb") as f:
                return f.read()
        folder = os.path.join(self.chroot, "proc", new)
        shutil.rmtree(folder, ignore_errors=True)
        os.makedirs(os.path.join(folder, "fd"))
        args = read("cmdline").split(b"\0")[:-1]
        last = max((i for i, a in enumerate(args) if os.path.basename(a) in PLAYERS), default=len(args) - 1)
        self._write(new + "/cmdline", b"\0".join([b"/root/pdj/rbp", *args[last + 1:], b""]))
        self._write(new + "/environ", read("environ"))
        self._write(new + "/comm", "rbp\n")
        self._write(new + "/stat", f"{pid} (rbp) {state} 1\n")
        maps = []
        for line in read("maps").decode("utf-8", "replace").splitlines():       # as the console sees them: its paths, its inodes, executable
            v = line.split(None, 5)
            if len(v) == 6 and v[5].startswith(self.chroot + "/") and not v[5].endswith(" (deleted)"):
                try:
                    maps.append(f"{v[0]} r-xp {v[2]} {v[3]} {os.stat(v[5]).st_ino} {v[5][len(self.chroot):]}\n")
                except OSError:
                    pass
        self._write(new + "/maps", "".join(maps))
        os.symlink("/root/pdj", os.path.join(folder, "cwd"))
        os.symlink("/root/pdj/rbp", os.path.join(folder, "exe"))
        shutil.rmtree(dest, ignore_errors=True)
        os.rename(folder, dest)

    def _channels(self, pid):
        """Which of the pretended files the player has open: from here the script knows that it is listening for the USB drives."""
        folder = os.path.join(self.chroot, "proc", str(pid), "fd")
        try:
            for fd in os.listdir(f"/proc/{pid}/fd"):
                to = os.readlink(f"/proc/{pid}/fd/{fd}")
                if to.startswith(self.chroot + "/proc/udev") and not os.path.lexists(os.path.join(folder, fd)):
                    os.symlink(to[len(self.chroot):], os.path.join(folder, fd))
        except OSError:
            pass

    def _hide(self, pid):
        shutil.rmtree(os.path.join(self.chroot, "proc", str(pid)), ignore_errors=True)

    # ---- following the player
    def _player(self):
        """The live player: the one the bridge started or one started from the drive. Its children, for an instant, have its name."""
        found = {}
        ours = set(self.sessions)
        if self.player.proc is not None:
            ours.add(self.player.proc.pid)
        for d in os.listdir("/proc"):
            if d.isdigit():
                p = process(d)
                if alive(p) and p[0] in PLAYERS and p[3] in ours:
                    found[int(d)] = p
        return max((pid for pid, p in found.items() if p[2] not in found), default=None)

    def _step(self, gen):
        """Looks once at what the script has done. False: the console has been switched off, there is nothing left to follow."""
        with self.player.lock:
            if gen != self.gen:
                return False
            pid, was = self._player(), self.pid
            if pid != was:
                if was is not None:                          # before the script starts another one it waits a second
                    self._hide(was)
                    self._pipe()
                    self.player.lost()
                self.pid = pid
                if pid is not None:
                    try:
                        self._show(pid, "S")
                    except OSError:                          # already gone
                        self._hide(pid)
                        self.pid = None
                    else:
                        self.player.adopt(Adopted(pid))
            started = self.pid if pid != was else None
            if self.pid is not None:
                self._channels(self.pid)
            self._write("uptime", f"{time.clock_gettime(time.CLOCK_BOOTTIME):.2f} 0.00\n")
            with open("/proc/net/udp", "rb") as f:           # the player listens there for its service commands
                self._write("net/udp", f.read())
        if started:
            for fn in self.on_start:
                fn()
        return True

    def _follow(self, gen, script):
        """The script may still have something to do, and leaves a small program running, which starts the player again if it quits."""
        while self._step(gen):
            script.poll()
            time.sleep(.3)

    def _patch_state(self, since=0.0):
        """What rx3-toolkit says it has done, if it is the one."""
        path = os.path.join(self.chroot, "tmp/rx3-patch.state")
        try:
            with open(path) as f:
                return f.read().strip() if os.path.getmtime(path) >= since else ""
        except OSError:
            return ""

    def _up(self, t0):
        """The player is ready with the mod: nobody has to wait for the script's last touches."""
        return self._patch_state(t0 - 1) == "patched" and self.player.ready()

    def run(self, root, guest, cut):
        """Runs the program of the drive mounted in `root` (for the console `guest`) and waits for it to finish. `cut`: to be given up."""
        if not self.on(root):
            return
        fd = None
        try:
            image = self.open_image(os.path.join(root, self.NAME))
            with self.player.lock:
                if not self.player.on or self.player.proc is None or self.player.proc.poll() is not None:
                    return
                self.gen, gen, shift, before = self.gen + 1, self.gen + 1, set(self.control.shift), self.state
                self.state = "starting"
                self.unpack(image)
                self._cover()
                self._frame(shift)
                self._write("meminfo", MEMINFO)
                os.makedirs(os.path.join(self.chroot, "proc/net"), exist_ok=True)
                self.pid = self._player()
                if self.pid is not None:
                    self._show(self.pid, "S")
                fd = self.player.hand_over()
                script = subprocess.Popen(["chroot", self.chroot, "/bin/sh", "-c", 'cd /mnt/iso && exec ./autoexec.sh "$1"', "sh", guest],
                                          env={"PATH": "/usr/bin:/bin:/usr/sbin:/sbin", "HOME": "/root", "RX3_LOG_FD": str(fd),
                                               **{k: v for k, v in os.environ.items() if k == "RX3_WSL_PORT"}},
                                          pass_fds=(fd,), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, start_new_session=True)
                self.sessions.add(script.pid)
            print(f"{self.NAME} from {guest}: started", flush=True)
            t0 = time.time()
            while script.poll() is None and not cut.is_set() and self._step(gen) and not self._up(t0):
                if time.time() - t0 > self.LONGEST:
                    script.kill()
                time.sleep(.03)
            if not self._step(gen):
                return
            with self.player.lock:
                self._pipe()
                self.player.taken_back()
            self.state = self._outcome(shift, before)
            print(f"{self.NAME}: {self.state} ({time.time() - t0:.0f} s, code {script.poll()})", flush=True)
            threading.Thread(target=self._follow, args=(gen, script), daemon=True).start()
        except (OSError, ValueError, provision.SetupError) as e:
            self.state = f"not started: {e}"
            print(f"{self.NAME}: {self.state}", flush=True)
            with self.player.lock:
                self._pipe()
                self.player.taken_back()
        finally:
            if fd is not None:
                os.close(fd)

    def _outcome(self, shift, before):
        if shift:
            return before if before == "active" else "not started: SHIFT was held down"
        try:
            with open(f"/proc/{self.pid}/environ", "rb") as f:
                loaded = [v for v in f.read().split(b"\0") if v.startswith(b"LD_PRELOAD=")]
        except OSError:
            return "not started: the player has quit"
        if loaded and re.search(rb"[: ]", loaded[0]):              # something more than our own library
            return "active"
        if self._patch_state() == "deferred":
            return "not started: there is another drive in the other port"
        return "not started: the program on the drive refused"

    # ---- power
    def kill(self):
        """With player.lock held: the script, what it left running and its player."""
        for sid in self.sessions:
            for _ in range(20):
                members = [int(d) for d in os.listdir("/proc") if d.isdigit() and (p := process(d)) and p[3] == sid and p[1] not in "ZX"]
                for pid in members:
                    try:
                        os.kill(pid, signal.SIGKILL)
                    except OSError:
                        pass
                if not members:
                    break
                time.sleep(.02)
        self.sessions.clear()

    def clear(self):
        """With player.lock held and no player running: the memory is empty again."""
        self.gen, self.state, self.pid = self.gen + 1, "", None
        self._pipe()
        for _ in range(5):
            if not os.path.ismount(self.pdj):
                break
            if subprocess.run(["umount", self.pdj], capture_output=True).returncode:
                subprocess.run(["umount", "-l", self.pdj], capture_output=True)
        shutil.rmtree(self.layer, ignore_errors=True)
        shutil.rmtree(self.iso, ignore_errors=True)
        for d in os.listdir(os.path.join(self.chroot, "proc")):
            if d.lstrip(".").isdigit():
                shutil.rmtree(os.path.join(self.chroot, "proc", d), ignore_errors=True)
        tmp = os.path.join(self.chroot, "tmp")
        for name in os.listdir(tmp):
            if name.startswith("rx3-") and not OURS.match(name):
                p = os.path.join(tmp, name)
                shutil.rmtree(p, ignore_errors=True) if os.path.isdir(p) and not os.path.islink(p) else os.unlink(p)
