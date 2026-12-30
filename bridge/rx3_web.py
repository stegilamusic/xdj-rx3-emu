#!/usr/bin/env python3
"""rx3_web.py - the bridge between the emulated player and the page that draws the console.

It runs in the engine (engine/run.sh), next to the chroot made from the firmware. It starts and watches the player and offers over HTTP:

  GET  /                the drawn console (slate.html)
  WS   /ws              the console's fast lane: commands in (the same pairs as /api/batch), lamps, levels and status out as they change
  WS   /ws/screen       the screen: only the rows that changed, lossless, when the frame is finished (see rx3rt.c)
  WS   /ws/audio?src=master|cue  audio: PCM S16LE 44.1 kHz stereo, a message every ~1.5 ms
  WS   /ws/sound        for windows/rx3-sound.cpp, see Sound
  GET  /api/leds        the panel's lamps and the channel levels, from the firmware (JSON)
  GET  /stream.mjpg     the live screen (MJPEG: one frame at each change)
  GET  /frame.jpg?after=N  a JPEG frame newer than N (long polling)
  GET  /shot.png        the current frame as PNG
  GET  /audio.raw?src=master|cue  live audio: a stream of PCM S16LE 44.1 kHz stereo
  GET  /api/status      state of player, controls, screen, audio and USB (JSON)
  GET  /api/pixels?at=x,y;x,y  colours of some points of the screen (automatic tests)
  GET  /api/log         the last lines of the player's log
  POST /api/key         {key, op, ch, value, analog}  -> one control record
  POST /api/tap         {key, ch}                     -> press, 150 ms, release
  POST /api/turn        {key, ch, ticks}              -> clicks (rotary, encoders) + a zero report
  POST /api/jog         {ch, speed}                   -> speed of the jog wheel (1.0 = normal), see Jog
  POST /api/touch       {down, x, y}  (pixels, 1280x800)
  GET  /api/drives      what can be inserted: the computer's USB drives and the folders USB1/USB2 (JSON)
  POST /api/usb         {slot: 1|2, action: "insert"|"eject", source: "folder"|"pc:F"}
  POST /api/pc/sync     only for windows/pc-drives.ps1, the helper on Windows that lists and attaches the USB drives
  POST /api/settings    {hotcue_color, quantize_off, wave_3band: true|false}  the console's options (GET: as they are now)
  POST /api/restart     starts the player again
  POST /api/power       {"on": true|false}: the console's switch
  POST /api/shutdown    ejects everything; status "leaving" says when it is done
  POST /api/stop        stops the engine

The chroot's pretended devices (protocols from nanocodium/xdj-rx3-emu and Rx3-flx4):
  /dev/rx3-control     records <iiiifi: key, op, channel, value, analog, extra, read by the control shim. op 0 press, 2 release, 4
                       analog/clicks, 5 position (-1..1). Channel: 0 general, 1/2 deck or mixer channel.
                       The jog wheel (0x4305) uses analog = speed and extra = position.
  /dev/tsc2007_2-0048  samples <BBHH: down, 0, raw x, y of the tsc2007 touch controller (X mirrored), every 10 ms while the finger is down,
                       then 10 of release.
  /dev/fb0             a file 1280x800, 2 bytes per pixel (RGB565).
  /tmp/rx3-frame       counters of the frames (tag, vsyncs, rows drawn) written by shims/rx3-frame.c
  /tmp/rx3-master.raw  the master's audio (and rx3-cue.raw, the headphones'); truncated at 32 MB, then it starts over.
  /proc/udev_usbctnN   fifo: "connect"/"disconnect" of USB port N
  /proc/udev_usbN      fifo: "mount <dir>"/"umount <dir>" of the volume
  /dev/sdX1            a FAT image: the firmware checks with blkid that it is vfat

The server listens only on 127.0.0.1 (on macOS on a vsock that only the app reaches), so it cannot be reached from the network. Pages of
other sites open in the same browser get a 403 (Host and Origin are checked).
"""
import argparse
import array
import base64
import ctypes
import errno
import filecmp
import hashlib
import hmac
import io
import json
import math
import os
import queue
import random
import re
import shutil
import signal
import socket
import stat
import struct
import subprocess
import sys
import threading
import time
import zlib
from http.server import BaseHTTPRequestHandler

from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from autoexec import Autoexec                        # noqa: E402
from server import LOCAL_HOSTS, make_server          # noqa: E402

W, H = 1280, 800
FRAME = W * H * 2           # RGB565
MOD_FOLDERS = ("RX3_RUNTIME", "RX3_STEMS")           # of rx3-toolkit, next to autoexec.bin: settings, samples, stems
HERE = os.path.dirname(os.path.abspath(__file__))


def now():
    """Clock for measurements and pace. In WSL2's virtual machine the kernel's tick is adjusted (adjtimex 10813 us instead of 10000):
    CLOCK_MONOTONIC, time.monotonic() and the sleeps run about 8% fast. CLOCK_MONOTONIC_RAW is not affected and follows real time; the
    shim uses it too, for the pace of the audio."""
    return time.clock_gettime(time.CLOCK_MONOTONIC_RAW)


def sleep_until(deadline):
    """Sleeps until `deadline` (by the now() clock). time.sleep counts on the fast clock and wakes up a little early: it is repeated
    until the time has come."""
    while True:
        left = deadline - now()
        if left <= 0:
            return
        time.sleep(left)


class Fifo:
    """Writes to one of the chroot's fifos. Opened O_RDWR|O_NONBLOCK: it does not block even if the player is not reading yet (the data
    stay in the pipe's buffer)."""

    def __init__(self, path):
        self.path, self.fd, self.lock = path, None, threading.Lock()

    def write(self, data):
        with self.lock:
            for _ in range(2):
                try:
                    if self.fd is None:
                        self.fd = os.open(self.path, os.O_RDWR | os.O_NONBLOCK)
                    os.write(self.fd, data)
                    return True
                except OSError:
                    self._close()
            return False

    def reset(self):
        """Closes the fifo: if nobody else has it open the buffer is thrown away (so a restarted player does not read old commands)."""
        with self.lock:
            self._close()

    def _close(self):
        if self.fd is not None:
            try:
                os.close(self.fd)
            except OSError:
                pass
        self.fd = None


class Control:
    """Comandi verso control-shim (tasti, manopole, fader, jog)."""

    SHIFT = 0x4103

    def __init__(self, fifo):
        self.fifo = fifo
        self.panel = None              # the panel's positions (see Panel), if there is one
        self.shift = set()             # decks whose SHIFT is held
        self.zero, self.zcond = {}, threading.Condition()
        threading.Thread(target=self._zeros, daemon=True).start()

    def key(self, key, op, ch=0, value=0, analog=0.0, extra=0):
        if self.panel is not None:
            self.panel.note(key, op, ch, value, analog)
        if key == self.SHIFT and op in (0, 2):
            (self.shift.discard if op else self.shift.add)(ch)
        return self.fifo.write(struct.pack("<iiiifi", key, op, ch, value, analog, extra))

    def tap(self, key, ch=0):
        ok = self.key(key, 0, ch)
        time.sleep(0.15)
        return self.key(key, 2, ch) and ok

    def turn(self, key, ch, ticks):
        """Clicks of an encoder; 30 ms after the last one comes the zero (knob still), from another thread: whoever turns it fast does not
        wait 30 ms at every click."""
        ok = self.key(key, 4, ch, ticks)
        with self.zcond:
            self.zero[(key, ch)] = now() + 0.03
            self.zcond.notify()
        return ok

    def _zeros(self):
        while True:
            with self.zcond:
                while not self.zero:
                    self.zcond.wait()
                t = now()
                due = [k for k, d in self.zero.items() if d <= t]
                for k in due:
                    del self.zero[k]
            for key, ch in due:
                self.key(key, 4, ch, 0)
            if not due:
                time.sleep(0.005)


class Panel:
    """Positions of knobs, faders and switches. When it is switched on, the real console tells the firmware where each control is; here
    the bridge does, and it remembers the last position sent: after a restart of the player the firmware and the drawing still agree, and
    a page loaded again finds the knobs where they were (GET /api/panel).
    The real panel uses operation 5 for all of them: 'value' for the switches with positions, 'analog' (0..1; -1..1 for the tempo) for
    knobs and faders."""

    ABSOLUTE = 5
    PER_CH = {0x5019: .5, 0x501A: .5, 0x501B: .5, 0x501C: .5,     # TRIM, HI, MID, LOW
              0x509D: .5, 0x50A7: .5, 0x501E: 1.0, 0x4109: 0.0}   # COLOR, PARAMETER, fader, TEMPO
    COMMON = {0x6017: .5, 0x4403: .6, 0x4404: .5, 0x4405: 0.0,    # crossfader, MASTER, BOOTH, MIXING
              0x4406: .5, 0x440A: .5, 0x448F: .5, 0x0815: .5, 0x0816: .5}  # cuffie, AUX, DEPTH, EQ MIC
    SWITCHES = {(0x501F, 1): 0, (0x501F, 2): 0,                   # ingressi: DECK
                (0x4409, 0): 0, (0x0814, 0): 0, (0x6018, 0): 1,   # AUX OFF, MIC OFF, curva dolce
                (0x448B, 0): 0, (0x448C, 0): 0}                   # DELAY, CH 1

    def __init__(self, control, log):
        self.control, self.log, self.lock, self.gen = control, log, threading.Lock(), 0
        self.on_ready = []             # to be called when the player is ready and has been given the positions
        self.ready = False             # the player running now has been given them
        self.pos = {(k, ch): (0, v) for ch in (1, 2) for k, v in self.PER_CH.items()}
        self.pos.update({(k, 0): (0, v) for k, v in self.COMMON.items()})
        self.pos.update({k: (v, 0.0) for k, v in self.SWITCHES.items()})
        control.panel = self

    def note(self, key, op, ch, value, analog):
        if op == self.ABSOLUTE and (key, ch) in self.pos:
            with self.lock:
                self.pos[(key, ch)] = (value, analog)

    def info(self):
        with self.lock:
            return {f"{k}.{ch}": [v, a] for (k, ch), (v, a) in self.pos.items()}

    def restart(self):
        """The player starts again: as soon as the mixer is ready it is given all the positions."""
        self.gen, self.ready = self.gen + 1, False
        threading.Thread(target=self._send_all, args=(self.gen,), daemon=True).start()

    def cancel(self):
        """The player has been switched off: nobody waits for it to be ready any more."""
        self.gen, self.ready = self.gen + 1, False

    def _send_all(self, gen):
        deadline = now() + 180
        time.sleep(3)                          # in the meantime the old log has been truncated
        while now() < deadline and gen == self.gen:
            try:
                with open(self.log, "rb") as f:
                    if b"rx3 panel: deck 1 on channel 1" in f.read(4 << 20):
                        break
            except OSError:
                pass
            time.sleep(0.5)
        else:
            return
        if gen != self.gen:
            return
        with self.lock:
            todo = sorted(self.pos.items())
        for (key, ch), (value, analog) in todo:
            self.control.key(key, self.ABSOLUTE, ch, value, analog)
            time.sleep(0.005)
        print("panel positions sent to the firmware", flush=True)
        if gen == self.gen:
            self.ready = True
        for fn in self.on_ready:
            fn()


class Jog:
    """The jog wheels of the two decks. The firmware (ui::PlayerInnards::onKey_Jog) wants key 0x4305 with op 4, the platter's speed in
    'analog' (1.0 = one turn in 1.8 s, the normal speed of the record; negative = backwards) and in 'extra' the position of the wheel, a
    16-bit counter with 1620 pulses a turn: on the real console ui::JogSpeedGuesser sends that, from the pulses of the jog's
    microcontroller. With the platter touched (0x4306) the speed moves the track (scratch); without touch it bends the pitch while playing
    and searches finely in pause.
    The browser sends the speed some forty times a second; here it is repeated every 10 ms (and at once when a new one comes), adding up
    the position, and if nothing comes for 120 ms it goes back to zero (finger still or browser stuck), with a last message at speed 0."""

    KEY, PPR, SEC_PER_REV = 0x4305, 1620, 1.8
    STEP, TIMEOUT = 0.010, 0.12

    def __init__(self, control):
        self.control, self.cond, self.fresh = control, threading.Condition(), False
        self.decks = {ch: {"speed": 0.0, "pos": 0.0, "seen": 0.0, "active": False} for ch in (1, 2)}
        threading.Thread(target=self._run, daemon=True).start()

    def set(self, ch, speed):
        with self.cond:
            d = self.decks[ch]
            d["speed"], d["seen"], d["active"] = speed, now(), True
            self.fresh = True
            self.cond.notify()
        return True

    def _run(self):
        last = now()
        while True:
            with self.cond:
                while not any(d["active"] for d in self.decks.values()):
                    self.cond.wait()
                    last = now() - 0.002
                self.fresh = False
                t = now()
                dt, last, out = t - last, t, []
                for ch, d in self.decks.items():
                    if not d["active"]:
                        continue
                    if t - d["seen"] > self.TIMEOUT:
                        d["speed"] = 0.0
                    d["pos"] += d["speed"] * self.PPR / self.SEC_PER_REV * dt
                    out.append((ch, d["speed"], int(d["pos"]) & 0xFFFF))
                    if d["speed"] == 0.0:
                        d["active"] = False
            for ch, speed, pos in out:
                self.control.key(self.KEY, 4, ch, 0, speed, pos)
            time.sleep(0.003)                  # never closer together than this
            with self.cond:
                self.cond.wait_for(lambda: self.fresh, self.STEP - 0.003)


