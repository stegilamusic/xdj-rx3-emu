# Windows

Windows 10 version 2004 or later, or Windows 11, on a 64-bit Intel or AMD computer. About 2 GB of free space, 3.5 GB if WSL is missing.

**SmartScreen.** The installer is not signed. If Windows shows “Windows protected your PC”, choose *More info*, then *Run anyway*. Check the file against
`SHA256SUMS.txt` in the release first.
An antivirus may also hold a program it has never seen for a minute or two, or say that access is denied: wait for it to finish, then open the file again.

**WSL.** The engine runs on Windows Subsystem for Linux, version 2, in a distribution of its own called `xdj-rx3-emulator`. Your other distributions are
not touched. If WSL is missing, the installer puts it in, without downloading anything: Windows asks for permission, and at the end the computer has to be
restarted; then the emulator opens by itself. The package is Microsoft's own, [version 3.0.5](https://github.com/microsoft/WSL/releases/tag/3.0.5), with its
signature checked. If you say no, the emulator offers it again when you open it. By hand, from a terminal opened as administrator:
`wsl --install --no-distribution`. It needs the processor's virtualization, which on some computers has to be turned on in the BIOS or UEFI settings: the
installer tells you if it is off. A silent installation (`/VERYSILENT`) puts WSL in only when run as administrator, and restarts the computer unless you add
`/NORESTART`.

**Sound.** In *Settings*, *Direct sound* gives the lowest delay: it uses the ASIO driver of the card's maker if there is one, otherwise WASAPI in exclusive mode.
Other programs are silent while the console plays. Turned off, the card is shared.

**Where things are**

| | |
|---|---|
| Tracks for the ports, backups | `Documents\XDJ-RX3 Emulator` |
| The console (made from your firmware), log | `%LOCALAPPDATA%\XDJ-RX3 Emulator` |

**Removing it.** From *Settings, Apps*. It asks whether to delete the console too; the Documents folder is never deleted. WSL stays, because
other programs may use it.

**To start again from the firmware**, close the emulator and run `wsl --unregister xdj-rx3-emulator`. This also deletes the changes not yet written to a drive.
