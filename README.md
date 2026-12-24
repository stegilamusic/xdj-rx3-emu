# XDJ-RX3 Emulator

The original firmware of the Pioneer DJ XDJ-RX3, running on a computer: the real screens, the real browser, the real audio engine, with the
whole console drawn around them. For Windows, Linux and macOS.

**No firmware and no key are included.** You bring your own copy of the update file, version 1.20, and the key that opens it.

*[Leggi in italiano](README.it.md)*

![The console, switched off](docs/console.png)

## What works

- Both decks, the mixer, Beat FX, Sound Color FX, pads, loops, slip, sync, jog wheels and their displays with the cover art
- USB drives prepared with rekordbox, straight from the computer; hot cues, memory cues, history, settings and recordings are written back,
  and a copy of every file is kept before it is changed
- The screen at 60 frames per second, with touch; double click or `Z` to enlarge it
- Sound: on Windows through ASIO or WASAPI, about 10 ms; on the other systems through the window
- The console can be switched off and on, and starts with its own boot screen

Not there: Serato, PRO DJ LINK, microphones and inputs, a separate output for the headphones (you choose whether to hear the master or the cue),
MIDI controllers.

## Install

Get the file for your system from the [releases](https://github.com/stegilamusic/xdj-rx3-emu/releases).

| System | File | Notes |
|---|---|---|
| Windows 10 (2004) or 11, x64 | `…-windows-x64.exe` | Needs WSL, a part of Windows; the emulator tells you if it is missing. [More](docs/windows.md) |
| Ubuntu, Debian, Mint | `…-linux-amd64.deb`, `…-linux-arm64.deb` | Kernel 6.7 or later. Best with a Chromium-family browser. [More](docs/linux.md) |
| Fedora, openSUSE | `…-linux-amd64.rpm`, `…-linux-arm64.rpm` | As above |
| macOS 13 or later | `…-macos-arm64.dmg` (Apple silicon), `…-macos-x86_64.dmg` (Intel) | Experimental. [More](docs/macos.md) |

The installers are not signed, so Windows and macOS ask for confirmation the first time.

## First start

The emulator asks for two files, once:

1. **The firmware update 1.20**, `XDJRX3.UPD` or the `.zip` that contains it, from the manufacturer's support site.
2. **The firmware key**, a text file usually called `aes256.key`. It is not included, and please do not ask for it or post it here.

They are read on your computer and never leave it. A few seconds later the console starts.

## Using it

Click a USB port of the console to insert a drive, or the folder `USB1` or `USB2` in *Documents/XDJ-RX3 Emulator*; hold **USB STOP** to eject it, as
on the real one. The question mark in the toolbar lists the mouse and keyboard controls. The interface is in English and Italian;
[a new language is one table](bridge/i18n.js).

## How it works

The firmware's player is an ARM Linux program. The *engine*, a small Ubuntu, runs it with QEMU's user mode in a chroot made from the update file,
and gives it stand-ins for the devices a computer does not have. A bridge written in Python and C carries screen, sound and lamps to a page and
the controls back. Each system has a thin program around the same engine: [docs/architecture.md](docs/architecture.md).

## Thanks

- [nanocodium/xdj-rx3-emu](https://github.com/nanocodium/xdj-rx3-emu), which showed that the player runs under QEMU and wrote the first shims
- [NTSR-Division/cdj3k-emu](https://github.com/NTSR-Division/cdj3k-emu), the model for how such a project should be offered to people

## Legal

Our code is under the [MIT licence](LICENSE); what comes with it is listed in [NOTICE](NOTICE). This project is independent: it is not affiliated with or
endorsed by AlphaTheta. Pioneer DJ, rekordbox and XDJ are trademarks of their owners.
