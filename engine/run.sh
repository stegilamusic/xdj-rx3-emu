#!/usr/bin/env bash
# run.sh - the engine: the first-start page if there is no console yet, then the console. The same on Windows (WSL), Linux and macOS;
# each has its own way of getting here (windows/, linux/, macos/).
#
#   RX3_HOME           where the console lives                                    /data
#   RX3_USER           the user's folder: USB1, USB2 (tracks), Backups           $RX3_HOME/user
#   RX3_PORT           http://localhost:<port>                                    4480
#   RX3_HOST           address to listen on                                       127.0.0.1
#   RX3_PC_TOKEN       secret shared with the Windows helpers (drives, sound)
#   RX3_VOLUMES        Linux, macOS: folders in which the drives are mounted, separated by ":"
#   RX3_VOLUMES_LIST   macOS: JSON file with what is in them
#   RX3_UTC_MINUTES    minutes to add to UTC, for the names of the backups
set -euo pipefail
APP="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export RX3_HOME="${RX3_HOME:-/data}" RX3_PORT="${RX3_PORT:-4480}" LANG=C.UTF-8 PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
D="$RX3_HOME" U="${RX3_USER:-$RX3_HOME/user}" HOST="${RX3_HOST:-127.0.0.1}" LIB="${RX3_LIB:-$APP/lib}"
mkdir -p "$D" "$U/USB1" "$U/USB2" "$U/Backups" /run

if [[ ! -f $D/console.json || ! -f $D/console/root/pdj/rbp ]]; then
  python3 -I "$APP/engine/setup_server.py" --data "$D" --lib "$LIB" --host "$HOST" --port "$RX3_PORT"
fi
# the emulator may be newer than the console it prepared: its parts go in again, half a second
python3 -I "$APP/engine/provision.py" --refresh --data "$D" --lib "$LIB"

exec python3 -I "$APP/bridge/rx3_web.py" --chroot "$D/console" --log "$D/console.log" --host "$HOST" --port "$RX3_PORT" --rt "$LIB/rx3rt.so" \
  --layers "$D/usb" --memory "$D/ports.json" --copies "$U/Backups" --usb1 "$U/USB1" --usb2 "$U/USB2" --tracks "$D/test-tracks"
