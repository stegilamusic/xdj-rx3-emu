# Linux

A 64-bit PC or ARM computer. The packages are for distributions with **kernel 6.7 or later** (Ubuntu 24.04, Debian 13, Fedora 40, or newer).

```
sudo apt install ./XDJ-RX3-Emulator-*-linux-amd64.deb        # Ubuntu, Debian, Mint
sudo dnf install ./XDJ-RX3-Emulator-*-linux-amd64.rpm        # Fedora
```

Then open *XDJ-RX3 Emulator* from the menu, or run `xdj-rx3-emulator`. With `--no-window` it only prints the address.

**The window** is that of a Chromium-family browser (Chromium, Chrome, Edge, Brave, Vivaldi) with a profile of its own. Without one, the console opens in the
default browser, and the emulator closes about 20 seconds after its tab.

**No root.** The engine runs as you, inside a user namespace: it has its own mounts and processes, and no powers over the system. That is why some systems need
one thing more:

- *Ubuntu 23.10 and later* only let programs with an AppArmor profile do this. The `.deb` installs one. With the `.tar.gz`, copy
  `usr/share/doc/xdj-rx3-emulator/apparmor.profile` to `/etc/apparmor.d/xdj-rx3-emulator` and run `sudo apparmor_parser -r` on it; the program must be in `/usr`.
- *Older kernels* (Debian 12, Ubuntu 22.04) cannot register QEMU for one user only. Install your distribution's `qemu-user-static` (with its binfmt
  registration) and the emulator uses that. It is slower than the emulator's own: with other programs busy the sound can slow down.

**USB drives** appear when your desktop has mounted them (in `/media` or `/run/media`).

**Where things are**: tracks and backups in *Documents/XDJ-RX3 Emulator*; the console and the log in `~/.local/share/xdj-rx3-emulator`. Delete that folder to
start again from the firmware.

**Other distributions**: unpack the `.tar.gz` and run `usr/bin/xdj-rx3-emulator`.
