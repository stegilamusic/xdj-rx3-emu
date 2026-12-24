# Ubuntu 23.10 and later: only programs that AppArmor knows may use a user namespace. This one names the emulator's launcher.
abi <abi/4.0>,
include <tunables/global>

profile xdj-rx3-emulator /usr/lib/xdj-rx3-emulator/rx3-ns flags=(unconfined) {
  userns,
  include if exists <local/xdj-rx3-emulator>
}
