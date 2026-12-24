#!/usr/bin/env bash
# build.sh - builds the Linux packages. Runs on Ubuntu, with nfpm, a C compiler for the target and Pillow's icons in build/icons.
#   linux/build.sh <amd64|arm64> <engine.tar.gz>
set -euo pipefail
ARCH="${1:?usage: $0 <amd64|arm64> <engine.tar.gz>}" ENGINE="${2:?}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)" T="$ROOT/build/linux-$ARCH"; export VERSION ARCH TREE="$T"; VERSION="$(cat "$ROOT/VERSION")"
CC=$([[ $ARCH == "$(dpkg --print-architecture)" ]] && echo gcc || { [[ $ARCH == arm64 ]] && echo aarch64-linux-gnu-gcc || echo x86_64-linux-gnu-gcc; })
rm -rf "$T"; L="$T/usr/lib/xdj-rx3-emulator"; mkdir -p "$L/engine" "$ROOT/dist"
$CC -O2 -Wall -static -s -o "$L/rx3-ns" "$ROOT/linux/rx3-ns.c"
tar -xzf "$ENGINE" -C "$L/engine" --no-same-owner --exclude='dev/*' --exclude='./dev/*'
chmod -R u+rwX,go+rX "$L/engine"                       # any user must be able to read it; nothing in it is secret
for d in dev proc run tmp data user host; do mkdir -p "$L/engine/$d"; done
install -Dm755 "$ROOT/linux/xdj-rx3-emulator" "$T/usr/bin/xdj-rx3-emulator"
install -Dm644 "$ROOT/linux/xdj-rx3-emulator.desktop" "$T/usr/share/applications/xdj-rx3-emulator.desktop"
install -Dm644 "$ROOT/build/icons/app.png" "$T/usr/share/icons/hicolor/512x512/apps/xdj-rx3-emulator.png"
for f in LICENSE NOTICE; do install -Dm644 "$ROOT/$f" "$T/usr/share/doc/xdj-rx3-emulator/$f"; done
cd "$ROOT"
for kind in deb rpm; do nfpm package -f linux/nfpm.yaml -p $kind -t "dist/XDJ-RX3-Emulator-$VERSION-linux-$ARCH.$kind"; done
install -Dm644 linux/apparmor.profile "$T/usr/share/doc/xdj-rx3-emulator/apparmor.profile"
tar -C "$T" --owner=0 --group=0 -czf "dist/XDJ-RX3-Emulator-$VERSION-linux-$ARCH.tar.gz" --transform "s,^\./,xdj-rx3-emulator-$VERSION/," ./usr/bin ./usr/lib ./usr/share
ls -lh dist
