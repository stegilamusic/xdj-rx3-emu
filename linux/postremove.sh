#!/bin/sh
case "$1" in
  purge|0) rm -f /etc/apparmor.d/disable/xdj-rx3-emulator ;;
esac
exit 0
