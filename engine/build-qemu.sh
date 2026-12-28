#!/usr/bin/env bash
# build-qemu.sh - the engine's ARM interpreter: Ubuntu's qemu-arm-static, and on x86-64 with qemu-fast.c inside. Only needed to build the engine image.
#   build-qemu.sh <output folder> [qemu-check]        with qemu-check (engine/qemu-check.c, for ARM) the results of the two are compared
# The version is always the same: it is the one the emulator is tuned and tested with, and patch-qemu.py knows its addresses.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; OUT="${1:?usage: $0 <output folder> [qemu-check]}"; CHECK="${2:-}"
ARCH="$(dpkg --print-architecture)"; DEB="qemu-user-static_8.2.2+ds-0ubuntu1.20_$ARCH.deb"
mkdir -p "$OUT"; T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT

# Launchpad keeps every version; Ubuntu's archive only the last one. QEMU_DEB: a copy that is already here
if [ -n "${QEMU_DEB:-}" ]; then cp "$QEMU_DEB" "$T/$DEB"
else python3 - "https://launchpad.net/ubuntu/+archive/primary/+files/$DEB" "$T/$DEB" <<'P'
import shutil, sys, time, urllib.request
for left in range(4, -1, -1):
    try:
        with urllib.request.urlopen(sys.argv[1], timeout=60) as r, open(sys.argv[2], "wb") as f:
            shutil.copyfileobj(r, f)
        break
    except OSError as e:
        print(e, file=sys.stderr)
        if not left:
            sys.exit(1)
        time.sleep(10)
P
fi
dpkg-deb -x "$T/$DEB" "$T/q"; STOCK="$T/q/usr/bin/qemu-arm-static"
install -Dm644 "$T/q/usr/share/doc/qemu-user-static/copyright" "$OUT/copyright"; echo "$DEB" > "$OUT/package"

if [ "$ARCH" != amd64 ]; then install -m755 "$STOCK" "$OUT/qemu-arm-static"; exit; fi
for size in -O2 -Os; do                                              # the room is little: if it does not fit, smaller
  "${CC:-gcc}" $size -fPIC -ffreestanding -fno-stack-protector -fcf-protection=none -fno-asynchronous-unwind-tables -Wall -c "$HERE/qemu-fast.c" -o "$T/fast.o"
  if python3 -I "$HERE/patch-qemu.py" "$STOCK" "$T/fast.o" "$T/new"; then break; elif [ $size = -Os ]; then exit 1; fi
done
chmod 755 "$T/new"
if [ -n "$CHECK" ]; then
  "$STOCK" "$CHECK" > "$T/stock.txt"; "$T/new" "$CHECK" > "$T/new.txt"
  test -s "$T/stock.txt"; diff "$T/stock.txt" "$T/new.txt"; echo "$(wc -l < "$T/new.txt") kinds of work, the same results"
fi
install -m755 "$T/new" "$OUT/qemu-arm-static"
