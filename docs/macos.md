# macOS

macOS 13 or later, Apple silicon or Intel. **Experimental**: the app is built and its engine is tested automatically, but nobody has used it for long on a
real Mac yet. Reports are welcome.

**Opening it.** The app is not notarised by Apple. The first time macOS refuses to open it: go to *System Settings, Privacy & Security*, scroll down and
choose *Open Anyway*.

**How it runs.** The engine is a small virtual machine made with Apple's Virtualization framework. It has no network; the app carries its connections. macOS asks
permission for two folders: *Documents*, where the tracks for the ports and the backups are, and *removable volumes*, to read and write your USB drives.

**Where things are**: tracks and backups in *Documents/XDJ-RX3 Emulator*; the console and the log in `~/Library/Application Support/XDJ-RX3 Emulator`. Delete that
folder to start again from the firmware.
