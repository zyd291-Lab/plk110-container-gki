# Sourced by prepare.sh and build.sh, from the repository root.
PROFILE=${PROFILE:-ct0}
fragments=("$root/config/gki.fragment" "$root/config/$PROFILE.fragment")
binder_ipc=0
case "$PROFILE" in
  ct0|ct2|ct3|ct4p|ct4u) ;;
  ct5m|ct5s) binder_ipc=1;;
  ct1) binder_ipc=1; fragments+=("$root/config/containers.fragment");;
  *) echo 'Unknown build profile' >&2; exit 1;;
esac
