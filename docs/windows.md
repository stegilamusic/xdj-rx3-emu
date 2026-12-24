# Windows

Windows 10 version 2004 or later, or Windows 11, on a 64-bit Intel or AMD computer. About 2 GB of free space.

**SmartScreen.** The installer is not signed. If Windows shows “Windows protected your PC”, choose *More info*, then *Run anyway*. Check the file against
`SHA256SUMS.txt` in the release first.
An antivirus may also hold a program it has never seen for a minute or two, or say that access is denied: wait for it to finish, then open the file again.

**WSL.** The engine runs on Windows Subsystem for Linux, version 2, in a distribution of its own called `xdj-rx3-emulator`. Your other distributions are
not touched. If WSL is missing, the emulator offers to install it: Windows asks for permission, then the computer must be restarted. By hand, from a
terminal opened as administrator: `wsl --install --no-distribution`. It needs the processor's virtualization, which on some computers has to be turned on in
the BIOS or UEFI settings.

**Sound.** In *Settings*, *Direct sound* gives the lowest delay: it uses the ASIO driver of the card's maker if there is one, otherwise WASAPI in exclusive mode.
Other programs are silent while the console plays. Turned off, the card is shared.

**Where things are**

| | |
|---|---|
| Tracks for the ports, backups | `Documents\XDJ-RX3 Emulator` |
| The console (made from your firmware), log | `%LOCALAPPDATA%\XDJ-RX3 Emulator` |

**Removing it.** From *Settings, Apps*. It asks whether to delete the console too; the Documents folder is never deleted.

**To start again from the firmware**, close the emulator and run `wsl --unregister xdj-rx3-emulator`. This also deletes the changes not yet written to a drive.
