#!/usr/bin/env bash
# vm-boot.sh - boots the disk made for macOS the way the app does, with QEMU in place of Virtualization.framework, and asks the engine for
# its status through the vsock. Needs root (vhost-vsock), qemu-system-x86 and virtiofsd.
#   vm-boot.sh <folder with vmlinuz and engine.img>
set -euo pipefail
VM="$(realpath "${1:?}")"; T="$(mktemp -d)"; cd "$T"
modprobe vhost_vsock; mkdir user host volumes; echo '[]' > host/volumes.json; truncate -s 16G data.img
trap 'kill $(jobs -p) 2>/dev/null || true; wait || true; rm -rf "$T"' EXIT
D=(); for t in user host volumes; do
  /usr/libexec/virtiofsd --socket-path="$T/$t.sock" --shared-dir="$T/$t" --sandbox none > $t.log 2>&1 &
  D+=(-chardev "socket,id=$t,path=$T/$t.sock" -device "vhost-user-fs-pci,chardev=$t,tag=$t")
done; sleep 1
KVM=$([[ -e /dev/kvm ]] && echo "-enable-kvm -cpu host" || echo "-cpu max")
qemu-system-x86_64 $KVM -smp 2 -m 2G -object memory-backend-memfd,id=mem,size=2G,share=on -numa node,memdev=mem -nographic -nodefaults -no-reboot -serial "file:$T/console.log" \
  -kernel "$VM/vmlinuz" -append "console=ttyS0 root=/dev/vda ro quiet init=/opt/rx3/engine/vm-init.sh rx3.port=4480 rx3.utc=60" \
  -drive "file=$VM/engine.img,format=raw,if=virtio,readonly=on" -drive "file=data.img,format=raw,if=virtio" -device vhost-vsock-pci,guest-cid=33 "${D[@]}" &
Q=$!
python3 - <<'P' || { cat console.log; exit 1; }
import json, socket, time
def ask(method, path):
    s = socket.socket(socket.AF_VSOCK, socket.SOCK_STREAM); s.settimeout(5); s.connect((33, 4480))
    s.sendall(f"{method} {path} HTTP/1.1\r\nHost: localhost:4480\r\nContent-Length: 0\r\nConnection: close\r\n\r\n".encode())
    data = b""
    while piece := s.recv(65536):
        data += piece
    return data.split(b"\r\n\r\n", 1)[1]
t0 = time.time()
while True:
    try:
        status = json.loads(ask("GET", "/api/status")); break
    except OSError:
        if time.time() - t0 > 60: raise SystemExit("no answer")
        time.sleep(.2)
print(f"answered after {time.time() - t0:.1f} s:", status)
assert status["setup"] and b"Set up the console" in ask("GET", "/")
print("stop:", ask("POST", "/api/stop"))
P
t0=$(date +%s%N); for _ in $(seq 100); do kill -0 $Q 2>/dev/null || break; sleep .1; done
echo "off after $(( ($(date +%s%N) - t0) / 1000000 )) ms"; echo "--- console"; cat console.log; echo "---"
if kill -0 $Q 2>/dev/null; then echo "the machine does not switch off"; cat console.log; exit 1; fi
ls user; [[ -d user/USB1 && -d user/Backups ]]; echo "switched off by itself; the shared folder works"
