# Sourced by prepare.sh and build.sh, from the repository root.
PROFILE=${PROFILE:-ct0}
fragments=("$root/config/gki.fragment" "$root/config/$PROFILE.fragment")
binder_ipc=0
patch_profile=$PROFILE
case "$PROFILE" in
  ct11set|ct11recent|ct11svc|ct11tail|ct11priv|ct11fit|ct11frame|ct11gki|ct11oki|ct11ipvs|ct11vlan|ct11edge) patch_profile=ct11bpx;;
esac
case "$patch_profile" in
  ct0|ct2|ct3|ct4p|ct4u|ct2b|ct2v|ct2m|ct2i|ct2x|ct3p|ct3d|ct7ip|ct7l|ct7b|ct8f|ct8fp|ct8bp|ct9f|ct9e|ct9p|ct9bp|ct10b) ;;
  ct5m|ct5s|ct6|ct6f|ct6fs|ct6nat|ct6xt|ct7|ct7s|ct7i|ct7si|ct10i|ct10ip|ct11r|ct11p|ct11bp|ct11bpx) binder_ipc=1;;
  ct1) binder_ipc=1; fragments+=("$root/config/containers.fragment");;
  *) echo 'Unknown build profile' >&2; exit 1;;
esac
patches=()
if (( binder_ipc )); then patches+=(patches/0001-rust-binder-ipc.patch); fi
case "$patch_profile" in
  ct7s|ct7si) patches+=(patches/0002-aligned-sysvipc.patch);;
esac
case "$patch_profile" in
  ct7ip|ct7i|ct7si|ct10i|ct10ip|ct11r|ct11p|ct11bp|ct11bpx) patches+=(patches/0003-ipvlan-l3s-choice.patch);;
esac
case "$patch_profile" in
  ct8f|ct8fp|ct9f) patches+=(patches/0004-bridge-family-choice.patch);;
esac
case "$patch_profile" in
  ct8fp|ct8bp|ct9f|ct9e|ct9p|ct9bp|ct10b|ct10i|ct10ip|ct11bp|ct11bpx) patches+=(patches/0005-bridge-pernet-table.patch);;
esac
case "$patch_profile" in
  ct9f|ct9bp|ct10b|ct10i|ct10ip|ct11bp|ct11bpx) patches+=(patches/0006-bridge-table-unit.patch);;
esac
case "$patch_profile" in
  ct9e|ct9p|ct9bp|ct10b|ct10i|ct10ip|ct11bp|ct11bpx) patches+=(patches/0007-bridge-extension-order.patch);;
esac
case "$patch_profile" in
  ct9p|ct9bp|ct10b|ct10i|ct10ip|ct11bp|ct11bpx) patches+=(patches/0008-bridge-offset-prefix.patch);;
esac
case "$patch_profile" in
  ct11p|ct11bp|ct11bpx) patches+=(patches/0009-pids-split-storage.patch);;
esac
if [[ $PROFILE == ct11tail || $PROFILE == ct11priv ]]; then patches+=(patches/0010-bridge-tail.patch); fi
if [[ $PROFILE == ct11priv || $PROFILE == ct11fit || $PROFILE == ct11frame || $PROFILE == ct11gki || $PROFILE == ct11oki ]]; then patches+=(patches/0011-pids-private.patch); fi
if [[ $PROFILE == ct11fit || $PROFILE == ct11frame || $PROFILE == ct11gki || $PROFILE == ct11oki ]]; then patches+=(patches/0012-bridge-private.patch); fi
if [[ $PROFILE == ct11frame || $PROFILE == ct11gki || $PROFILE == ct11oki ]]; then patches+=(patches/0013-frame-vutil.patch); fi
if [[ $PROFILE == ct11gki || $PROFILE == ct11oki ]]; then patches+=(patches/0014-android-frame-putil.patch); fi
if [[ $PROFILE == ct11oki ]]; then patches+=(patches/0015-oki-window.patch); fi
