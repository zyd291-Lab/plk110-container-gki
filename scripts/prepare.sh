#!/usr/bin/env bash
set -euo pipefail
root=$(pwd)
source scripts/profile.sh
mkdir -p work dist
[[ ! -e work/common ]] || { echo "Use a fresh build directory"; exit 1; }
cd work
rev=5fd39602326ec050bf53ae07528e1fe1ecefb531
tree=b34ba95b87be27e889c4e90818ed9b638347f226
# Overlap verified release downloads with the shallow clone.
(
  base=https://github.com/cctv18/oneplus_sm8650_toolchain/releases/download/LLVM-Clang19-r536225
  pids=()
  while read -r hash zip; do
    curl --proto '=https' --proto-redir '=https' -fLsS --retry 3 --max-time 300 "$base/$zip" -o "$zip" &
    pids+=("$!")
  done < "$root/config/tools.sha256"
  for pid in "${pids[@]}"; do wait "$pid"; done
) &
downloads=$!
if [[ ${RUST_PACK:-legacy} == p2 ]]; then
  bash "$root/scripts/rust-p2.sh" &
  p2_download=$!
fi
git init -q common
for repo in cctv18/android_gki_kernel_common TheGreatEclipse/android_kernel_spinel; do
  if git -C common fetch -q --no-tags --depth=1 "https://github.com/$repo.git" "$rev"; then break; fi
done
[[ $(git -C common rev-parse 'FETCH_HEAD^{tree}') == "$tree" ]]
git -C common checkout -q --detach "$rev"
[[ $(git -C common rev-parse HEAD) == "$rev" ]]
grep -qx 'KMI_GENERATION=6' common/build.config.constants
grep -qx 'CLANG_VERSION=r536225' common/build.config.constants
printf '%s\n' "$repo" "$rev" "$tree" > ../dist/source.txt
printf '%s\n' "$PROFILE" > ../dist/profile.txt
for patch in "${patches[@]}"; do
  git -C common apply --check --whitespace=error "$root/$patch"
  git -C common apply --whitespace=error "$root/$patch"
  (cd "$root" && sha256sum "$patch") >> ../dist/source.txt
done
if [[ $PROFILE == ct11bp || $PROFILE == ct11p || $patch_profile == ct11bpx ]]; then
  python3 "$root/tools/pids_access.py" common
fi
if [[ $PROFILE == ct8fp || $PROFILE == ct8bp || $PROFILE == ct9* || $PROFILE == ct10* || $PROFILE == ct11bp || $patch_profile == ct11bpx ]]; then
  if git -C common grep -nE '(\.|->)hooks_bridge([^[:alnum:]_]|$)' -- include net; then
    echo 'Stale embedded bridge hook lookup' >&2; exit 1
  else
    [[ $? == 1 ]] || exit 1
  fi
fi
if [[ ${RUST_PACK:-legacy} == p2 ]]; then
  grep -Fxq 'RUSTC_VERSION=1.82.0.p2' common/build.config.constants
  wait "$p2_download"
fi
wait "$downloads"
sha256sum -c "$root/config/tools.sha256"
unzip -q clang-r536225.zip -d clang19
unzip -q rust.zip -d rust
unzip -q build-tools.zip
rm -f clang-r536225.zip rust.zip build-tools.zip
ls -ld clang19/bin/clang rust/bin/rustc build-tools/bin
cd common
python3 "$root/scripts/kmi.py"
