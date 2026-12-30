<p align="center"><img src="bridge/icon.svg" width="112" alt=""></p>

<h1 align="center">XDJ-RX3 Emulator</h1>

<p align="center">The original firmware of the Pioneer DJ XDJ-RX3, on your computer.</p>

<p align="center"><img src="docs/cover-3d.webp" width="100%" alt="xdjrx3-emu, an emulation project for the XDJ RX3: one deck of the console in 3D, taken apart, with the jog wheel, the panel with its keys and pads, the electronics and the case one above the other"></p>

<p align="center">
<a href="https://github.com/stegilamusic/xdj-rx3-emu/releases/latest"><img src="https://img.shields.io/github/v/release/stegilamusic/xdj-rx3-emu?label=release&color=1f62e6" alt="Latest release"></a>
<a href="https://github.com/stegilamusic/xdj-rx3-emu/actions/workflows/build.yml"><img src="https://img.shields.io/github/actions/workflow/status/stegilamusic/xdj-rx3-emu/build.yml?branch=main&label=build" alt="Build"></a>
<a href="LICENSE"><img src="https://img.shields.io/github/license/stegilamusic/xdj-rx3-emu?label=license&color=5b6673" alt="MIT license"></a>
<img src="https://img.shields.io/badge/firmware-1.20-e08a00" alt="Firmware 1.20">
</p>

<p align="center">
<a href="https://github.com/stegilamusic/xdj-rx3-emu/releases/latest"><b>Download</b></a> &nbsp;|&nbsp;
<a href="#install">Install</a> &nbsp;|&nbsp;
<a href="#firmware-and-key">Firmware and key</a> &nbsp;|&nbsp;
<a href="#first-start">First start</a> &nbsp;|&nbsp;
<a href="#how-it-works">How it works</a> &nbsp;|&nbsp;
<a href="README.it.md">Italiano</a>
</p>

This program runs the original firmware of the Pioneer DJ XDJ-RX3 on your computer. The screens, the browser and the audio engine are the real ones,
and the whole console is drawn around them, so you can play it: load two tracks, mix, loop, use the pads.

> [!IMPORTANT]
> **No firmware and no key are included.** You get both from the manufacturer's own pages: [here is how](#firmware-and-key).

<p align="center"><img src="docs/playing.webp" width="100%" alt="The console playing two tracks: the waveforms run, the jog wheels turn, a channel fader goes down and up"></p>

## What works

- **Decks and mixer**: Both decks, EQ, faders, Beat FX, Sound Color FX, pads, loops, slip and sync. The jog wheels turn and show the cover art.
- **USB drives**: Drives prepared with rekordbox, straight from the computer. Hot cues, memory cues, history, settings and recordings are written back, and a copy of every file is kept before it is changed.
- **Mods**: A drive with a file `autoexec.bin` starts it when it is inserted, as on the real console, and the mod stays on until you switch the console off. Hold **SHIFT** while you insert the drive to leave it out. It is a program: insert only drives you trust.
- **Screen**: 60 frames per second, with touch. Double click or press `Z` to enlarge it.
- **Sound**: On Windows through ASIO or WASAPI, with a delay of about 10 ms. On Linux and macOS through the emulator's window.
- **Power**: The console switches off and on, and starts with its own boot screen.

Not there: Serato, PRO DJ LINK, microphones and inputs, MIDI controllers, and a separate output for the headphones (you choose whether to hear the
master or the cue).

<table>
<tr>
<td width="33%"><img src="docs/screen-waveforms.webp" alt="Two tracks playing, with three-band waveforms and hot cues"></td>
<td width="33%"><img src="docs/screen-tracks.webp" alt="The list of tracks, with previews and covers"></td>
<td width="33%"><img src="docs/screen-source.webp" alt="The choice of the source, with the USB drive"></td>
</tr>
<tr>
<td align="center">Waveforms and hot cues</td>
<td align="center">Tracks, with previews and covers</td>
<td align="center">Choosing the drive</td>
</tr>
</table>