class Touch:
    """The firmware's tsc2007 driver wants a stream of samples while the finger is down and a few samples of release afterwards."""

    HOLD_MIN = 6        # least "down" samples (60 ms): a mouse click lasts a few ms

    def __init__(self, fifo):
        self.fifo, self.lock, self.wake = fifo, threading.Lock(), threading.Event()
        self.down, self.x, self.y = False, 0, 0
        self.hold_left, self.pending_up, self.release_left = 0, False, 0
        threading.Thread(target=self._run, daemon=True).start()

    def set(self, down, x, y):
        with self.lock:
            if down:
                if not self.down:
                    self.hold_left = self.HOLD_MIN
                self.down, self.pending_up, self.x, self.y = True, False, x, y
            elif self.down:
                self.pending_up, self.x, self.y = True, x, y
        self.wake.set()

    def _run(self):
        while True:
            if self.down or self.release_left:
                time.sleep(0.01)
            else:                          # at rest it sleeps; a new touch wakes it at once
                self.wake.wait()
            self.wake.clear()
            with self.lock:
                down, x, y = self.down, self.x, self.y
                if down:
                    if self.hold_left:
                        self.hold_left -= 1
                    if self.pending_up and not self.hold_left:
                        self.down, self.pending_up, self.release_left = False, False, 10
                elif self.release_left:
                    self.release_left -= 1
                else:
                    continue
            rx = 37 + (W - x) * 3976 // W
            ry = 72 + y * 3856 // H
            self.fifo.write(struct.pack("<BBHH", 1 if down else 0, 0, rx, ry))


class Screen:
    """The screen for whoever does not use the WebSocket (/frame.jpg, /stream.mjpg, /shot.png, automatic tests). The JPEG is made only
    while someone asks for it, at most `fps` times a second of real time: the drawn console gets its frames from rx3rt.c."""

    IDLE = 5.0          # seconds without requests after which it stops

    def __init__(self, path, info, boot, fps):
        self.path, self.info, self.boot, self.period = path, info, boot, 1.0 / fps
        self.cond = threading.Condition()
        self.seq, self.jpeg, self.asked = 0, None, 0.0
        self.count = None          # (instant, vsync) of the last measurement of the pace
        self.rate = 0.0
        threading.Thread(target=self._run, daemon=True).start()
        threading.Thread(target=self._measure, daemon=True).start()

    @property
    def raw(self):
        for path in (self.boot, self.path):        # the first at switch-on, as long as it exists (see Boot)
            try:
                with open(path, "rb") as f:
                    data = f.read(FRAME)
            except OSError:
                continue
            if len(data) == FRAME:
                return Image.frombytes("RGB", (W, H), data, "raw", "BGR;16").tobytes("raw", "BGRX")
        return None

    def _run(self):
        last, due = None, now()
        while True:
            with self.cond:
                self.cond.wait_for(lambda: now() - self.asked < self.IDLE)
            due += self.period
            if due < now() - self.period:      # fallen behind (busy machine): start again from now
                due = now()
            data = self.raw
            crc = zlib.crc32(data) if data else last
            if crc != last:
                last = crc
                buf = io.BytesIO()
                Image.frombytes("RGB", (W, H), data, "raw", "BGRX").save(buf, "JPEG", quality=85)
                with self.cond:
                    self.seq, self.jpeg = self.seq + 1, buf.getvalue()
                    self.cond.notify_all()
            sleep_until(due)

    def wait(self, seq, timeout=5.0):
        with self.cond:
            self.asked = now() + timeout
            self.cond.notify_all()
            self.cond.wait_for(lambda: self.seq != seq and self.jpeg is not None, timeout)
            return self.seq, self.jpeg

    def _measure(self):
        """Frames per second drawn by the firmware, from the vsync counter."""
        old = None
        while True:
            try:
                with open(self.info, "rb") as f:
                    magic, n = struct.unpack("<4sI", f.read(8))
            except (OSError, struct.error):
                magic, n = b"", 0
            t = now()
            if magic == b"RXF1" and old and n >= old[1]:
                self.rate = round((n - old[1]) / (t - old[0]), 1)
            else:
                self.rate = 0.0
            old = (t, n) if magic == b"RXF1" else None
            time.sleep(1)

    def fps(self):
        return self.rate


AUDIO_BYTES_PER_SEC = 44100 * 2 * 2     # S16LE stereo


