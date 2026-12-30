- **Mods on a USB drive start, as on the real console.** A drive with a file `autoexec.bin` starts it when you insert it: the console starts again with the mod, which stays on until you switch the console off. Hold SHIFT while you insert the drive to leave it out. It is a program: insert only drives you trust.
- **A steady 60 frames per second, with both decks playing.** The screen went through three conversions for every frame, and the processor could not always keep up: the picture slowed down and the sound with it. Now it is drawn once, as the console does.
- **The sound no longer speeds up after a hitch.** When the computer was busy for a moment, the music ran to make up for it, then jumped. Now the pace stays the same.
- **The sound holds even when the computer is busy.** The part that takes most of its time, the ARM interpreter, does the same calculations in about half the time (Windows, Linux x64 and Intel Macs).
- **The window takes about half the processor.** Rings, meters and lamps are left to the graphics card.
- **Windows: the installer puts in Windows Subsystem for Linux if it is missing.** Before, the emulator stopped at the first start and asked you to install it. Windows asks for permission, then the computer has to be restarted, and the emulator opens by itself. This makes the download larger.
- **A new icon**, the console in white on blue. The start window no longer shows it.

New in 1.0.3:

- **Windows: the window no longer freezes at the start while an antivirus looks at the program.** The console was ready, but its page could come up to half a minute later. Now it opens at once, and the direct sound joins in as soon as the antivirus lets it through. Nothing else changes.

New in 1.0.2:

- **Windows: the new icon shows at once after an update.** With 1.0.1 the desktop and the taskbar could go on showing the old one.

New in 1.0.1:

- **The console's logos.** Pioneer DJ, rekordbox and serato now look as they do on the real console. They are not in the download: the emulator traces them, on your computer, from your own copy of the firmware. The USB ports have their symbol.
- **An icon of its own** for the program and its installer.
- **Windows: the right message when the engine cannot be installed.** Every failure used to say that WSL was missing. Now virtualization turned off, or an antivirus holding the program back, are explained as such.

**Updating:** install over the version you have. Your console, settings and tracks stay. The first start takes a few seconds longer.

You need your own copy of the firmware update 1.20 and its key: neither is included. See the README for what works and how to install.

- **Windows** 10/11 x64: `.exe`
- **Linux** x64 and ARM64, kernel 6.7 or later: `.deb`, `.rpm`, `.tar.gz`
- **macOS** 13 or later, Apple silicon and Intel: `.dmg` (experimental)

The files are not signed: check them with `SHA256SUMS.txt`. An antivirus may hold the Windows installer back, or close it before it has installed anything; the version you have then stays as it is.
