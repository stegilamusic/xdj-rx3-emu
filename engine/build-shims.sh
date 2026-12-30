#!/usr/bin/env bash
# build-shims.sh - builds what runs next to the firmware (ARM, soft-float ABI) and the bridge's native part (this machine).
# Only needed to build the engine image; users never run it.
#   build-shims.sh <output folder>
set -euo pipefail
HERE="$(cd "$(dirname "$0")/.." && pwd)"; S="$HERE/shims"; OUT="${1:?usage: $0 <output folder>}"
CC="${ARM_CC:-arm-linux-gnueabi-gcc}"; mkdir -p "$OUT"; T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
SHIM=(-shared -fPIC -O2 -fomit-frame-pointer -fno-builtin -nostdlib -Wall)

# LD_PRELOAD of the player
"$CC" -c -fPIC -O2 -fomit-frame-pointer -fno-builtin -march=armv7-a -marm -mfpu=neon -mfloat-abi=softfp -Wall -o "$T/blit.o" "$S/rx3-blit.c"
"$CC" "${SHIM[@]}" -o "$OUT/rx3shim.so" "$S"/rx3-{dev,pcm,panel,perf,frame,inode,guest}.c "$S"/third_party/nanocodium/{wsl-shim,g2d-shim}.c "$T/blit.o"
# LD_PRELOAD of the firmware's boot animation
"$CC" "${SHIM[@]}" -o "$OUT/rx3-boot.so" "$S/rx3-boot.c"
# Code that patch-player.py puts inside the player: it must not need relocation
"$CC" -O2 -march=armv7-a -marm -fPIC -ffreestanding -fno-builtin -nostdlib -fno-stack-protector -fomit-frame-pointer -c "$S/rx3-clock.c" -o "$T/clock.o"
if arm-linux-gnueabi-readelf -r "$T/clock.o" | grep -q "Relocation section"; then echo "rx3-clock.c needs relocations: it cannot be injected" >&2; exit 1; fi
arm-linux-gnueabi-objcopy -O binary -j .text "$T/clock.o" "$OUT/rx3-clock.bin"
# The bridge's fast paths (screen and sound), for the machine the engine runs on
${CC_HOST:-gcc} -O3 -shared -fPIC -Wall -o "$OUT/rx3rt.so" "$HERE/bridge/rx3rt.c" -lpthread
ls -l "$OUT"
