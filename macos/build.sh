#!/usr/bin/env bash
# build.sh - builds the macOS app and its disk image. Runs on a Mac with Xcode's command line tools.
#   macos/build.sh <arm64|x86_64> <folder with vmlinuz and engine.img>
# The app is signed "ad hoc": it runs, but macOS asks for confirmation the first time (docs/macos.md).
set -euo pipefail
ARCH="${1:?usage: $0 <arm64|x86_64> <folder with vmlinuz and engine.img>}" VM="${2:?}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)" V="$(cat "$(dirname "$0")/../VERSION")"
APP="$ROOT/build/macos/XDJ-RX3 Emulator.app"
rm -rf "$ROOT/build/macos"; mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources/en.lproj" "$APP/Contents/Resources/it.lproj" "$ROOT/dist"
swiftc -O -target "$ARCH-apple-macos13.0" -framework AppKit -framework WebKit -framework Virtualization -o "$APP/Contents/MacOS/XDJ-RX3 Emulator" "$ROOT/macos/main.swift"
sed "s/@VERSION@/$V/" "$ROOT/macos/Info.plist" > "$APP/Contents/Info.plist"
cp "$VM/vmlinuz" "$VM/engine.img" "$ROOT/LICENSE" "$ROOT/NOTICE" "$APP/Contents/Resources/"
[[ ! -f $ROOT/build/icons/app.icns ]] || cp "$ROOT/build/icons/app.icns" "$APP/Contents/Resources/"
codesign --force --sign - --entitlements "$ROOT/macos/app.entitlements" "$APP"
codesign --verify --strict "$APP"
mkdir "$ROOT/build/macos/dmg"; cp -R "$APP" "$ROOT/build/macos/dmg/"; ln -s /Applications "$ROOT/build/macos/dmg/Applications"
hdiutil create -quiet -volname "XDJ-RX3 Emulator" -srcfolder "$ROOT/build/macos/dmg" -format ULFO -ov "$ROOT/dist/XDJ-RX3-Emulator-$V-macos-$ARCH.dmg"
ls -lh "$ROOT/dist"
