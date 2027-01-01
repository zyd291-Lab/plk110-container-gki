# Sourced by prepare.sh and build.sh, from the repository root.
PROFILE=${PROFILE:-ct0}
fragments=("$root/config/gki.fragment" "$root/config/$PROFILE.fragment")
binder_ipc=0
case "$PROFILE" in
  ct0|ct2|ct3|ct4p|ct4u|ct2b|ct2v|ct2m|ct2i|ct2x|ct3p|ct3d) ;;
  ct5m|ct5s|ct6|ct6f|ct6fs|ct6nat|ct6xt) binder_ipc=1;;
  ct1) binder_ipc=1; fragments+=("$root/config/containers.fragment");;
  *) echo 'Unknown build profile' >&2; exit 1;;
esac
