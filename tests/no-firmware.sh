#!/bin/bash
# no-firmware.sh - fails if a file of the firmware, its key or the packages they come from has been added to the repository.
# .gitignore keeps them out by mistake; this also sees the ones added on purpose, and those with another name but too large to be ours.
cd "$(dirname "$0")/.." || exit 1
names='\.(upd|key|cramfs)$|\.tar\.bz2|(^|/)(uimage|rbp|rbp-pi)$|(^|/)(initramfs|pioneerdj_)|xdj-rx3_v[0-9]+.*\.zip$'
bad=$( { git ls-files | grep -iE "$names"; git ls-tree -r -l HEAD | awk -F'\t' '{ split($1, f, " "); if (f[4] > 3000000) print $2 }'; } | sort -u)
[ -z "$bad" ] && { echo "nothing of the firmware here"; exit 0; }
echo "::error::These files must not be in the repository, see CONTRIBUTING.md:"; echo "$bad"; exit 1