class AudioTap:
    """Watches an audio capture file (rx3-master.raw / rx3-cue.raw): how much it grows in a second tells whether the firmware's audio
    thread keeps up with real time."""

    def __init__(self, path):
        self.path, self.samples = path, []
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        last = None
        while True:
            try:
                size = os.path.getsize(self.path)
            except OSError:
                size = None
            t = now()
            grew = 0 if size is None or last is None or size < last else size - last
            last = size
            self.samples = [(c, g) for c, g in self.samples if t - c < 2.0] + [(t, grew)]
            time.sleep(0.25)

    def realtime(self):
        """Speed of the audio against real time (1.0 = perfect, 0 = still)."""
        s = self.samples
        if len(s) < 2:
            return 0.0
        span = s[-1][0] - s[0][0]
        return round(sum(g for _, g in s[1:]) / span / AUDIO_BYTES_PER_SEC, 2) if span > 0 else 0.0

    def stream(self, out):
        """Writes the audio to `out` as the firmware makes it, starting from now."""
        pos = None
        while True:
            try:
                size = os.path.getsize(self.path)
            except OSError:
                pos = None
                time.sleep(0.2)
                continue
            if pos is None:
                pos = size - size % 4              # starts live, not from the beginning
            elif size < pos:
                pos = 0                            # file truncated at 32 MB: starts over
            if size - pos >= 1024:
                with open(self.path, "rb") as f:
                    f.seek(pos)
                    d = f.read(min(size - pos, AUDIO_BYTES_PER_SEC // 10))
                d = d[:len(d) - len(d) % 4]
                pos += len(d)
                out.write(d)
                out.flush()
            else:
                time.sleep(0.01)


def read_leds(path, hidden=lambda: False):
    """The panel's lamps, published by the shim in /tmp/rx3-leds (format RXL1): a 16-byte header, then for each id (64) and deck (2) 8
    bytes: present, state (1 on, 2 blinking, 3 follows another lamp), brightness (0 full, 1 dimmed), R, G, B, half the blinking period in
    ms (LE; for state 3: id and channel of the lamp to follow, resolved here: readers only see states 0, 1 and 2); at the end the levels
    of the 2 channels and of the master, left and right (int32, dB on the scale printed next to the VU meter)."""
    try:
        with open(path, "rb") as f:
            d = f.read(1056)
    except OSError:
        d = b""
    if len(d) < 1056 or d[:4] != b"RXL1" or hidden():
        return {"seq": 0, "leds": {}, "levels": None, "master": None}
    leds, follow = {}, []
    for i in range(64):
        for k in range(2):
            o = 16 + (i * 2 + k) * 8
            e = d[o:o + 8]
            if e[0]:
                leds[f"{i}.{k + 1}"] = [e[1], e[2], e[3], e[4], e[5], e[6] | e[7] << 8]
                if e[1] == 3:
                    follow.append((f"{i}.{k + 1}", f"{e[6]}.{max(e[7], 1)}"))
    lead = {k: list(v) for k, v in leds.items()}
    for k, ref in follow:
        v = lead.get(ref)
        leds[k][0], leds[k][5] = (v[0], v[5]) if v and v[0] in (1, 2) else (0, 0)
    lv = [None if v == -2147483648 else v for v in struct.unpack("<4i", d[1040:1056])]
    return {"seq": struct.unpack("<I", d[4:8])[0], "leds": leds, "levels": lv[:2], "master": lv[2:]}


def wait_leds(path, after, timeout=5.0, hidden=lambda: False):
    """Waits until the state of the lamps is different from number `after` (at most `timeout`)."""
    end = now() + timeout
    while True:
        try:
            with open(path, "rb") as f:
                seq = struct.unpack("<I", f.read(8)[4:8])[0]
        except (OSError, struct.error):
            seq = 0
        if hidden():                        # switching on: still all dark
            seq = 0
        if seq != after or now() >= end:
            return read_leds(path, hidden)
        time.sleep(0.004)


AUDIO_EXT = (".mp3", ".m4a", ".aac", ".wav", ".aif", ".aiff", ".flac")


def make_test_tracks(folder):
    """Two test tracks made here (nobody's music): kick on every beat, hi-hat on the offbeat, a steady 440 Hz note to check the pitch."""
    os.makedirs(folder, exist_ok=True)
    rate = 44100
    for bpm, name in ((120.0, "RX3 Test 120 BPM.wav"), (128.0, "RX3 Test 128 BPM.wav")):
        path = os.path.join(folder, name)
        if os.path.exists(path):
            continue
        beat = rate * 60.0 / bpm
        n = int(rate * 90)
        rnd = random.Random(int(bpm))
        pcm = array.array("h")
        two_pi = 2 * math.pi
        for i in range(n):
            b = i % beat                      # position within the beat (samples)
            t = b / rate
            v = 0.12 * math.sin(two_pi * 440.0 * i / rate)
            if t < 0.25:                      # kick: a sine wave going down 150 -> 50 Hz
                f = 50.0 + 100.0 * math.exp(-t * 30.0)
                v += 0.6 * math.exp(-t * 12.0) * math.sin(two_pi * f * t)
            hb = (b - beat / 2) / rate        # charleston a meta' battito
            if 0 <= hb < 0.03:
                v += 0.15 * (1 - hb / 0.03) * (rnd.random() * 2 - 1)
            s = int(max(-1.0, min(1.0, v)) * 30000)
            pcm.append(s)
            pcm.append(s)
        data = pcm.tobytes()
        hdr = (b"RIFF" + struct.pack("<I", 36 + len(data)) + b"WAVEfmt " +
               struct.pack("<IHHIIHH", 16, 1, 2, rate, rate * 4, 4, 16) +
               b"data" + struct.pack("<I", len(data)))
        with open(path + ".tmp", "wb") as f:
            f.write(hdr + data)
        os.replace(path + ".tmp", path)


def make_fat16_image(path, label="RX3 USB", size_mb=16):
    """An empty FAT16 image (sparse file): needed only because the firmware, when it mounts the drive, checks with blkid that /dev/sdX1 is a
    vfat volume. The real files are in the mount folder inside the chroot."""
    sectors, spc, reserved, nfats, root_entries = size_mb * 2048, 4, 1, 2, 512
    root_secs = root_entries * 32 // 512
    clusters = (sectors - reserved - root_secs) // spc
    fatsz = -(-((clusters + 2) * 2) // 512)
    bs = bytearray(512)
    bs[0:3], bs[3:11] = b"\xEB\x3C\x90", b"MSWIN4.1"
    struct.pack_into("<HBHBHHBHHHII", bs, 11, 512, spc, reserved, nfats, root_entries,
                     sectors if sectors < 65536 else 0, 0xF8, fatsz, 32, 64, 0,
                     sectors if sectors >= 65536 else 0)
    bs[36], bs[38] = 0x80, 0x29
    struct.pack_into("<I", bs, 39, 0x52583331)
    bs[43:54] = label.upper().ljust(11)[:11].encode()
    bs[54:62] = b"FAT16   "
    bs[510:512] = b"\x55\xAA"
    with open(path + ".tmp", "wb") as f:
        f.write(bs)
        for k in range(nfats):
            f.seek((reserved + k * fatsz) * 512)
            f.write(b"\xF8\xFF\xFF\xFF")
        f.seek((reserved + nfats * fatsz) * 512)
        f.write(bs[43:54] + bytes([0x08]) + bytes(20))      # "volume label" entry
        f.truncate(sectors * 512)
    os.replace(path + ".tmp", path)


def _own_root():
    """True as the system's root, False as the root of a user namespace (Linux without privileges)."""
    try:
        with open("/proc/self/uid_map") as f:
            return f.read().split() == ["0", "0", "4294967295"]
    except OSError:
        return True


OVERLAY = "" if _own_root() else ",userxattr"          # without privileges overlayfs keeps its notes elsewhere


class PcDrives:
    """The computer's USB drives on Windows. windows/pc-drives.ps1 sees them and attaches them: it runs on Windows and calls /api/pc/sync
    about once a second, says which drives there are and gets the list of those to attach (WSL cannot do it by itself). An attached drive
    appears here as /pc/<letter>; only UsbSave writes to it."""

    ROOT = "/pc"
    LOST = 6.0          # seconds of silence after which the helper is considered off

    def __init__(self, token):
        self.token, self.cond = token, threading.Condition()
        self.drives, self.wanted, self.errors = {}, set(), {}
        self.seen, self.changes = -1e9, 0

    def online(self):
        return now() - self.seen < self.LOST

    def sync(self, req):
        """One round of the helper: answers at once if there is something to attach or detach, otherwise after a second."""
        drives = {}
        for d in (req.get("drives") or [])[:26]:
            letter = str(d.get("letter", "")).upper()
            if len(letter) == 1 and "A" <= letter <= "Z":
                drives[letter] = {"key": letter, "letter": letter, "label": str(d.get("label") or "")[:64], "fs": str(d.get("fs") or "")[:16],
                                  "size": int(d.get("size") or 0), "free": int(d.get("free") or 0),
                                  "serial": "".join(c for c in str(d.get("serial") or "") if c.isalnum())[:32]}
        mounted = {str(m).upper() for m in req.get("mounted") or []}
        with self.cond:
            self.errors = {str(k).upper(): str(v)[:200] for k, v in (req.get("errors") or {}).items()}
            if drives != self.drives:
                self.drives, self.changes = drives, self.changes + 1
            self.seen = now()
            self.cond.notify_all()
            self.cond.wait_for(lambda: (self.wanted & set(self.drives)) != mounted, 1.0)
            self.seen = now()
            return {"mount": sorted((self.wanted & set(self.drives)) - mounted), "unmount": sorted(mounted - self.wanted)}

    def mount(self, letter, timeout=15.0):
        """Asks for the drive and waits for it. Gives back its folder."""
        path = os.path.join(self.ROOT, letter.lower())
        with self.cond:
            if letter not in self.drives:
                raise OSError("the drive is no longer there")
            self.errors.pop(letter, None)
            self.wanted.add(letter)
            self.cond.notify_all()
        end = now() + timeout
        while now() < end:
            if os.path.ismount(path):
                return path, path
            if self.errors.get(letter):
                break
            time.sleep(0.05)
        self.release(letter)
        raise OSError(self.errors.get(letter) or "the computer did not hand over the drive in time")

    def release(self, letter):
        with self.cond:
            self.wanted.discard(letter)
            self.cond.notify_all()

    def list(self):
        with self.cond:
            return [dict(d) for _, d in sorted(self.drives.items())] if self.online() else []


class LocalDrives:
    """Linux and macOS: the system has already mounted the drives, each in a folder of its own inside one of `places`.

    On Linux they are told apart by looking at the mounts. On macOS the engine is a virtual machine and the places are shared
    folders: what is in them is written by the app in `listing`, a JSON file with [{"path", "label", "fs", "size", "free", "serial"}].
    overlayfs refuses file systems that ignore case (FAT, exFAT, NTFS): for those the firmware is given a view through bindfs."""

    NO_OVERLAY, VIEWS = ("vfat", "msdos", "exfat", "ntfs3", "ntfs", "hfsplus", "hfs"), "/run/rx3-views"

    def __init__(self, places, listing=None, disks="/dev/disk/by-uuid"):
        self.token, self.places, self.listing, self.disks = "", places, listing, disks
        self.drives, self.changes, self.lock = {}, 0, threading.Lock()
        threading.Thread(target=self._watch, daemon=True).start()

    def online(self):
        return True

    def _watch(self):
        while True:
            try:
                found = self._listed() if self.listing else self._mounted()
            except (OSError, ValueError, KeyError, TypeError):
                found = None                # half-written listing, or a drive that goes away while it is being read
            if found is not None:
                with self.lock:
                    if found != self.drives:
                        self.drives, self.changes = found, self.changes + 1
            time.sleep(1)

    def _listed(self):
        out = {}
        with open(self.listing, encoding="utf-8") as f:
            for d in json.load(f)[:64]:
                name = os.path.basename(str(d["path"]))
                path = os.path.join(self.places[0], name)
                if name and os.path.isdir(path):
                    out[name] = {"key": name, "letter": "", "label": str(d.get("label") or name)[:64], "fs": str(d.get("fs") or "")[:16], "size": int(d.get("size") or 0),
                                 "free": int(d.get("free") or 0), "serial": "".join(c for c in str(d.get("serial") or "") if c.isalnum())[:36], "path": path, "type": "virtiofs"}
        return out

    def _mounted(self):
        ids = {}
        try:
            for uuid in os.listdir(self.disks):
                ids[os.path.basename(os.readlink(os.path.join(self.disks, uuid)))] = "".join(c for c in uuid if c.isalnum())[:36]
        except OSError:
            pass
        out = {}
        with open("/proc/self/mountinfo") as f:
            for line in f:
                left, right = line.split(" - ", 1)
                path = re.sub(r"\\([0-7]{3})", lambda m: chr(int(m[1], 8)), left.split()[4]).encode("latin-1", "replace").decode("utf-8", "replace")
                kind, device = right.split()[:2]
                if os.path.dirname(path) not in self.places or not device.startswith("/dev/"):
                    continue
                name, room = os.path.basename(path), os.statvfs(path)
                out[name] = {"key": name, "letter": "", "label": name[:64], "fs": {"vfat": "FAT32", "exfat": "exFAT", "fuseblk": "NTFS", "ntfs3": "NTFS"}.get(kind, kind), "size": room.f_blocks * room.f_frsize,
                             "free": 0, "serial": ids.get(os.path.basename(device), ""), "path": path, "type": kind}
        return out

    def mount(self, key):
        """(what the firmware reads, where the changes are written)"""
        with self.lock:
            drive = self.drives.get(key)
        if drive is None:
            raise OSError("the drive is no longer there")
        if drive["type"] not in self.NO_OVERLAY:
            return drive["path"], drive["path"]
        view = os.path.join(self.VIEWS, hashlib.sha1(key.encode()).hexdigest()[:12])
        self._drop(view)
        os.makedirs(view, exist_ok=True)
        r = subprocess.run(["bindfs", "-o", "ro", "--no-allow-other", drive["path"], view], stdin=subprocess.DEVNULL, capture_output=True, text=True)
        if r.returncode:
            raise OSError("the computer did not hand over the drive in time")
        return view, drive["path"]

    @staticmethod
    def _drop(view):
        while os.path.ismount(view):
            if subprocess.run(["umount", view], capture_output=True).returncode and subprocess.run(["umount", "-l", view], capture_output=True).returncode:
                break

    def release(self, key):
        self._drop(os.path.join(self.VIEWS, hashlib.sha1(key.encode()).hexdigest()[:12]))

    def list(self):
        with self.lock:
            return [{k: v for k, v in d.items() if k not in ("path", "type")} for _, d in sorted(self.drives.items())]


class Settings:
    """Options of the UTILITY menu that the emulator offers outside it too. HOT CUE COLOR is off in a new console: every hot cue saved is
    green. The first time it is turned on (one colour for each pad), then the person decides: the firmware remembers it."""

    def __init__(self, chroot, control):
        self.control, self.lock = control, threading.Lock()
        self.dump = os.path.join(chroot, "tmp/rx3-query.txt")
        self.mark = os.path.join(chroot, "etc/rx3-emu-hotcue")
        self.keep_w = os.path.join(chroot, "etc/rx3-emu-wave")          # present = each drive keeps its own waveform colour
        self.keep_q = os.path.join(chroot, "etc/rx3-emu-quantize")      # present = at the start QUANTIZE stays as the firmware sets it

    def read(self):
        with self.lock:
            try:
                before = os.stat(self.dump).st_mtime_ns
            except OSError:
                before = None
            out = None
            if self.control.key(0xFFFF, 0):
                end = now() + 0.5
                while now() < end:
                    time.sleep(0.01)
                    try:
                        if os.stat(self.dump).st_mtime_ns == before:
                            continue
                        with open(self.dump, errors="replace") as f:
                            text = f.read()
                    except OSError:
                        continue
                    if "hotcuecolor=" in text and text.endswith("\n"):
                        out = text.split("hotcuecolor=", 1)[1][:1] == "1"
                        break
            return {"hotcue_color": out, "quantize_off": not os.path.exists(self.keep_q), "wave_3band": not os.path.exists(self.keep_w)}

    def set_hotcue(self, on):
        return self.control.key(0xFFFD, 0, 0, 1 if on else 0)

    def set_quantize_off(self, on):
        """With QUANTIZE on (as the firmware starts), hot cues pressed while playing wait for the beat. This chooses whether to turn it off at
        every start; if so, it is turned off now as well. The console's QUANTIZE button always works."""
        if on:
            if os.path.exists(self.keep_q):
                os.unlink(self.keep_q)
            return self.control.key(0xFFFC, 0, 0, 0)
        with open(self.keep_q, "w") as f:
            f.write("scelto dalla console\n")
        return True

    def set_wave(self, on):
        """The colour the waveform of inserted drives starts with: 3BAND, or the one chosen on the drive (usually BLUE). It can always be
        changed from the console's SHORTCUT."""
        if on:
            if os.path.exists(self.keep_w):
                os.unlink(self.keep_w)
        else:
            with open(self.keep_w, "w") as f:
                f.write("scelto dalla console\n")
        return self.control.key(0xFFFB, 0, 0, 4 if on else 0)

    def at_start(self):
        self.control.key(0xFFFB, 0, 0, 0 if os.path.exists(self.keep_w) else 4)
        if not os.path.exists(self.keep_q):
            self.control.key(0xFFFC, 0, 0, 0)

    def first_time(self):
        if not os.path.exists(self.mark) and self.set_hotcue(True):
            with open(self.mark, "w") as f:
                f.write("turned on the first time\n")


class Restarted(Exception):
    """The console started again while a drive was being inserted."""


def broken_file(path, size):
    """Why a file written by the firmware cannot be taken to the drive (left halfway: the console was switched off while writing it), or
    None if it is whole. rekordbox's databases and the recordings say themselves how long they are."""
    ext = os.path.splitext(path)[1].lower()
    with open(path, "rb") as f:
        head = f.read(12)
    if size == 0:
        return "empty"
    if head[:4] == b"PMAI" or (ext in (".ext", ".2ex") and "USBANLZ" in path):
        return None if head[:4] == b"PMAI" and len(head) == 12 and int.from_bytes(head[8:12], "big") == size else "incomplete track analysis"
    if ext == ".pdb":
        page = int.from_bytes(head[4:8], "little")
        return None if page in (4096, 8192, 16384) and size % page == 0 else "incomplete database"
    if ext == ".wav":
        return None if head[:4] == b"RIFF" and abs(int.from_bytes(head[4:8], "little") + 8 - size) <= 8 else "incomplete recording"
    return None


class UsbSave:
    """Takes to the real drive (or to the computer's folder) what the firmware has written: hot cues, memory cues, history, settings,
    recordings. The firmware writes into the layer, without waiting for anyone; here each finished file, still for at least QUIET seconds
    and whole, is taken, the original is put aside and replaced in one go (written next to it, read back, then renamed): if the drive is
    pulled out halfway, the original stays on it and the file keeps waiting in the layer.

    `book` says which files have already arrived: {path: {"fw": [size, date] in the layer, "pc": on the drive, "mine": made by us}}.
    A file that the firmware deletes is not deleted from the drive, unless the firmware made it during this insertion."""

    QUIET, TMP, BIG, STEP, KEEP = 1.0, ".rx3-tmp", 32 << 20, 8 << 20, 10

    def __init__(self, layer, target, copies, sign, only=None):
        self.top, self.note = os.path.join(layer, "written"), os.path.join(layer, "saved.json")
        self.target, self.copies, self.sign, self.only = target, copies, sign, only
        self.book, self.quiet, self.error, self.left, self.copy = {}, {}, "", 0, None

    @staticmethod
    def _id(st):
        return [st.st_size, st.st_mtime_ns // 1000]

    @staticmethod
    def near(a, b):
        """Same size and same date; FAT drives round the date to 2 seconds."""
        return bool(a and b) and a[0] == b[0] and abs(a[1] - b[1]) <= 2_000_000

    @classmethod
    def same_sign(cls, a, b):
        return len(a) == len(b) and all(x[0] == y[0] and x[1] == y[1] and abs(x[2] - y[2]) <= 2 for x, y in zip(a, b))

    def load(self):
        """Reads the notes left in the layer. False if there are none, or if rekordbox has written the drive again in the meantime."""
        try:
            with open(self.note) as f:
                old = json.load(f)
            old = {"sign": old} if isinstance(old, list) else old          # older versions kept only the signature
            if not self.same_sign(old["sign"], self.sign()):
                return False
            self.book = old.get("book") or {}
            return True
        except (OSError, ValueError, KeyError, IndexError, TypeError):
            return False

    def store(self):
        with open(self.note + ".tmp", "w") as f:
            json.dump({"sign": self.known, "book": self.book}, f)
        os.replace(self.note + ".tmp", self.note)

    def begin(self):
        """Before the layer is attached: away with the files left halfway, the originals are used again. Not the interrupted recordings: they
        stay, the firmware deals with them as on the real console."""
        self.known = self.sign()
        for rel, path, st in self._waiting():
            why = broken_file(path, st.st_size)
            if why and not rel.lower().endswith(".wav"):
                print(f"{rel}: {why}, starting again from the original", flush=True)
                os.unlink(path)
        self.store()

    def _files(self):
        for base, dirs, files in os.walk(self.top):
            for f in files:
                path = os.path.join(base, f)
                rel = os.path.relpath(path, self.top)
                try:
                    st = os.lstat(path)
                except OSError:
                    continue
                if stat.S_ISREG(st.st_mode) and not f.endswith(self.TMP) and not (self.only and rel.split(os.sep)[0] != self.only):
                    yield rel, path, st

    def pending(self):
        return bool(self._waiting())

    def _waiting(self):
        out = [(r, p, st) for r, p, st in self._files() if self.book.get(r, {}).get("fw") != self._id(st)]
        # the databases after the files they refer to, the recordings last
        return sorted(out, key=lambda x: (x[2].st_size > self.BIG, x[0].lower().endswith(".pdb"), x[2].st_size))

    def step(self, final=False, stop=lambda: False):
        """One round. final: does not wait for the files to be still (the firmware has already finished). Gives back how many are left."""
        waiting, t, wrote = self._waiting(), now(), False
        seen = {r for r, _, _ in self._files()}
        gone = [r for r, b in self.book.items() if b.get("mine") and r not in seen]
        self.quiet = {r: self.quiet[r] if self.quiet.get(r, (None,))[0] == self._id(st) else (self._id(st), t) for r, _, st in waiting}
        ready = [w for w in waiting if final or t - self.quiet[w[0]][1] >= self.QUIET]
        self.left = len(waiting)
        if not ready and not gone:
            if not waiting:
                self.error = ""
            return self.left
        try:
            sign = self.sign()
            if self.known and not sign:
                raise OSError("it does not answer")
            if not self.same_sign(self.known, sign):
                raise OSError("rekordbox changed it while it was inserted: nothing is written, to keep it safe. Eject it and insert it again")
            bad = ""
            for rel, path, st in ready:
                if stop():
                    break
                why = broken_file(path, st.st_size)
                if why:
                    bad = f"{rel}: {why}"
                elif self._carry(rel, path, st, stop):
                    self.left -= 1
                    wrote = True
            for rel in gone:
                where = os.path.join(self.target, rel)
                if os.path.isfile(where) and self.near(self._id(os.stat(where)), self.book[rel]["pc"]):
                    os.unlink(where)
                del self.book[rel]
                wrote = True
            self.error = bad if final else ""
        except OSError as e:
            self.error = {errno.ENOSPC: "it is full", errno.EROFS: "it is write-protected", errno.EACCES: "a program on the computer is using it"
                          }.get(e.errno, e.strerror or str(e))
        finally:
            if wrote:
                sign = self.sign()
                if len(sign) >= len(self.known):         # otherwise it has just been removed: the previous signature holds
                    self.known = sign
                self.store()
        return self.left

    def _carry(self, rel, path, st, stop):
        """One file: False if it changed in the meantime or if we are stopping."""
        where, tmp = os.path.join(self.target, rel), os.path.join(self.target, rel + self.TMP)
        there = os.path.isfile(where)
        if not (there and os.path.getsize(where) == st.st_size and self._same(path, where)):
            os.makedirs(os.path.dirname(where), exist_ok=True)
            if there:
                self._put_aside(rel, where)
            try:
                with open(path, "rb") as a, open(tmp, "wb") as b:
                    while True:
                        d = a.read(1 << 20)
                        if not d:
                            break
                        if stop():
                            raise InterruptedError
                        b.write(d)
                        if not b.tell() % self.STEP:         # a little at a time: otherwise it stays in memory, and the last fsync cannot be interrupted
                            b.flush()
                            os.fsync(b.fileno())
                    b.flush()
                    os.fsync(b.fileno())
                    os.posix_fadvise(b.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)       # read back from the drive, not from memory
                if self._id(os.stat(path)) != self._id(st):
                    raise InterruptedError
                if os.path.getsize(tmp) != st.st_size or st.st_size <= self.BIG and not self._same(path, tmp):
                    raise OSError(f"{rel}: reads back different from what was written")
                os.replace(tmp, where)
            except InterruptedError:
                os.unlink(tmp)
                return False
            except OSError:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
                raise
            print(f"saved to the drive: {rel}", flush=True)
        self.book[rel] = {"fw": self._id(st), "pc": self._id(os.stat(where)), "mine": self.book.get(rel, {}).get("mine", not there)}
        return True

    @staticmethod
    def _same(a, b):
        with open(a, "rb") as x, open(b, "rb") as y:
            while True:
                d = x.read(1 << 20)
                if d != y.read(1 << 20):
                    return False
                if not d:
                    return True

    def _put_aside(self, rel, where):
        """The original, as it was when the drive was inserted: one folder for each insertion, the last KEEP are kept."""
        if self.copy is None:
            self.copy = os.path.join(self.copies, time.strftime("%Y-%m-%d %H.%M.%S", time.gmtime(time.time() + 60 * int(os.environ.get("RX3_UTC_MINUTES") or 0))))
            os.makedirs(self.copy, exist_ok=True)
            old = sorted(d for d in os.listdir(self.copies) if re.fullmatch(r"\d{4}-\d\d-\d\d \d\d\.\d\d\.\d\d", d))
            for d in old[:-self.KEEP]:
                shutil.rmtree(os.path.join(self.copies, d), ignore_errors=True)
        to = os.path.join(self.copy, rel)
        if not os.path.exists(to):
            os.makedirs(os.path.dirname(to), exist_ok=True)
            shutil.copy2(where, to + self.TMP)
            os.replace(to + self.TMP, to)


class UsbStick:
    """One of the console's USB ports. What goes into it is a folder of the user's (USB1, USB2: the tracks are copied into the chroot,
    because the firmware ignores symbolic links) or a real USB drive of the computer, which is seen whole and at once, without copying
    anything. Over it there is always a layer (overlayfs) that collects what the firmware writes (hot cues, history, settings,
    recordings); from there UsbSave takes it to the drive or the folder, as the real console does.
    Insertion and ejection are announced to the firmware with the udev fifos, as on the console.

    Inserting, ejecting and clearing (`reset`, at every start of the player) happen one at a time (`lock`); if the console starts again
    during an insertion, `cut` interrupts it at once and the drive waits (`again`) for the console to be ready."""

    def __init__(self, chroot, slot, src, tracks, pc, layers, copies):
        self.chroot, self.slot, self.src, self.tracks = chroot, slot, src, tracks
        self.pc, self.layers, self.copies, self.save = pc, layers, copies, None
        self.dev = "sda1" if slot == 1 else "sdb1"
        self.guest = f"/media/usb{slot}/{self.dev}"
        self.dst = chroot + self.guest
        self.ctn = Fifo(os.path.join(chroot, f"proc/udev_usbctn{slot}"))
        self.mnt = Fifo(os.path.join(chroot, f"proc/udev_usb{slot}"))
        self.source, self.name, self.again, self.again_name = None, "", None, ""
        self.drop = False                   # asked to eject while the insertion is still waiting for the console
        self.lock, self.cut = threading.RLock(), threading.Event()
        self.program = None                 # Autoexec: starts what the drive carries for the console
        self.inserted, self.busy, self.count, self.state, self.using_tests = False, False, 0, "ejected", False

    def info(self):
        if self.again and not (self.inserted or self.busy):      # console starting: the drive is in the port, the firmware does not see it yet
            return {"slot": self.slot, "inserted": False, "busy": True, "tracks": self.count, "state": "waiting for the console…",
                    "test_tracks": self.using_tests, "source": self.again, "name": self.again_name, "unsaved": 0, "save_error": ""}
        return {"slot": self.slot, "inserted": self.inserted, "busy": self.busy, "tracks": self.count, "state": self.state,
                "test_tracks": self.using_tests, "source": self.source, "name": self.name,
                "unsaved": self.save.left if self.save else 0, "save_error": self.save.error if self.save else ""}

    def _set_mount(self, present):
        mounts = os.path.join(self.chroot, "proc/mounts")
        try:
            with open(mounts) as f:
                lines = [l for l in f.read().splitlines() if f"/media/usb{self.slot}/" not in l]
        except OSError:
            lines = []
        if present:
            lines.append(f"/dev/{self.dev} {self.guest} vfat rw,relatime,iocharset=utf8 0 0")
        with open(mounts + ".tmp", "w") as f:
            f.write("\n".join(lines) + "\n")
        os.replace(mounts + ".tmp", mounts)

    def _sources(self):
        """Pairs (source file, relative path on the drive)."""
        out = []
        for base, dirs, files in os.walk(self.src):
            dirs.sort()
            rel = os.path.relpath(base, self.src)
            whole = rel.split(os.sep)[0] in ("PIONEER", *MOD_FOLDERS)      # what rekordbox exports and what a mod keeps: everything
            for f in sorted(files):
                if whole or f.lower().endswith(AUDIO_EXT) or rel == "." and f == Autoexec.NAME:
                    out.append((os.path.join(base, f), os.path.normpath(os.path.join(rel, f))))
        return out

    def _copy_folder(self):
        files = self._sources() if os.path.isdir(self.src) else []
        self.using_tests = not any(r.lower().endswith(AUDIO_EXT) for _, r in files)
        if self.using_tests:
            make_test_tracks(self.tracks)
            files = [(p, r) for p, r in files if r == Autoexec.NAME or r.split(os.sep)[0] in MOD_FOLDERS]
            files += [(os.path.join(self.tracks, f), f) for f in sorted(os.listdir(self.tracks)) if f.lower().endswith(AUDIO_EXT)]
        layer = os.path.join(self.layers, f"folder{self.slot}")
        wanted = set()
        for sp, rel in files:      # copies only what is new or has changed
            self._go_on()
            dp = os.path.join(self.dst, rel)
            wanted.add(dp)
            os.makedirs(os.path.dirname(dp), exist_ok=True)
            st = os.stat(sp)
            if not (os.path.exists(dp) and os.path.getsize(dp) == st.st_size
                    and abs(os.path.getmtime(dp) - st.st_mtime) < 2):
                shutil.copy2(sp, dp)
        for base, dirs, fs in os.walk(self.dst, topdown=False):   # away with what is no longer there
            for f in fs:
                p = os.path.join(base, f)
                if p not in wanted:
                    os.unlink(p)
            if base != self.dst and not os.listdir(base):
                os.rmdir(base)
        self.count = sum(1 for _, r in files if r.lower().endswith(AUDIO_EXT))
        # with the test tracks there is no drive to take them to: only the recordings are saved
        self._cover(self.dst, layer, self.src if os.path.isdir(self.src) else None, f"folder USB{self.slot}", "PIONEER REC" if self.using_tests else None)

    def _cover(self, lower, layer, target, name, only=None):
        """Mounts `lower` on the port with the layer `layer` over it; `target` is where to take what the firmware writes."""
        sign = (lambda: self._signature(target)) if target and not only else lambda: [["test", 0, 0]]
        save = UsbSave(layer, target, os.path.join(self.copies, name), sign, only)
        if not save.load() and os.path.isdir(layer):       # rekordbox has exported again: the old layer would cover the new database
            shutil.rmtree(layer + ".before", ignore_errors=True)
            os.rename(layer, layer + ".before")
        for d in ("written", "work"):
            os.makedirs(os.path.join(layer, d), exist_ok=True)
        save.begin()
        r = subprocess.run(["mount", "-t", "overlay", "overlay", "-o",
                            f"lowerdir={lower},upperdir={layer}/written,workdir={layer}/work" + OVERLAY, self.dst],
                           capture_output=True, text=True)
        if r.returncode:
            raise OSError(f"{name}: not attached: {r.stderr.strip()}")
        self.save = save if target else None

    @staticmethod
    def _signature(root):
        """Cambia quando rekordbox riscrive l'unita': data e grandezza dei suoi archivi."""
        out = []
        for f in ("export.pdb", "exportExt.pdb", "exportLibrary.db"):
            try:
                st = os.stat(os.path.join(root, "PIONEER", "rekordbox", f))
                out.append([f, st.st_size, int(st.st_mtime)])
            except OSError:
                pass
        return out

    def _mount_drive(self, key):
        drive = next((d for d in self.pc.list() if d["key"] == key), None)
        if drive is None:
            raise OSError("the drive is no longer there")
        lower, target = self.pc.mount(key)
        serial = drive["serial"] or "no-serial-" + "".join(c for c in key if c.isalnum())
        label = "".join(c for c in drive["label"] if c.isalnum() or c in " -_").strip()
        try:
            self._cover(lower, os.path.join(self.layers, serial), target, f"{label} {serial}".strip())
        except OSError:
            self.pc.release(key)
            raise
        self.using_tests, self.count = False, 0
        threading.Thread(target=self._count_tracks, args=(lower,), daemon=True).start()

    def _count_tracks(self, root):
        """Counts the tracks without making anyone wait; on a large disk it stops after 20 seconds."""
        source, end, n = self.source, now() + 20, 0
        for _, dirs, files in os.walk(root):
            dirs[:] = [d for d in dirs if d not in ("PIONEER", "$RECYCLE.BIN", "System Volume Information")]
            n += sum(1 for f in files if f.lower().endswith(AUDIO_EXT) and not f.startswith("._"))
            if self.source != source or now() > end:
                break
            self.count = n

    def keep(self, final=False, stop=lambda: False):
        """Takes to the drive what the firmware has written so far. UsbWorker calls it every second."""
        with self.lock:
            if self.inserted and self.save:
                self.save.step(final, lambda: self.cut.is_set() or stop())

    def _unmount(self):
        save, self.save = self.save, None
        while os.path.ismount(self.dst):
            clean = not subprocess.run(["umount", self.dst], capture_output=True).returncode
            if not clean and subprocess.run(["umount", "-l", self.dst], capture_output=True).returncode:
                break
            if clean and save and not save.only and not save.pending():
                layer = os.path.dirname(save.top)            # everything is on the drive: next time it starts from there
                for d in ("written", "work"):
                    shutil.rmtree(os.path.join(layer, d), ignore_errors=True)
                save.book = {}
                save.store()
        if self.source and self.source.startswith("pc:"):
            self.pc.release(self.source[3:])

    def _go_on(self, seconds=0):
        """Waits, but gives up if the console starts again in the meantime."""
        if self.cut.wait(seconds):
            raise Restarted

    def insert(self, source="folder", unless=lambda: False):
        """False if `unless` became true in the meantime (the console is starting again): it will be tried later."""
        with self.lock:
            if unless():
                return False
            self._insert(source)
            return True

    def _insert(self, source):
        if self.inserted:
            self.eject()
        self.busy, self.source = True, source
        try:
            os.makedirs(self.dst, exist_ok=True)
            self._unmount()
            if source.startswith("pc:"):
                drive = next((d for d in self.pc.list() if d["key"] == source[3:]), {"letter": "", "label": source[3:]})
                self.name = drive["label"] if not drive["letter"] else f"{drive['label']} ({drive['letter']}:)" if drive["label"] else drive["letter"] + ":"
                self.state = f"attaching {self.name}…"
                self._mount_drive(source[3:])
            else:
                self.name, self.state = f"Folder USB{self.slot}", "copying the tracks…"
                self._copy_folder()
            dev = os.path.join(self.chroot, "dev", self.dev)
            if not os.path.exists(dev):
                make_fat16_image(dev, f"RX3 USB{self.slot}")
            self.state = "reading it…"
            self._go_on()
            self._set_mount(True)
            self.ctn.write(b"connect")
            self._go_on(1.5)
            self.mnt.write(f"mount {self.guest}".encode())
            self.inserted, self.state = True, "inserted"
            if self.program and self.program.on(self.dst):          # a mod: the player starts again with it
                self.state = "starting the mod…"
                self.program.run(self.dst, self.guest, self.cut)
                self.state = "inserted"
        except Restarted:                  # `reset` waits outside: it detaches everything, then the drive is put in again from the beginning
            self.again, self.again_name = source, self.name
        except OSError:
            self.source, self.name = None, ""
            raise
        finally:
            self.busy = False

    def eject(self, gone=False):
        """gone: the drive has already been removed from the computer."""
        with self.lock:
            self._eject(gone)

    def _eject(self, gone):
        self.busy, self.state, self.again = True, "ejecting…", None
        lost, why = 0, ""
        try:
            if self.inserted:
                self.mnt.write(f"umount {self.guest}".encode())
                self.cut.wait(0.2 if gone else 1.0)        # if the console is starting again there is nobody left to tell
                self.ctn.write(b"disconnect")
                self.cut.wait(0.5)
                if self.save and not gone:
                    self.state = "saving to the drive…"
                    self.save.step(final=True, stop=self.cut.is_set)
                lost, why = (self.save.left, self.save.error) if self.save else (0, "")
                if lost:
                    print(f"USB{self.slot}: {lost} files not saved to the drive ({why or 'unplugged'}): kept for later", flush=True)
            self._set_mount(False)
            self._unmount()
        finally:
            self.busy = False
        self.inserted, self.source, self.name = False, None, ""
        self.state = "unplugged" if gone else "ejected"
        if lost and not self.cut.is_set():
            self.state = "error: unplugged before everything was saved. Insert it again to finish" if gone else f"error: not everything was saved: {why}"

    def reset(self):
        """The player starts again: for it no drive is inserted. The one that was there is given back as soon as it is ready."""
        self.cut.set()
        with self.lock:
            self.cut.clear()
            self._reset()

    def _reset(self):
        if self.inserted:
            self.again, self.again_name = self.source, self.name
        for f in (self.ctn, self.mnt):
            f.reset()
        try:
            self._set_mount(False)
        except OSError:
            pass
        self._unmount()
        self.inserted, self.state, self.source, self.name = False, "ejected", None, ""


class UsbWorker:
    """Carries out insertions and ejections one at a time, in order, and notices the drives removed from the computer."""

    WAIT = 60.0          # seconds: after that it is tried anyway (the reason is in the log)

    def __init__(self, sticks, pc, memory=None):
        self.sticks, self.pc, self.q = sticks, pc, queue.Queue()
        self.memory, self.wanted, self.leaving = memory, None, ""       # what was in the ports the last time; "" / "saving" / "done"
        self.starting = lambda: False       # is the console on but not ready yet? (main says so)
        threading.Thread(target=self._run, daemon=True).start()
        threading.Thread(target=self._watch, daemon=True).start()
        self.closing = False                # everything is closing: a long copy is interrupted
        threading.Thread(target=self._keep, daemon=True).start()

    def _keep(self):
        while True:
            time.sleep(1)
            for s in self.sticks.values():
                try:
                    if s.inserted and not s.busy:
                        s.keep(stop=lambda: self.closing)
                except Exception as e:          # one odd file must not stop the other saves
                    print(f"USB{s.slot}: saving failed: {e!r}", flush=True)

    def submit(self, slot, action, source="folder"):
        if source.startswith("pc:") and any(s.source == source for n, s in self.sticks.items() if n != slot):
            raise ValueError("this drive is already in the other port")
        self.sticks[slot].busy, self.sticks[slot].state, self.sticks[slot].drop = True, "queued…", action != "insert"
        self.q.put((slot, action, source))

    def reinsert(self):
        """The player is ready again after a restart: the drives that were there go back in."""
        for slot, s in self.sticks.items():
            source, s.again = s.again, None
            if source and not s.inserted and not s.busy:
                s.source, s.name = source, s.again_name        # already in the port: it only waits for its turn
                self.submit(slot, "insert", source)

    def _run(self):
        while True:
            slot, action, source = self.q.get()
            stick = self.sticks[slot]
            try:
                if action == "insert":
                    end = now() + self.WAIT          # inserted while switching on: the firmware would not notice
                    while not stick.drop and not stick.insert(source, unless=lambda: self.starting() and now() < end):
                        stick.state = "waiting for the console…"
                        time.sleep(0.1)
                else:
                    stick.eject(gone=action == "gone")
                self._remember()
            except OSError as e:
                stick.busy, stick.state = False, f"error: {e}"
                print(f"USB{slot}: {e}", flush=True)

    def _remember(self):
        """Notes what is in the ports, to put it back the next time. Not while leaving: then everything is being ejected."""
        if not self.memory or self.leaving or self.wanted is None:
            return
        serials = {"pc:" + d["key"]: d["serial"] for d in self.pc.list()}
        ports = {str(n): [s.source, serials.get(s.source, "")] for n, s in self.sticks.items() if s.source and (s.inserted or s.again)}
        try:
            with open(self.memory + ".new", "w") as f:
                json.dump(ports, f)
            os.replace(self.memory + ".new", self.memory)
        except OSError:
            pass

    def put_back(self):
        """The console is ready for the first time: the drives of the last time go back into their ports. A drive of the computer only
        if it is that very one, not another with the same letter; it is given some time, the helper may still be starting."""
        if self.wanted is not None:
            return
        self.wanted = {}
        try:
            with open(self.memory or "") as f:
                self.wanted = {int(n): (str(v[0]), str(v[1])) for n, v in json.load(f).items() if int(n) in self.sticks}
        except (OSError, ValueError, AttributeError, IndexError, TypeError):
            pass

        def run():
            end = now() + 20
            while self.wanted and now() < end and not self.leaving:
                here = {"pc:" + d["key"]: d["serial"] for d in self.pc.list()}
                for n, (source, serial) in list(self.wanted.items()):
                    if self.sticks[n].inserted or self.sticks[n].busy:
                        del self.wanted[n]
                    elif source == "folder" or here.get(source) == serial:
                        del self.wanted[n]
                        self.submit(n, "insert", source)
                time.sleep(0.5)
        threading.Thread(target=run, daemon=True).start()

    def leave(self):
        """The emulator is about to be closed: everything is ejected, which is when the last changes are written. The programs that
        started it (windows/, linux/, macos/) ask for this, wait for "leaving" to become "done", then stop the engine."""
        if self.leaving:
            return
        self.leaving = "saving"

        def run():
            for n, s in self.sticks.items():
                if s.inserted or s.busy or s.again:
                    self.submit(n, "eject")
            end = now() + 180
            while now() < end and (not self.q.empty() or any(s.inserted or s.busy for s in self.sticks.values())):
                time.sleep(0.05)
            self.leaving = "done"
        threading.Thread(target=run, daemon=True).start()

    def _watch(self):
        while True:
            time.sleep(0.5)
            if not self.pc.online():
                continue
            here = {d["key"] for d in self.pc.list()}
            for slot, s in self.sticks.items():
                if s.inserted and not s.busy and s.source and s.source.startswith("pc:") and s.source[3:] not in here:
                    self.submit(slot, "gone")

    def drives(self):
        """Everything that can be inserted, for the USB window."""
        used = {s.source: n for n, s in self.sticks.items() if s.source}
        out = [dict(d, id="pc:" + d["key"], used=used.get("pc:" + d["key"])) for d in self.pc.list()]
        return {"helper": self.pc.online(), "drives": out, "changes": self.pc.changes}


BINFMT_DIR = "/run/rx3-binfmt"
HOST_DEVS = (("null", 1, 3), ("zero", 1, 5), ("full", 1, 7), ("random", 1, 8), ("urandom", 1, 9))


class ArmLoader:
    """The firmware's programs are for ARM: the kernel hands them to qemu according to a registration (binfmt_misc), a single one for the
    whole WSL machine, which others can delete: Ubuntu's systemd does, every time an Ubuntu distribution starts or stops, even by itself.
    What is already running goes on, but nothing starts any more: the console, once off, would not switch on again.
    Here it is tried whether an ARM program starts; if not, a registration of our own is added, and watched.
    On Linux it is the registration of the emulator's own user namespace."""
    NAME, QEMU = "rx3-arm", "/usr/libexec/qemu-binfmt/arm-binfmt-P"
    # without the F flag the interpreter is looked for inside the chroot (prepare puts it there): so the engine's disk is not kept busy
    RULE = (":" + NAME + r":M::\x7fELF\x01\x01\x01\x00\x00\x00\x00\x00\x00\x00\x00\x00\x02\x00\x28\x00"
            r":\xff\xff\xff\xff\xff\xff\xff\x00\xff\xff\xff\xff\xff\xff\xff\xff\xfe\xff\xff\xff:" + QEMU + ":OP")

    def __init__(self, chroot):
        self.chroot, self.lock, self.seen, self.mine, self.closing, self.failed = chroot, threading.Lock(), None, False, False, False

    def prepare(self):
        """The copy of qemu inside the chroot, where the kernel looks for it."""
        qemu, dst = shutil.which("qemu-arm-static"), self.chroot + self.QEMU
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        if qemu and not (os.path.exists(dst) and filecmp.cmp(qemu, dst, shallow=False)):     # two versions can have the same size
            shutil.copy2(qemu, dst + ".new")
            os.replace(dst + ".new", dst)
        if not os.path.exists(os.path.join(BINFMT_DIR, "register")):
            os.makedirs(BINFMT_DIR, exist_ok=True)
            subprocess.run(["mount", "-t", "binfmt_misc", "binfmt_misc", BINFMT_DIR], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    @staticmethod
    def _names():
        try:
            return frozenset(os.listdir(BINFMT_DIR))
        except OSError:
            return frozenset()

    @staticmethod
    def _write(name, text):
        try:
            with open(os.path.join(BINFMT_DIR, name), "w") as f:
                f.write(text)
        except OSError:
            pass

    def _works(self):
        try:
            return subprocess.run(["chroot", self.chroot, "/bin/busybox", "true"], stdin=subprocess.DEVNULL,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20).returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            return False

    def ensure(self):
        """True if ARM programs start. It costs something only when the list of registrations has changed."""
        with self.lock:
            names = self._names()
            if self.closing or names == self.seen:
                return not self.failed
            self.mine = self.mine or self.NAME in names
            if not self._works():
                if self.NAME in names:
                    self._write(self.NAME, "-1")
                self._write("register", self.RULE)
                self.mine = True
                if not self._works():
                    if not self.failed:
                        print("ARM programs do not start: qemu could not be registered (binfmt_misc)", flush=True)
                    self.failed, self.seen = True, None
                    return False
                print("qemu registered for ARM programs", flush=True)
            self.failed, self.seen = False, self._names()
            return True

    def watch(self):
        def run():
            while not self.closing:
                time.sleep(.3 if self.ensure() else 3)
        threading.Thread(target=run, daemon=True).start()

    def release(self):
        """On the way out ours is removed: the register belongs to everyone."""
        self.closing = True
        with self.lock:
            if self.mine and self.NAME in self._names():
                self._write(self.NAME, "-1")


class Boot:
    """The real console's start-up screen: the logo that the kernel draws and the bar that its program `progressbar` runs over it. They are
    the firmware's originals (engine/boot-screen.py takes them out), and that very program runs here. The bar lasts as long as the
    original start-up says, 10 seconds; behind it the player starts and reads the USB drives. As long as the file OUT exists the screen
    shows that (rx3rt.c) instead of the player's."""

    OUT, DIR = "tmp/rx3-boot.565", "opt/rx3-boot"
    WAIT = 60.0          # seconds after the bar: if the player is not ready its screen is shown anyway

    def __init__(self, chroot, command):
        self.chroot, self.out, self.command = chroot, os.path.join(chroot, self.OUT), command
        self.lock, self.gen, self.up, self.proc = threading.Lock(), 0, False, None
        self.end()

    def begin(self, finished):
        """Switching on: the logo at once, then the bar. `finished()` tells when the console underneath is ready (or stopped)."""
        self.end()
        folder = os.path.join(self.chroot, self.DIR)
        try:
            with open(os.path.join(folder, "boot.json")) as f:
                msec = int(json.load(f)["msec"])
            with self.lock:
                shutil.copyfile(os.path.join(folder, "logo.565"), self.out + ".new")
                os.replace(self.out + ".new", self.out)
                self.proc = subprocess.Popen(self.command("/lib/rx3-boot.so", f"/{self.DIR}/progressbar", str(msec)), stdout=subprocess.DEVNULL,
                                             stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, start_new_session=True)
                self.gen, self.up = self.gen + 1, True
                threading.Thread(target=self._until, args=(self.gen, self.proc, finished), daemon=True).start()
        except (OSError, ValueError, KeyError) as e:      # without it the console starts all the same
            print(f"no boot screen: {e}", flush=True)
            self.end()

    def _until(self, gen, bar, finished):
        bar.wait()
        end = now() + self.WAIT
        while gen == self.gen and now() < end and not finished():
            time.sleep(0.05)
        self.end(gen)

    def end(self, gen=None):
        """Away with the start-up screen: the player's is already underneath. With `gen`, only if it is still the same start."""
        with self.lock:
            if gen not in (None, self.gen):
                return
            self.gen, self.up = self.gen + 1, False
            if self.proc and self.proc.poll() is None:
                try:
                    os.killpg(self.proc.pid, signal.SIGKILL)
                except OSError:
                    pass
                self.proc.wait()
            self.proc = None
            try:
                os.unlink(self.out)
            except OSError:
                pass


class Player:
    """Starts, stops and watches the player in the chroot. The kernel runs the ARM programs with qemu through binfmt_misc (ArmLoader): all the
    threads run free, and the audio thread keeps up with real time."""

    def __init__(self, chroot, binary, log, fifos, on_start=(), on_stop=()):
        self.chroot, self.binary, self.log, self.fifos = chroot, binary, log, fifos
        self.on_start = list(on_start)      # to be called at every start, e.g. to clear the USB ports
        self.on_stop = list(on_stop)        # to be called when it is switched off
        self.on, self.switch = False, threading.RLock()     # the switch (switched off != quit by itself); one start at a time
        self.lock, self.proc, self.started = threading.Lock(), None, None
        self.log_lock, self.log_seen = threading.Lock(), [None, 0, {k: False for k in self.MARKS}]
        self.stopping, self.retries = False, 0
        self.program, self.handed = None, False      # Autoexec; the script of a USB drive is in charge of the player
        self.arm = ArmLoader(chroot)
        self.arm.prepare()
        if not self.arm.ensure():
            raise SystemExit("ARM programs do not start (binfmt_misc)")
        # RX3_GDB=port: the player starts with qemu-user's gdbstub on that port and waits for gdb
        # (the shim then removes QEMU_GDB from the environment, so that child processes do not inherit it).
        gdb = os.environ.get("RX3_GDB", "")
        gdb_env = f"QEMU_GDB={int(gdb)} " if gdb.isdigit() else ""
        if gdb_env:
            print(f"player waiting for gdb on port {int(gdb)}", flush=True)
        self._prepare_chroot()
        run = ["chroot", chroot]
        self.cmd = run + ["/bin/sh", "-c", f"cd /root/pdj && exec /usr/bin/env LD_PRELOAD=/lib/rx3shim.so HOME=/root {gdb_env}./{binary} -a"]
        self.boot = Boot(chroot, lambda shim, *args: run + ["/usr/bin/env", "LD_PRELOAD=" + shim, *args])

    def _prepare_chroot(self):
        # real devices
        for name, major, minor in HOST_DEVS:
            p = os.path.join(self.chroot, "dev", name)
            try:
                st = os.stat(p)
                if os.major(st.st_rdev) == major and os.minor(st.st_rdev) == minor and (st.st_mode & 0o170000) == 0o020000:
                    continue
                os.unlink(p)
            except FileNotFoundError:
                pass
            try:
                os.mknod(p, 0o020666, os.makedev(major, minor))
                os.chmod(p, 0o666)
            except PermissionError:         # inside a user namespace: the system's own is mounted there
                with open(p, "w"):
                    pass
                subprocess.run(["mount", "--bind", "/dev/" + name, p], check=True)

    AUTO_RETRIES = 3     # automatic restarts if the player dies within the first 60 s

    def watch(self):
        """Watching: under qemu the player sometimes crashes right after starting (rare). In that case it is started again, at most
        AUTO_RETRIES times, and the log of the crash is kept in <log>.crash."""
        def run():
            while True:
                time.sleep(1)
                with self.lock:
                    p, started = self.proc, self.started
                    dead = p is not None and p.poll() is not None and not self.stopping
                    dead = dead and self.on and not self.handed
                if dead and started and time.time() - started < 60 and self.retries < self.AUTO_RETRIES:
                    self.retries += 1
                    try:
                        shutil.copyfile(self.log, self.log + ".crash")
                    except OSError:
                        pass
                    print(f"the player stopped while starting (code {p.returncode}): "
                          f"automatic restart {self.retries}/{self.AUTO_RETRIES}", flush=True)
                    self.start(auto=True)
        threading.Thread(target=run, daemon=True).start()
        self.arm.watch()

    def start(self, auto=False):
        """Switches on (or on again). auto: the player quit by itself; it starts again at once, without the start-up screen."""
        with self.switch:
            with self.lock:
                if auto and not self.on:
                    return                  # switched off while it was being started again automatically
                self._stop()
                self.stopping, self.on, self.proc = False, True, None
                self.arm.ensure()
                if not auto:
                    self.retries = 0
                    self.boot.begin(self._settled)
            for f in self.fifos:            # here a USB drive halfway through its insertion may be waited for: without blocking status()
                f.reset()
            for cb in self.on_start:
                cb()
            self._launch()

    def _launch(self):
        with self.lock:
            if not self.on:
                return                      # everything is closing
            self._dark()
            self._contacts()
            logf = open(self.log, "wb")
            self.proc = subprocess.Popen(self.cmd, stdout=logf, stderr=subprocess.STDOUT,
                                         stdin=subprocess.DEVNULL, start_new_session=True)
            logf.close()
            self.started = time.time()
            print(f"player started (pid {self.proc.pid})", flush=True)

    def stop(self):
        """The switch to off, like cutting the power: black screen, lamps off. The USB drives stay in the ports."""
        with self.lock:
            self.stopping, self.on = True, False
            self.boot.end()
            self._stop()
            for cb in self.on_stop:
                cb()
            self._dark()

    def _settled(self):
        """Behind the start-up screen it is done: the player is ready, or has quit and will not be tried again."""
        with self.lock:
            if self.proc is None:
                return False                # not started yet: the log is that of the one before
            dead = self.proc.poll() is not None
        return self.retries >= self.AUTO_RETRIES if dead else self._log_flags()["control_ready"]

    def power(self, on):
        with self.switch:                       # two clicks in a row: one at a time, the second finds it already done
            if on != self.on:
                self.start() if on else self.stop()

    # ---- a USB drive with a program for the console (autoexec.py); all with self.lock held
    def hand_over(self):
        """From now on a script starts and stops the player. Returns the descriptor for the log of the players it will start."""
        self.handed = True
        try:
            os.unlink(self.log + ".next")
        except OSError:
            pass
        return os.open(self.log + ".next", os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o644)

    def lost(self):
        """The player has quit, or the script has stopped it. The picture stays on the screen, as on the console."""
        try:
            os.replace(self.log + ".next", self.log)
        except OSError:                         # not the script: the player quit by itself, and the next one writes in the same log
            try:
                shutil.copyfile(self.log, self.log + ".crash")
                os.truncate(self.log, 0)
            except OSError:
                pass
        if self.proc is not None:
            self.proc.poll()
        for f in self.fifos:
            f.reset()
        self._dark(screen=False)
        self._contacts()

    def adopt(self, proc):
        self.proc, self.started = proc, time.time()
        print(f"player started from the USB drive (pid {proc.pid})", flush=True)

    def ready(self):
        return self.proc is not None and self.proc.poll() is None and self._log_flags()["control_ready"]

    def taken_back(self):
        """The script has finished. If the player is still the one before, everything is as it was."""
        self.handed = not isinstance(self.proc, subprocess.Popen)
        try:
            os.unlink(self.log + ".next")
        except OSError:
            pass

    def _dark(self, screen=True):
        """Black screen and no lamps, sound or cover art: what would be left of the player that is gone."""
        if screen:
            try:
                with open(os.path.join(self.chroot, "dev/fb0"), "r+b") as f:
                    f.write(bytes(FRAME))
            except OSError:
                pass
        for name in ("rx3-master.raw", "rx3-cue.raw", "rx3-leds", "rx3-frame", "rx3-art1.jpg", "rx3-art2.jpg"):
            try:
                os.unlink(os.path.join(self.chroot, "tmp", name))
            except OSError:
                pass

    def _contacts(self):
        """The console's electrical contacts (/dev/gpiodrv, one byte each) all at rest, as when it is plugged in.
        On the real console each write stays on its contact; here it is a file and the write runs over the contacts next to it. Switched
        off within the first couple of seconds, the console left the "USB overload" at 0: at the next start the firmware reported it to a
        thread not yet running and waited for ever, every time."""
        try:
            with open(os.path.join(self.chroot, "dev/gpiodrv"), "wb") as f:
                f.write(bytes([1]) * 4096)
        except OSError as e:
            print(f"contacts not reset: {e}", flush=True)

    def _stop(self):
        if self.program:
            self.program.kill()
        if self.proc and self.proc.poll() is None:
            try:
                os.killpg(self.proc.pid, signal.SIGKILL)
            except OSError:
                pass
            self.proc.wait()
        self.handed = False
        if self.program:                        # what a USB drive had started was only in memory
            self.program.clear()

    def tail(self, nbytes=8192):
        try:
            with open(self.log, "rb") as f:
                f.seek(max(0, os.path.getsize(self.log) - nbytes))
                return f.read().decode("utf-8", "replace")
        except OSError:
            return ""

    def status(self):
        with self.lock:
            alive = bool(self.proc and self.proc.poll() is None)
            rc = None if alive or not self.proc else self.proc.returncode
        flags = self._log_flags()
        return {
            "power": self.on,
            "boot": self.boot.up,
            "alive": alive,
            "exit_code": rc,
            "uptime": round(time.time() - self.started) if self.started and alive else 0,
            "control_ready": alive and flags["control_ready"] and not self.boot.up,
            "directfb": flags["directfb"],
        }

    MARKS = {"control_ready": b"rx3 panel: ready", "directfb": b"FBDev/Mode: Switched"}

    def _log_flags(self):
        """What has already appeared in the log: only the new part is read."""
        with self.log_lock:
            if self.log_seen[0] != self.started:
                self.log_seen = [self.started, 0, {k: False for k in self.MARKS}]
            _, pos, flags = self.log_seen
            try:
                with open(self.log, "rb") as f:
                    f.seek(max(0, pos - 64))            # a message may lie across two readings
                    data = f.read(4 << 20)
                    self.log_seen[1] = f.tell()
            except OSError:
                data = b""
            for k, mark in self.MARKS.items():
                flags[k] = flags[k] or mark in data
            return dict(flags)


class PcSound:
    """The sound played directly by Windows, by windows/rx3-sound.cpp: much less delay than from the browser.
    The open pages say whether they want the sound, on which output, the volume and the mode (`set`, removed when they close: `drop`); the
    last one that wants it counts. The program keeps /ws/sound open, gets these choices and tells how it is going.
    If it is not there, `info()` is None and the page plays by itself."""

    def __init__(self, token):
        self.token, self.cond = token, threading.Condition()
        self.pages, self.state, self.link, self.seen = {}, None, None, 0.0

    def set(self, page, req):
        src, vol = req.get("src"), float(req.get("vol", 0))
        if src not in ("master", "cue") or not 0 <= vol <= 1:
            raise ValueError("sound: src master or cue, vol between 0 and 1")
        with self.cond:
            self.pages.pop(page, None)
            self.pages[page] = (bool(req.get("on")), src, vol, bool(req.get("direct")))
            self.cond.notify_all()
        return True

    def drop(self, page):
        with self.cond:
            self.pages.pop(page, None)
            self.cond.notify_all()

    def _wanted(self):
        on = [p for p in self.pages.values() if p[0]]
        _, src, vol, direct = on[-1] if on else (False, "master", 0.0, True)
        return f"on={int(bool(on))} src={src} vol={vol:.4f} mode={'direct' if direct else 'shared'}"

    def info(self):
        with self.cond:
            return dict(self.state) if self.state else None

    def serve(self, ws):
        """The connection with the program, as long as it lasts. Only one: two copies would take the card from each other."""
        me = object()
        with self.cond:
            if self.link and now() - self.seen < 3:
                return
            self.link, self.seen = me, now()
            self.cond.notify_all()

        def push():
            last = None
            while True:
                with self.cond:
                    self.cond.wait_for(lambda: self.link is not me or self._wanted() != last, 1.0)
                    if self.link is not me:
                        return
                    text = self._wanted()
                if text != last:
                    last = text
                    try:
                        ws.send(text)
                    except OSError:
                        return
        threading.Thread(target=push, daemon=True).start()
        try:
            while self.link is me:
                text = ws.recv()
                if text is None:
                    break
                first, device, error = (text.split("\n") + ["", ""])[:3]
                v = dict(p.split("=", 1) for p in first.split() if "=" in p)
                with self.cond:
                    if self.link is me:
                        self.seen = now()
                        self.state = {"kind": v.get("kind", ""), "delay": float(v.get("delay") or 0), "card": float(v.get("card") or 0),
                                      "gaps": int(v.get("gaps") or 0), "patched": int(v.get("patched") or 0), "device": device[:120], "error": error[:200]}
        finally:
            with self.cond:
                if self.link is me:
                    self.link = self.state = None
                self.cond.notify_all()


class Realtime:
    """rx3rt.so: screen and audio to the WebSockets (see rx3rt.c)."""

    def __init__(self, path, chroot):
        self.lib = ctypes.CDLL(path)
        self.fb, self.info, self.boot = (os.path.join(chroot, p).encode() for p in ("dev/fb0", "tmp/rx3-frame", Boot.OUT))
        self.raw = {k: os.path.join(chroot, f"tmp/rx3-{k}.raw").encode() for k in ("master", "cue")}
        self.lib.rt_screen.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_void_p]
        self.lib.rt_audio.argtypes = [ctypes.c_int, ctypes.c_char_p]

    def screen(self, sock):
        self.lib.rt_screen(sock.fileno(), self.fb, self.info, self.boot, None)

    def audio(self, sock, which):
        self.lib.rt_audio(sock.fileno(), self.raw[which])


class WebSocket:
    """The least of RFC 6455 that the command channel needs: text messages, ping and close."""

    def __init__(self, rfile, sock):
        self.rfile, self.sock, self.lock = rfile, sock, threading.Lock()

    def send(self, text, op=1):
        d = text.encode() if isinstance(text, str) else text
        head = bytes([0x80 | op]) + (bytes([len(d)]) if len(d) < 126 else
                                     struct.pack(">BH", 126, len(d)) if len(d) < 65536 else struct.pack(">BQ", 127, len(d)))
        with self.lock:
            self.sock.sendall(head + d)

    def _exactly(self, n):
        d = self.rfile.read(n)
        if d is None or len(d) < n:
            raise ConnectionError("chiuso")
        return d

    def recv(self):
        """The next text message, or None if the browser has closed."""
        parts = []
        while True:
            b0, b1 = self._exactly(2)
            n = b1 & 127
            if n == 126:
                n = struct.unpack(">H", self._exactly(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self._exactly(8))[0]
            if n > 1 << 20:
                raise ConnectionError("message too long")
            mask = self._exactly(4) if b1 & 128 else None
            d = self._exactly(n)
            if mask and n:
                key = int.from_bytes((mask * (n // 4 + 1))[:n], "big")
                d = (int.from_bytes(d, "big") ^ key).to_bytes(n, "big")
            op = b0 & 15
            if op == 8:
                return None
            if op == 9:
                self.send(d, 10)
            elif op in (0, 1, 2):
                parts.append(d)
                if b0 & 128:
                    return b"".join(parts).decode("utf-8", "replace")


ASSETS = {"/rt-worker.js": ("rt-worker.js", "text/javascript; charset=utf-8"),
          "/audio-worklet.js": ("audio-worklet.js", "text/javascript; charset=utf-8"),
          "/i18n.js": ("i18n.js", "text/javascript; charset=utf-8"),
          "/logos.js": ("logos.js", "text/javascript; charset=utf-8"),
          "/icon.svg": ("icon.svg", "image/svg+xml"),
          "/manifest.webmanifest": ("manifest.webmanifest", "application/manifest+json")}


def make_handler(player, screen, control, touch, audio, usb, jog, panel, rt, pc, settings, sound):
    art = [os.path.join(player.chroot, f"tmp/rx3-art{d}.jpg") for d in (1, 2)]

    def art_marks(alive):
        """For each deck a label that changes with the cover art of the loaded track, "" if there is none."""
        out = []
        for path in art:
            try:
                st = os.stat(path)
                out.append(f"{st.st_mtime_ns:x}" if st.st_size and alive else "")
            except OSError:
                out.append("")
        return out

    def booting():
        return player.boot.up

    live = set()                       # the pages that are open

    def full_status():
        st = player.status()
        st["fps"] = screen.fps()
        st["audio_realtime"] = audio["master"].realtime()
        st["usb"] = [usb.sticks[k].info() for k in sorted(usb.sticks)]
        st["pc_changes"] = pc.changes if pc.online() else -1
        st["art"], st["sound"] = art_marks(st["alive"]), sound.info()
        st["pages"], st["leaving"], st["mod"] = len(live), usb.leaving, player.program.state if player.program else ""
        return st

    class Handler(BaseHTTPRequestHandler):
        server_version = "rx3-web"
        disable_nagle_algorithm = True
        # HTTP/1.1 keep-alive: with HTTP/1.0 the server closes right after the answer, and WSL's relay to
        # Windows then loses the end of the answers
        # over ~8 KB, which never complete (measured: 1.0 truncates, 1.1 delivers everything).
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):   # no log for every request
            pass

        def _send(self, code, body, ctype):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            if ctype.startswith(("text/html", "text/javascript")):      # isolated: so the page can use SharedArrayBuffer (audio)
                self.send_header("Cross-Origin-Opener-Policy", "same-origin")
                self.send_header("Cross-Origin-Embedder-Policy", "require-corp")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, obj, code=200):
            self._send(code, json.dumps(obj).encode(), "application/json")

        def _trusted(self):
            """Only the page served from here: another site open in the browser must not command the emulator."""
            host = self.headers.get("Host") or ""
            origin = self.headers.get("Origin")
            if host.rsplit(":", 1)[0] in LOCAL_HOSTS and origin in (None, f"http://{host}"):
                return True
            self._send(403, b"not allowed", "text/plain")
            return False

        def _websocket(self, path):
            key = self.headers.get("Sec-WebSocket-Key")
            if not key or (self.headers.get("Upgrade") or "").lower() != "websocket":
                return self._send(400, b"a WebSocket is needed", "text/plain")
            accept = base64.b64encode(hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode()
            self.send_response(101)
            for k, v in (("Upgrade", "websocket"), ("Connection", "Upgrade"), ("Sec-WebSocket-Accept", accept)):
                self.send_header(k, v)
            self.end_headers()
            self.wfile.flush()
            self.close_connection = True
            try:
                if path == "/ws/screen":
                    rt.screen(self.connection)
                elif path == "/ws/sound":
                    sound.serve(WebSocket(self.rfile, self.connection))
                elif path == "/ws/audio":
                    rt.audio(self.connection, "cue" if "src=cue" in self.path else "master")
                else:
                    self._live(WebSocket(self.rfile, self.connection))
            except OSError:
                pass
            finally:
                try:                      # risveglia chi stesse ancora scrivendo su questo socket
                    self.connection.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass

        def _live(self, ws):
            """The console's channel: lamps and status go out from two threads, commands come in from this one."""
            leds, open_ = os.path.join(player.chroot, "tmp/rx3-leds"), threading.Event()
            open_.set()
            live.add(open_)

            def push_leds():
                seq = -1
                while open_.is_set():
                    d = wait_leds(leds, seq, 1.0, booting)
                    if d["seq"] != seq:
                        seq = d["seq"]
                        ws.send(json.dumps({"leds": d}))

            def push_status():
                last, sent = None, 0.0
                while open_.is_set():
                    st = full_status()
                    snd = st["sound"] and [st["sound"][k] for k in ("kind", "device", "error")]
                    now_ = json.dumps([st["power"], st["boot"], st["alive"], st["control_ready"], st["usb"], st["pc_changes"], st["art"], snd])
                    if now_ != last or now() - sent > 1:       # at once if something changes, otherwise every second
                        last, sent = now_, now()
                        ws.send(json.dumps({"status": st}))
                    time.sleep(0.2)

            def guard(fn):
                try:
                    fn()
                except OSError:
                    open_.clear()
                    try:
                        self.connection.shutdown(socket.SHUT_RDWR)
                    except OSError:
                        pass
            for fn in (push_leds, push_status):
                threading.Thread(target=guard, args=(fn,), daemon=True).start()
            try:
                while open_.is_set():
                    text = ws.recv()
                    if text is None:
                        break
                    try:
                        req = json.loads(text)
                        if isinstance(req, dict):
                            if "ping" in req:
                                ws.send(json.dumps({"pong": req["ping"]}))
                            continue
                        for p, body in req[:256]:
                            if p == "/api/sound":            # holds as long as this page is open
                                sound.set(open_, body)
                            else:
                                self._act(p, body)
                    except (AttributeError, TypeError, ValueError) as e:
                        ws.send(json.dumps({"error": str(e)}))
            finally:
                open_.clear()
                live.discard(open_)
                sound.drop(open_)

        def do_GET(self):
            path = self.path.split("?", 1)[0]
            if not self._trusted():
                return
            if path == "/ws/sound" and not (sound.token and hmac.compare_digest(self.headers.get("X-Rx3-Token") or "", sound.token)):
                return self._send(403, b"not allowed", "text/plain")
            if path in ("/ws", "/ws/screen", "/ws/audio", "/ws/sound"):
                return self._websocket(path)
            if path in ("/", "/index.html"):
                with open(os.path.join(HERE, "slate.html"), "rb") as f:
                    self._send(200, f.read(), "text/html; charset=utf-8")
            elif path == "/api/leds":
                # /api/leds?after=N answers as soon as the state changes from number N
                leds = os.path.join(player.chroot, "tmp/rx3-leds")
                try:
                    after = int(self.path.split("after=", 1)[1].split("&", 1)[0])
                except (IndexError, ValueError):
                    return self._json(read_leds(leds, booting))
                self._json(wait_leds(leds, after, hidden=booting))
            elif path == "/api/panel":
                self._json(panel.info())
            elif path == "/api/settings":
                self._json(settings.read())
            elif path == "/api/drives":
                self._json(usb.drives())
            elif path in ASSETS:
                # the brands are not part of the project: engine/logos.py finds them in the firmware. Without them the page writes the names
                file = os.path.join(player.chroot, "opt/rx3-boot/logos.js") if path == "/logos.js" else os.path.join(HERE, ASSETS[path][0])
                if not os.path.exists(file):
                    file = os.devnull
                with open(file, "rb") as f:
                    self._send(200, f.read(), ASSETS[path][1])
            elif path == "/frame.jpg":
                # long polling: /frame.jpg?after=N answers as soon as there is a frame newer
                # than N (or 204 after 10 s): no delays
                # due to how browsers handle multipart.
                try:
                    after = int(self.path.split("after=", 1)[1].split("&", 1)[0])
                except (IndexError, ValueError):
                    after = -1
                seq, jpg = screen.wait(after, timeout=10.0)
                if jpg is None or seq == after:
                    self.send_response(204)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                self.send_response(200)
                self.send_header("Content-Type", "image/jpeg")
                self.send_header("Content-Length", str(len(jpg)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Frame-Seq", str(seq))
                self.end_headers()
                self.wfile.write(jpg)
            elif path == "/stream.mjpg":
                self.send_response(200)
                self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Connection", "close")   # a stream without a length: it ends when it is closed
                self.end_headers()
                self.close_connection = True
                seq = -1
                try:
                    # the boundary must be written RIGHT AFTER each frame: Chrome shows a part
                    # only when it sees the next boundary, otherwise it stays one behind
                    self.wfile.write(b"--frame\r\n")
                    while True:
                        seq, jpg = screen.wait(seq)
                        if jpg is None:
                            continue
                        self.wfile.write(b"Content-Type: image/jpeg\r\nContent-Length: %d\r\n\r\n" % len(jpg))
                        self.wfile.write(jpg + b"\r\n--frame\r\n")
                        self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError, OSError):
                    return
            elif path == "/audio.raw":
                tap = audio["cue" if "src=cue" in self.path else "master"]
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("X-Audio-Format", "s16le; rate=44100; channels=2")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Connection", "close")   # flusso senza lunghezza
                self.end_headers()
                self.close_connection = True
                try:
                    tap.stream(self.wfile)
                except (BrokenPipeError, ConnectionResetError, OSError):
                    return
            elif path == "/shot.png":
                raw = screen.raw
                if raw is None:
                    return self._send(503, b"no frame", "text/plain")
                buf = io.BytesIO()
                Image.frombytes("RGB", (W, H), raw, "raw", "BGRX").save(buf, "PNG")
                self._send(200, buf.getvalue(), "image/png")
            elif path == "/api/status":
                self._json(full_status())
            elif path == "/api/pixels":
                # /api/pixels?at=x,y;x,y  -> colours [r,g,b] of those points (for automatic tests)
                raw = screen.raw
                if raw is None:
                    return self._json({"error": "no frame"}, 503)
                try:
                    q = self.path.split("at=", 1)[1].split("&", 1)[0]
                    pts = [tuple(int(v) for v in p.split(",")) for p in q.split(";") if p][:64]
                    out = []
                    for x, y in pts:
                        if not (0 <= x < W and 0 <= y < H):
                            raise ValueError
                        o = (y * W + x) * 4
                        out.append([raw[o + 2], raw[o + 1], raw[o]])
                except (IndexError, ValueError):
                    return self._json({"error": "usage: /api/pixels?at=x,y;x,y"}, 400)
                self._json({"pixels": out})
            elif path == "/api/art":
                # /api/art?deck=1: the cover art of the track on the deck (JPEG), as the firmware sends it to the jog's display
                try:
                    with open(art["deck=2" in self.path], "rb") as f:
                        body = f.read()
                except OSError:
                    body = b""
                self._send(200 if body else 404, body or b"no cover", "image/jpeg" if body else "text/plain")
            elif path == "/api/log":
                self._send(200, player.tail().encode(), "text/plain; charset=utf-8")
            else:
                self._send(404, b"not found", "text/plain")

        def _act(self, path, req):
            """Carries out a command; raises ValueError if the data are wrong, None = unknown command."""
            def num(name, lo, hi, kind=int, default=0):
                v = kind(req.get(name, default))
                if not lo <= v <= hi:
                    raise ValueError(f"{name} out of range")
                return v

            if booting() and path in ("/api/key", "/api/tap", "/api/turn", "/api/jog", "/api/touch"):
                # it does not answer yet, like the real one. Knobs and faders move, though, and their positions count; and a finger
                # that is lifted, from the screen or from the jog, is always lifted
                if not (path == "/api/key" and req.get("op") == Panel.ABSOLUTE or path == "/api/touch" and not req.get("down")
                        or path == "/api/jog" and not req.get("speed")):
                    return True
            if path == "/api/key":
                return control.key(num("key", 0, 0xFFFF), num("op", 0, 15), num("ch", 0, 2),
                                   num("value", -1000, 1000), num("analog", -1.0, 1.0, float))
            if path == "/api/tap":
                return control.tap(num("key", 0, 0xFFFF), num("ch", 0, 2))
            if path == "/api/turn":
                return control.turn(num("key", 0, 0xFFFF), num("ch", 0, 2), num("ticks", -100, 100))
            if path == "/api/jog":
                return jog.set(num("ch", 1, 2), num("speed", -20.0, 20.0, float))
            if path == "/api/touch":
                touch.set(bool(req.get("down")), num("x", 0, W - 1), num("y", 0, H - 1))
                return True
            if path == "/api/usb":
                slot, action = num("slot", 1, 2), req.get("action")
                if action not in ("insert", "eject"):
                    raise ValueError("action: insert or eject")
                source = req.get("source") or "folder"
                if source != "folder" and not (source.startswith("pc:") and 3 < len(source) < 256):
                    raise ValueError("source: folder or pc:<drive>")
                usb.submit(slot, action, source)
                return True
            if path == "/api/settings":
                if "hotcue_color" in req:
                    return settings.set_hotcue(req["hotcue_color"])
                if "quantize_off" in req:
                    return settings.set_quantize_off(bool(req["quantize_off"]))
                if "wave_3band" in req:
                    return settings.set_wave(bool(req["wave_3band"]))
                raise ValueError("unknown option")
            if path == "/api/power":
                if not isinstance(req.get("on"), bool):
                    raise ValueError("on: true or false")
                threading.Thread(target=player.power, args=(req["on"],), daemon=True).start()
                return True
            if path == "/api/shutdown":
                usb.leave()
                return True
            if path == "/api/stop":
                os.kill(os.getpid(), signal.SIGTERM)
                return True
            if path == "/api/restart":
                threading.Thread(target=player.start, daemon=True).start()
                return True
            return None

        def do_POST(self):
            path = self.path.split("?", 1)[0]
            if not self._trusted():
                return
            try:
                n = int(self.headers.get("Content-Length") or 0)
                req = json.loads(self.rfile.read(min(n, 1 << 16)) or b"{}")
            except (ValueError, json.JSONDecodeError):
                return self._json({"ok": False, "error": "invalid JSON"}, 400)
            try:
                if path == "/api/pc/sync":
                    if not pc.token or not hmac.compare_digest(str(req.get("token")), pc.token):
                        return self._json({"ok": False, "error": "not allowed"}, 403)
                    return self._json(pc.sync(req))
                if path == "/api/batch":
                    # several commands in order, in a single request: [["/api/key", {...}], ...]
                    done = [self._act(p, r) for p, r in req[:256]]
                    return self._json({"ok": all(done)})
                ok = self._act(path, req)
            except (AttributeError, TypeError, ValueError) as e:
                return self._json({"ok": False, "error": str(e)}, 400)
            if ok is None:
                return self._json({"ok": False, "error": "not found"}, 404)
            self._json({"ok": bool(ok)})

    return Handler


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--chroot", required=True)
    ap.add_argument("--log", required=True)
    ap.add_argument("--bin", default="rbp-pi")
    ap.add_argument("--port", type=int, default=4480)
    ap.add_argument("--host", default="127.0.0.1", help="where to listen")
    ap.add_argument("--fps", type=float, default=30.0)
    ap.add_argument("--usb1", help="folder with the tracks of stick USB1")
    ap.add_argument("--usb2", help="folder with the tracks of stick USB2")
    ap.add_argument("--memory", help="file in which to note what is in the USB ports, to put it back the next time")
    ap.add_argument("--rt", required=True, help="rx3rt.so (engine/build-shims.sh)")
    ap.add_argument("--layers", default="/tmp/rx3-usb-layers",
                    help="where to keep what the firmware writes to the drives")
    ap.add_argument("--copies", default="/tmp/rx3-usb-copies",
                    help="where to keep the originals of the files that are changed on the drives")
    ap.add_argument("--tracks", default="/tmp/rx3-test-tracks",
                    help="where to create the test tracks (used when the USB folder is empty)")
    a = ap.parse_args()

    control_fifo = Fifo(os.path.join(a.chroot, "dev/rx3-control"))
    touch_fifo = Fifo(os.path.join(a.chroot, "dev/tsc2007_2-0048"))
    places = [p for p in os.environ.get("RX3_VOLUMES", "").split(":") if p]
    pc = LocalDrives(places, os.environ.get("RX3_VOLUMES_LIST")) if places else PcDrives(os.environ.get("RX3_PC_TOKEN", ""))
    sticks = {n: UsbStick(a.chroot, n, src or "/nonexistent", a.tracks, pc, a.layers, a.copies)
              for n, src in ((1, a.usb1), (2, a.usb2))}
    usb = UsbWorker(sticks, pc, a.memory)
    control, touch = Control(control_fifo), Touch(touch_fifo)
    panel = Panel(control, a.log)
    player = Player(a.chroot, a.bin, a.log, [control_fifo, touch_fifo],
                    on_start=[panel.cancel] + [s.reset for s in sticks.values()] + [panel.restart], on_stop=[panel.cancel])
    settings, sound = Settings(a.chroot, control), PcSound(pc.token)
    program = player.program = Autoexec(player, control, os.path.join(a.layers, "autoexec-memory"), OVERLAY)
    program.on_start.append(panel.restart)
    for s in sticks.values():
        s.program = program
    usb.starting = lambda: player.on and not panel.ready
    panel.on_ready += [settings.first_time, settings.at_start, usb.reinsert, usb.put_back]
    screen = Screen(os.path.join(a.chroot, "dev/fb0"), os.path.join(a.chroot, "tmp/rx3-frame"), player.boot.out, a.fps)
    jog = Jog(control)
    audio = {k: AudioTap(os.path.join(a.chroot, f"tmp/rx3-{k}.raw")) for k in ("master", "cue")}

    player.start()
    player.watch()
    srv = make_server(a.host, a.port, make_handler(player, screen, control, touch, audio, usb, jog, panel, Realtime(a.rt, a.chroot), pc, settings, sound))

    def bye(*_):
        usb.closing = True
        player.stop()
        end = now() + 6                 # small things fit in it; a long recording goes on at the next insertion
        for s in sticks.values():
            try:
                s.keep(final=True, stop=lambda: now() > end)
            except Exception as e:
                print(f"USB{s.slot}: {e!r}", flush=True)
            s.reset()
        player.arm.release()
        os._exit(0)
    signal.signal(signal.SIGTERM, bye)
    signal.signal(signal.SIGINT, bye)
    print(f"console ready: http://localhost:{a.port}", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
