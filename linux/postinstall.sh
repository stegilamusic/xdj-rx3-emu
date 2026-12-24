#!/bin/sh
# Ubuntu 23.10 and later need the profile to be loaded; elsewhere the syntax may be unknown and it is not needed.
if [ -f /etc/apparmor.d/xdj-rx3-emulator ]; then
  if [ -e /proc/sys/kernel/apparmor_restrict_unprivileged_userns ] && command -v apparmor_parser >/dev/null; then
    apparmor_parser -r /etc/apparmor.d/xdj-rx3-emulator || true
  elif [ ! -e /etc/apparmor.d/abi/4.0 ]; then
    mkdir -p /etc/apparmor.d/disable && ln -sf ../xdj-rx3-emulator /etc/apparmor.d/disable/xdj-rx3-emulator
  fi
fi
command -v update-desktop-database >/dev/null && update-desktop-database -q /usr/share/applications || true
command -v gtk-update-icon-cache >/dev/null && gtk-update-icon-cache -q /usr/share/icons/hicolor || true
exit 0
