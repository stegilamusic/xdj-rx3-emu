# The engine: a small Ubuntu with everything the emulator needs, except the firmware. It is unpacked into a WSL distribution on Windows,
# next to the launcher on Linux and into a disk image on macOS; nobody runs it with Docker, which is only used to build it.
#   docker buildx build -f engine/Dockerfile --platform linux/amd64 --output type=tar,dest=engine-amd64.tar .
FROM --platform=$BUILDPLATFORM ubuntu:24.04 AS arm
RUN apt-get update && apt-get install -y --no-install-recommends gcc-arm-linux-gnueabi libc6-dev-armel-cross
COPY shims /src/shims
COPY bridge/rx3rt.c /src/bridge/
COPY engine/build-shims.sh /src/engine/
RUN CC_HOST=true bash /src/engine/build-shims.sh /out && rm -f /out/rx3rt.so

FROM ubuntu:24.04 AS native
RUN apt-get update && apt-get install -y --no-install-recommends gcc libc6-dev
COPY bridge/rx3rt.c /src/
RUN mkdir /out && gcc -O3 -shared -fPIC -Wall -o /out/rx3rt.so /src/rx3rt.c -lpthread

FROM ubuntu:24.04 AS engine
# qemu 8.2 on purpose: it is the one the emulator is tuned and tested with. Only the ARM interpreter is kept.
RUN apt-get update && apt-get install -y --no-install-recommends python3 python3-pil python3-cryptography bindfs fuse3 kmod \
 && cd /tmp && apt-get download qemu-user-static && dpkg-deb -x qemu-user-static*.deb q \
 && install -Dm755 q/usr/bin/qemu-arm-static /usr/bin/qemu-arm-static \
 && install -Dm644 q/usr/share/doc/qemu-user-static/copyright /usr/share/doc/qemu-user-static/copyright \
 && dpkg-query -W -f '${Package} ${Version}\n' > /usr/share/doc/packages.txt && ls qemu-user-static*.deb >> /usr/share/doc/packages.txt \
 && rm -rf /tmp/* /var/lib/apt/lists/* /var/cache/apt/* /var/log/* /usr/share/man/* /usr/share/locale/* \
 && mkdir -p /data /pc /user /host /volumes
RUN find / -xdev -type f -perm /6000 -exec chmod a-s {} +
COPY engine /opt/rx3/engine
COPY bridge /opt/rx3/bridge
COPY LICENSE NOTICE VERSION /opt/rx3/
COPY --from=arm /out /opt/rx3/lib
COPY --from=native /out /opt/rx3/lib
COPY engine/wsl.conf /etc/wsl.conf
ARG RX3_ID=dev
RUN echo "$RX3_ID" > /opt/rx3/ID && rm -f /opt/rx3/engine/Dockerfile /opt/rx3/engine/build-shims.sh /opt/rx3/engine/wsl.conf /opt/rx3/bridge/rx3rt.c && chmod 755 /opt/rx3/engine/*.sh \
 && python3 -m compileall -q /opt/rx3 && test -x /usr/bin/qemu-arm-static && test -f /opt/rx3/lib/rx3shim.so && test -f /opt/rx3/lib/rx3rt.so

# macOS: the same engine as the disk of a virtual machine, with Ubuntu's kernel and only the modules it needs.
#   docker buildx build -f engine/Dockerfile --target vm --platform linux/arm64 --output type=local,dest=build/vm-arm64 .
FROM engine AS vm-root
RUN apt-get update && apt-get install -y --no-install-recommends e2fsprogs zstd \
 && cd /tmp && image=$(apt-cache depends linux-image-virtual | sed -n 's/.*Depends: \(linux-image-[0-9].*\)/\1/p' | head -1) && v=${image#linux-image-} \
 && apt-get download $image linux-modules-$v && for f in linux-*.deb; do dpkg-deb -x $f k; done && m=$(ls -d k/lib/modules/* k/usr/lib/modules/* 2>/dev/null | head -1) \
 && mkdir -p /kernel /lib/modules/$v && (gzip -dc k/boot/vmlinuz-$v > /kernel/vmlinuz 2>/dev/null || cp k/boot/vmlinuz-$v /kernel/vmlinuz) && cp $m/modules.builtin $m/modules.builtin.modinfo $m/modules.order /lib/modules/$v/ \
 && depmod -b k $v && for n in overlay binfmt_misc virtiofs vmw_vsock_virtio_transport virtio-rng; do modprobe -d k -S $v --show-depends $n | sed -n 's/^insmod \([^ ]*\).*/\1/p'; done | sort -u > list && cat list \
 && while read -r f; do r=${f#*lib/modules/$v/}; install -Dm644 $f /lib/modules/$v/$r; done < list && depmod $v \
 && grep -E '^CONFIG_(VIRTIO_BLK|VIRTIO_PCI|EXT4_FS|VIRTIO_CONSOLE|DEVTMPFS_MOUNT)=' k/boot/config-$v 2>/dev/null || true
RUN test -s /kernel/vmlinuz && find /lib/modules -name 'overlay.ko*' | grep -q . && find /lib/modules -name 'virtiofs.ko*' | grep -q . && find /lib/modules -name 'vmw_vsock_virtio_transport.ko*' | grep -q . \
 && rm -rf /tmp/* /var/lib/apt/lists/* /var/cache/apt/* /var/log/*

FROM --platform=$BUILDPLATFORM ubuntu:24.04 AS vm-disk
RUN apt-get update && apt-get install -y --no-install-recommends e2fsprogs
COPY --from=vm-root / /root-fs
RUN mv /root-fs/kernel /kernel && mkdir -p /out && cp /kernel/vmlinuz /out/ && rm -rf /root-fs/proc /root-fs/sys /root-fs/dev && mkdir /root-fs/proc /root-fs/sys /root-fs/dev \
 && size=$(( $(du -sm /root-fs | cut -f1) * 115 / 100 + 40 )) && mke2fs -q -t ext4 -L rx3-engine -O ^has_journal -E root_owner=0:0 -d /root-fs /out/engine.img ${size}M

FROM scratch AS vm
COPY --from=vm-disk /out /
