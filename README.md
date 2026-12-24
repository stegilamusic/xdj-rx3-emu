<p align="center"><img src="docs/cover-deck.webp" width="100%" alt="xdjrx3-emu, an emulation project for the XDJ RX3: one deck of the console taken apart, with its screen, jog wheel, panel and electronics one above the other"></p>

<p align="center">
<a href="https://github.com/stegilamusic/xdj-rx3-emu/releases/latest"><img src="https://img.shields.io/github/v/release/stegilamusic/xdj-rx3-emu?label=release&color=1f62e6" alt="Latest release"></a>
<a href="https://github.com/stegilamusic/xdj-rx3-emu/actions/workflows/build.yml"><img src="https://img.shields.io/github/actions/workflow/status/stegilamusic/xdj-rx3-emu/build.yml?branch=main&label=build" alt="Build"></a>
<a href="LICENSE"><img src="https://img.shields.io/github/license/stegilamusic/xdj-rx3-emu?label=license&color=5b6673" alt="MIT license"></a>
<img src="https://img.shields.io/badge/firmware-1.20-e08a00" alt="Firmware 1.20">
</p>

<p align="center">
<a href="https://github.com/stegilamusic/xdj-rx3-emu/releases/latest"><b>Download</b></a> &nbsp;|&nbsp;
<a href="#install">Install</a> &nbsp;|&nbsp;
<a href="#first-start">First start</a> &nbsp;|&nbsp;
<a href="#how-it-works">How it works</a> &nbsp;|&nbsp;
<a href="README.it.md">Italiano</a>
</p>

This program runs the original firmware of the Pioneer DJ XDJ-RX3 on your computer. The screens, the browser and the audio engine are the real ones,
and the whole console is drawn around them, so you can play it: load two tracks, mix, loop, use the pads.

> [!IMPORTANT]
> **No firmware and no key are included.** You bring your own copy of the update file, version 1.20, and the key that opens it.

<p align="center"><img src="docs/playing.webp" width="100%" alt="The console playing two tracks: the waveforms run, the jog wheels turn, a channel fader goes down and up"></p>

## What works

- **Decks and mixer**: Both decks, EQ, faders, Beat FX, Sound Color FX, pads, loops, slip and sync. The jog wheels turn and show the cover art.
- **USB drives**: Drives prepared with rekordbox, straight from the computer. Hot cues, memory cues, history, settings and recordings are written back, and a copy of every file is kept before it is changed.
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
| **Windows** 10 (2004) or 11, x64 | `windows-x64.exe` | Needs WSL, a part of Windows; the emulator tells you if it is missing. [Guide](docs/windows.md) |
| **Ubuntu, Debian, Mint** | `linux-amd64.deb`, `linux-arm64.deb` | Kernel 6.7 or later. Best with a Chromium-family browser. [Guide](docs/linux.md) |
| **Fedora, openSUSE** | `linux-amd64.rpm`, `linux-arm64.rpm` | As above |
| **macOS** 13 or later | `macos-arm64.dmg` (Apple silicon), `macos-x86_64.dmg` (Intel) | Experimental. [Guide](docs/macos.md) |

The installers are not signed, so Windows and macOS ask for confirmation the first time. You can check them with `SHA256SUMS.txt`.

## First start

<img src="docs/setup.webp" width="420" align="right" alt="The first page: it asks for the firmware update and the key">

The emulator asks for two files, once:

1. **The firmware update 1.20**, `XDJRX3.UPD` or the `.zip` that contains it, from the manufacturer's support site.
2. **The firmware key**, a text file usually called `aes256.key`. It is not included, and please do not ask for it or post it here.

They are read on your computer and never leave it. A few seconds later the console starts.

<br clear="right">

## Using it

<p align="center"><img src="docs/window.webp" width="100%" alt="The emulator's window: menus and tools at the top, the console, and on the right the list of the controls"></p>

- **Insert a drive**: click a USB port of the console and choose one of the computer's drives, or the folder `USB1` or `USB2` in *Documents/XDJ-RX3 Emulator*.
- **Eject it**: hold **USB STOP**, as on the real one.
- **Mouse and keyboard**: the question mark in the toolbar lists all the controls.
- **Language**: English and Italian, following the computer. [A new language is one table](bridge/i18n.js).

## How it works

The firmware's player is an ARM Linux program. The *engine*, a small Ubuntu, runs it with QEMU in a file system made from your update file, and gives
it stand-ins for the devices a computer does not have. A bridge carries screen, sound and lamps to the page, and your controls back.

```mermaid
flowchart TB
  usb[("USB drives")] <--> bridge
  subgraph engine["Engine: a small Ubuntu"]
    player["The firmware's player,<br>under QEMU"] <--> bridge["Bridge"]
  end
  bridge -- "screen, sound, lamps" --> console["The drawn console"]
  console -- "keys, faders, jogs, touch" --> bridge
```

Windows, Linux and macOS each have a thin program around the same engine. The details, and how to build everything, are in
[docs/architecture.md](docs/architecture.md).

## Taking part

Bug reports, translations and fixes are welcome: [CONTRIBUTING.md](CONTRIBUTING.md) says how. Reports from people who use it on a Mac are
especially useful.

## Thanks

- [nanocodium/xdj-rx3-emu](https://github.com/nanocodium/xdj-rx3-emu), which showed that the player runs under QEMU and wrote the first shims
- [NTSR-Division/cdj3k-emu](https://github.com/NTSR-Division/cdj3k-emu), the model for how such a project should be offered to people

## Legal

Our code is under the [MIT license](LICENSE); what comes with it is listed in [NOTICE](NOTICE). This project is independent: it is not affiliated with or
endorsed by AlphaTheta. Pioneer DJ, rekordbox and XDJ are trademarks of their owners.
