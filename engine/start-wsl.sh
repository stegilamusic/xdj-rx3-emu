#!/usr/bin/env bash
# start-wsl.sh - starts the engine in its own WSL distribution. Called by the Windows app (windows/app.cs).
#   RX3_USER and the others: see run.sh. The app converts the Windows path (WSLENV, /p).
# The mounts are private: they go away with the emulator. WSL can share the PC's network ("mirrored"), so it only listens on 127.0.0.1.
set -euo pipefail
B=/proc/sys/fs/binfmt_misc
[[ -e $B/register ]] || mount -t binfmt_misc binfmt_misc $B
# windows/pc-drives.ps1 attaches the PC's USB drives in /pc from outside: from there they must get into the private mounts too
mkdir -p /pc
mountpoint -q /pc || mount --bind /pc /pc
mount --make-shared /pc
export RX3_WSL_PORT="${RX3_PORT:-4480}"        # the mark by which ctl.sh knows this emulator's processes
exec unshare --mount --propagation slave "$(dirname "${BASH_SOURCE[0]}")/run.sh"
