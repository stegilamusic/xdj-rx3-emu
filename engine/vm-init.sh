#!/bin/bash
# vm-init.sh - process 1 of the virtual machine in which the engine runs on macOS. It mounts what there is and starts run.sh; when that
# ends, the machine is switched off. No network: the app reaches the engine through a vsock.
#   disks     vda the engine, read-only; vdb the console's data, formatted the first time
#   shares    "user" the user's folder, "volumes" /Volumes, "host" what the app writes for the engine (volumes.json)
#   kernel    rx3.port=<n> rx3.utc=<minutes>
export PATH=/usr/sbin:/usr/bin:/sbin:/bin HOME=/root LANG=C.UTF-8
finish() { echo "switching off"; sync; umount /data 2>/dev/null; python3 -I -c 'import ctypes; ctypes.CDLL(None).reboot(0x4321fedc)'; echo o > /proc/sysrq-trigger; sleep 5; }
trap finish EXIT
set -e
mount -t proc proc /proc; mount -t sysfs sysfs /sys
mountpoint -q /dev || mount -t devtmpfs devtmpfs /dev
mkdir -p /dev/pts /dev/shm; mount -t devpts devpts /dev/pts; mount -t tmpfs tmpfs /dev/shm
mount -t tmpfs tmpfs /run; mount -t tmpfs tmpfs /tmp
for m in overlay binfmt_misc virtiofs vmw_vsock_virtio_transport virtio_rng; do modprobe -q $m || echo "no module $m"; done
python3 -I -c 'import fcntl, socket, struct; s = socket.socket(); r = struct.pack("16sH14x", b"lo", 0x41); fcntl.ioctl(s, 0x8914, r)'      # loopback up
opt() { sed -n "s/.*\brx3\.$1=\([^ ]*\).*/\1/p" /proc/cmdline; }

[[ $(blkid -o value -s TYPE /dev/vdb) == ext4 ]] || mkfs.ext4 -q -L rx3-data /dev/vdb
e2fsck -p /dev/vdb > /dev/null || [[ $? -lt 4 ]]
mount -o noatime /dev/vdb /data
mount -t virtiofs user /user; mount -t virtiofs host /host || true; mount -t virtiofs volumes /volumes || true

export RX3_HOME=/data RX3_USER=/user RX3_HOST=vsock RX3_PORT="$(opt port)" RX3_UTC_MINUTES="$(opt utc)" RX3_VOLUMES=/volumes RX3_VOLUMES_LIST=/host/volumes.json
trap - EXIT
/opt/rx3/engine/run.sh || echo "engine stopped ($?)"
finish
