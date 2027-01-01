# Sourced by prepare.sh and build.sh, from the repository root.
PROFILE=${PROFILE:-ct0}
fragments=("$root/config/gki.fragment" "$root/config/$PROFILE.fragment")
case "$PROFILE" in
  ct0) ;;
  ct1) fragments+=("$root/config/containers.fragment");;
  *) echo 'Expected ct0 or ct1' >&2; exit 1;;
esac
