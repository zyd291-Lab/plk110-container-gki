#!/usr/bin/env bash
set -euo pipefail
[[ ${GITHUB_ACTIONS:-} == true && -d ${RUNNER_TEMP:?} ]]
case ${PROFILE:?} in ct7i|ct10b|ct10i|ct10ip|ct11r|ct11p|ct11bp|ct11bpx|ct11set|ct11recent|ct11svc|ct11tail|ct11priv|ct11fit|ct11frame|ct11gki|ct11oki|ct11ipvs|ct11vlan|ct11edge) ;; *) exit 2;; esac
release="6.12.69-android16-6-plk110-$PROFILE-4k"
root="$RUNNER_TEMP/guest"
mkdir -p "$root"/{dev,sys,proc}
extra=''
if [[ $PROFILE == ct11gki || $PROFILE == ct11oki ]]; then
  # TTYAMA0 is shared with the guest kernel. Keep warnings and errors, not
  # asynchronous KERN_INFO network teardown messages inside test markers.
  extra='module.sig_enforce=1 loglevel=5'
  if [[ $PROFILE == ct11oki ]]; then
    python3 -B -m vm.oki > "$root/oki.replay"
  fi
  python3 -B -m vm.coloros > "$root/coloros.replay"
  python3 -B -m tools.gki_sample "$root/libarc4.ko"
fi
aarch64-linux-gnu-gcc -std=gnu11 -static -O2 -Wall -Wextra -Werror \
  "-DPROFILE=\"$PROFILE\"" "-DEXPECT_RELEASE=\"$release\"" vm/init.c vm/network.c -lrt -o "$root/init"
(cd "$root" && find . -print0 | cpio --quiet -o -0 --owner=0:0 -H newc | gzip -n -1) >"$RUNNER_TEMP/initrd.gz"
# No host filesystem, block drive, KVM, external interface, monitor, or input.
status=0
timeout --kill-after=8 210 qemu-system-aarch64 -machine virt,gic-version=3 -cpu max \
  -accel tcg -smp 2 -m 1536 -nodefaults -display none -nic none -monitor none \
  -no-reboot -serial stdio -kernel "$RUNNER_TEMP/Image" -initrd "$RUNNER_TEMP/initrd.gz" \
  -append "console=ttyAMA0,115200 earlycon=pl011,0x9000000 rdinit=/init panic=3 $extra" \
  </dev/null >"$RUNNER_TEMP/guest.log" 2>&1 || status=$?
python3 vm/result.py "$PROFILE" "$RUNNER_TEMP/guest.log" "$status"
if [[ $PROFILE == ct11gki || $PROFILE == ct11oki ]]; then
  python3 -B -m tools.kernel_identity "$RUNNER_TEMP/guest.log" "$RUNNER_TEMP/Image"
fi