<sub>These screens are drawn by the firmware itself. The tracks, artists and covers in the pictures were made for this project.</sub>

## Install

Get the file for your system from the **[latest release](https://github.com/stegilamusic/xdj-rx3-emu/releases/latest)**.

| System | File | Notes |
|---|---|---|
| **Windows** 10 (2004) or 11, x64 | `windows-x64.exe` | Runs on WSL, a part of Windows: the installer puts it in if it is missing. [Guide](docs/windows.md) |
| **Ubuntu, Debian, Mint** | `linux-amd64.deb`, `linux-arm64.deb` | Kernel 6.7 or later. Best with a Chromium-family browser. [Guide](docs/linux.md) |
| **Fedora, openSUSE** | `linux-amd64.rpm`, `linux-arm64.rpm` | As above |
| **macOS** 13 or later | `macos-arm64.dmg` (Apple silicon), `macos-x86_64.dmg` (Intel) | Experimental. [Guide](docs/macos.md) |

The installers are not signed, so Windows and macOS ask for confirmation the first time. You can check them with `SHA256SUMS.txt`.

## Firmware and key

You need two files, and both are on the manufacturer's own pages. It is about 320 MB to download and 1 GB of free space, once.

### 1. The firmware

1. Open **[XDJ-RX3 Firmware](https://support.alphatheta.com/en-US/articles/4562999179673)** on AlphaTheta's support site.
2. Under *Downloads*, choose the link for **Ver 1.20** (65.9 MB). You get `XDJ-RX3_v120.zip`.
3. Leave it as it is: the emulator reads the `.zip`.

Only version 1.20 works. The emulator checks it, and refuses older and newer ones.

### 2. The key

The update is encrypted. The console opens it with a key that is among its start-up files, and the manufacturer publishes those files with the open source
part of the console's software. That is where you take it from.

1. Open **[GNU Open Source License & GPL/LGPL Source Code](https://www.pioneerdj.com/en/support/open-source-code-distribution/gnu-open-source-license/)** and go down to **XDJ-RX3**.
2. Download only `pioneerdj_xdj_rx3.tar.bz2.00` (209 MB) and `pioneerdj_xdj_rx3.tar.bz2.01` (43 MB). They arrive as two `.zip` files with long names made
   of letters and numbers.
3. Extract both into the same folder, and open a terminal there. On Windows 11: right click in the folder, *Open in Terminal*.
4. Join the two parts and take the key out. The second command takes up to half a minute.

   **Windows** (PowerShell)

   ```powershell
   cmd /c copy /b pioneerdj_xdj_rx3.tar.bz2.00+pioneerdj_xdj_rx3.tar.bz2.01 rx3.tar.bz2
   tar -xf rx3.tar.bz2 pioneerdj_xdj_rx3/initramfs.tar.gz
   tar -xf pioneerdj_xdj_rx3/initramfs.tar.gz initramfs/usr/local/pdj/aes256.key
   ```

   **Linux and macOS**

   ```sh
   cat pioneerdj_xdj_rx3.tar.bz2.00 pioneerdj_xdj_rx3.tar.bz2.01 > rx3.tar.bz2
   tar -xf rx3.tar.bz2 pioneerdj_xdj_rx3/initramfs.tar.gz
   tar -xf pioneerdj_xdj_rx3/initramfs.tar.gz initramfs/usr/local/pdj/aes256.key
   ```

5. The key is the small file `aes256.key` (90 bytes) in `initramfs/usr/local/pdj`. Keep it with the firmware; you can delete everything else.

If `tar` cannot read the archive, open `rx3.tar.bz2` with [7-Zip](https://www.7-zip.org) and go down through the same folders.

> [!NOTE]
> The two files belong to their owners, and you are responsible for having the right to use them. Please do not post them here, and do not ask for copies.

## First start

<img src="docs/setup.webp" width="420" align="right" alt="The first page: it asks for the firmware update and the key">

The emulator asks for the two files, once:

1. **Firmware update 1.20**: `XDJ-RX3_v120.zip`, or the `XDJRX3.UPD` inside it.
2. **Firmware key**: `aes256.key`.

[Firmware and key](#firmware-and-key) says where to get them. They are read on your computer and never leave it. A few seconds later the console starts.

<br clear="right">

## Using it

<p align="center"><img src="docs/window.webp" width="100%" alt="The emulator's window: menus and tools at the top, the console, and on the right the list of the controls"></p>

- **Insert a drive**: click a USB port of the console and choose one of the computer's drives, or the folder `USB1` or `USB2` in *Documents/XDJ-RX3 Emulator*.
- **Eject it**: hold **USB STOP**, as on the real one.
- **Mouse and keyboard**: the question mark in the toolbar lists all the controls.
- **Language**: English and Italian, following the computer. [A new language is one table](bridge/i18n.js).

## How it works

The screens and the sound are not an imitation. The program that runs inside the real console, the firmware's *player*, runs here too, and draws, mixes and
reads the drives by itself. The emulator's job is to make it believe that it is inside an XDJ-RX3.

<p align="center"><img src="docs/how-it-works.webp" width="100%" alt="Your update and key are opened once and become the firmware's player, which runs in the engine, a small Ubuntu. Stand-ins for screen, sound and panel connect it to the bridge. The bridge sends screen, sound and lamps to the drawn console, receives keys, faders, jogs and touch, and reads and writes the USB drives."></p>

1. **The first start prepares the console.** Your update file is checked, opened with your key and unpacked into the emulator's data folder. About a dozen
   instructions of the player are changed, because they only make sense on the real hardware.
2. **The engine runs the player.** It is a small Ubuntu, the same on every system. The player is a Linux program for ARM processors, and QEMU translates it for
   the processor of your computer while it runs.
3. **Stand-ins replace the missing parts.** Whenever the player looks for a piece of the console, it finds something that answers in the same way.
4. **The bridge connects it to you.** It carries screen, sound and lamps to the window, and what you do with the mouse and the keyboard back to the player.

| What the player looks for | What it finds here |
|---|---|
| **Touch screen**, 1280 × 800 | A picture in memory. The bridge sends the rows that changed, up to 60 times per second, and returns your touches. |
| **Sound card** | A file that fills at the pace of a real clock. From there the sound goes to your sound card. |
| **Keys, faders, jog wheels, lamps** | The queue that the panel's two microcontrollers would fill. Here the drawn console fills it, and shows the lamps. |
| **USB ports** | Your drives, behind a protective layer. The bridge copies every finished file to the drive and keeps the original, so the drive never holds half a file. |

Around the engine, each system has a thin program that opens the window and finds the drives:

| System | Where the engine runs |
|---|---|
| **Windows** | In WSL, as a distribution of its own, separate from any other you have |
| **Linux** | Directly, in its own namespace and without root |
| **macOS** | In a small virtual machine without a network |

[docs/architecture.md](docs/architecture.md) has the details, and how to build everything.

## The other projects

| | |
|---|---|
| **[RX3 Toolkit](https://github.com/stegilamusic/xdj-rx3-toolkit)** | A desktop app for your music library, the stems and the mod, ready on a USB drive |
| **[XDJ-RX3 Mods](https://github.com/stegilamusic/xdj-rx3-mods)** | A mod that starts from the USB drive: stems, a track list in columns, mixing in key and a light theme. Its pictures come from this emulator |

## Taking part

Bug reports, translations and fixes are welcome: [CONTRIBUTING.md](CONTRIBUTING.md) says how. Reports from people who use it on a Mac are
especially useful.

## Thanks

- [nanocodium/xdj-rx3-emu](https://github.com/nanocodium/xdj-rx3-emu), which showed that the player runs under QEMU and wrote the first shims
- [NTSR-Division/cdj3k-emu](https://github.com/NTSR-Division/cdj3k-emu), the model for how such a project should be offered to people

## Legal

Our code is under the [MIT license](LICENSE); what comes with it is listed in [NOTICE](NOTICE). This project is independent: it is not affiliated with or
endorsed by AlphaTheta. Pioneer DJ, rekordbox and XDJ are trademarks of their owners.
