# How it works

```
 Windows app / Linux launcher / macOS app         the window, the USB drives, starting and stopping
            │  http://localhost:4480
 ┌──────────┴───────────── the engine: a small Ubuntu 24.04 ─────────────────────────┐
 │  bridge/   rx3_web.py, rx3rt.c     the page, its commands, screen and sound       │
 │  /data/console                     a chroot made from the firmware on first start │
 │     rbp-pi                         the firmware's player, under qemu-arm          │
 │     rx3shim.so                     stand-ins for the hardware (LD_PRELOAD)        │
 └────────────────────────────────────────────────────────────────────────────────────┘
```

## The engine

`engine/Dockerfile` builds it for x86-64 and ARM64: Ubuntu's minimal system, Python, `qemu-arm-static`, and our files in `/opt/rx3`. `engine/run.sh` starts it and
says which variables it takes. Only `/data` is written to, so an update replaces everything else.

**QEMU** runs the firmware's ARM code. Its translation of whole numbers is good, but every NEON operation on floats, that is all of the sound, is a call to a function that
does one number at a time: three quarters of the audio thread's time went there, and with other programs busy the music slowed down. On x86-64 `engine/build-qemu.sh`
puts a few faster functions, `engine/qemu-fast.c`, inside Ubuntu's binary (`engine/patch-qemu.py`, one version only, checked by SHA-256). What they are not sure of
they leave to QEMU's own, so the result is the same to the last bit: `engine/qemu-check.c` compares the two at every build. The audio thread takes a quarter of a core
instead of nearly half. The ARM64 engine has Ubuntu's QEMU as it is.

| System | How the engine runs | How the page reaches it |
|---|---|---|
| Windows | a WSL distribution of its own, `xdj-rx3-emulator` | WSL's own relay from localhost |
| Linux | `rx3-ns`: a user, mount and process namespace, without root | directly |
| macOS | a virtual machine of Virtualization.framework, without a network | the app, from localhost to a vsock |

## First start

`engine/setup_server.py` serves `bridge/setup.html` until there is a console. `engine/provision.py` checks the update file (container, checksum, version), decrypts it
with the user's key, unpacks the root file system, the player and its graphics, and puts stand-ins in place of the devices. `engine/patch-player.py` changes a
dozen instructions of the player and says why for each; it refuses any file that is not the one of version 1.20, by SHA-256.

## The stand-ins

The sources are in `shims/`, built for ARM soft-float without a C library, because the firmware's glibc is from 2011.

- **Screen**: `/dev/fb0` is a file with 16 bits for each pixel, as the firmware draws them: they become 32 at the end, only where something changed.
  `rx3-blit.c` replaces DirectFB's slow copy with a transparent colour, `rx3-frame.c` gives the graphics thread a steady 60 Hz and counts what is drawn, so
  that `rx3rt.c` sends each frame whole, at once, and only the rows that changed.
- **Sound**: there is no sound card; what the player writes goes to a file, at the pace of a real clock, and from there to Windows' sound card (`windows/rx3-sound.cpp`)
  or to the page (`bridge/audio-worklet.js`). Both keep a reserve of a few milliseconds and adjust their speed by less than 0.4%.
- **Panel**: `rx3-panel.c` feeds the queue that the two microcontrollers of the panel feed on the console, and reads lamps, meters and cover art back.
- **Clock, threads, files**: a counter instead of the i.MX timer; no ties of threads to cores; NTFS file numbers that a 32-bit program can read.

## USB drives

A drive is never written to by the firmware directly. It is the lower layer of an overlay; what the firmware writes stays in the upper layer, and the bridge copies each
finished file to the drive: next to the original, read back, renamed over it, with the original kept in *Backups*. If the drive is pulled out, or the computer
crashes, either the old file or the new one is there, never half of it. If rekordbox has exported to the drive in the meantime, the layer is thrown away.

## A program on a USB drive

When a drive with a file `autoexec.bin` is inserted, the firmware decrypts it with the console's key, mounts the image inside and runs its `autoexec.sh`. Mods are made this
way: the script changes the player's file, which on the console is only in memory, and starts it again. `bridge/autoexec.py` does the same with the very script of the drive:

- `/root/pdj` is covered by an overlay, thrown away when the console is switched off or on again;
- the script finds the player in the console's pretended `/proc`, and one frame of the panel from which it reads whether SHIFT is held;
- the player it starts is the console's own `rbp`, not our `rbp-pi`: `shims/rx3-guest.c` makes the changes of `patch-player.py` in its memory (they are listed in
  `rbp-pi.words`) and leaves alone the words that the mod has changed.

The script runs as root inside the engine, in the console's chroot. That keeps mistakes in, not somebody who wants to get out: a drive is as trustworthy as whoever made it.

## Building

Everything is built by [`.github/workflows/build.yml`](../.github/workflows/build.yml), without any firmware. By hand:

```
docker buildx build -f engine/Dockerfile --target engine --output type=tar,dest=engine.tar .
gzip engine.tar
windows\build.ps1 -Engine engine.tar.gz -Id dev -Installer        # on Windows, with Visual Studio's or .NET's csc, MinGW and Inno Setup
linux/build.sh amd64 engine.tar.gz                                # on Ubuntu, with nfpm
macos/build.sh arm64 <folder of the "vm" target>                  # on a Mac
```

Tests: `python3 -m unittest discover -s tests` makes up a tiny update file with the same container and encryption; `tests/vm-boot.sh` boots the disk of the macOS app
under QEMU. Neither contains or needs anything of the firmware.
