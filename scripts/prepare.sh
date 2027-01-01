#!/usr/bin/env bash
set -euo pipefail
root=$(pwd)
mkdir -p work dist
cd work
rev=5fd39602326ec050bf53ae07528e1fe1ecefb531
tree=b34ba95b87be27e889c4e90818ed9b638347f226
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
patch=patches/0001-rust-binder-ipc.patch
git -C common apply --check --whitespace=error "$root/$patch"
git -C common apply --whitespace=error "$root/$patch"
(cd "$root" && sha256sum "$patch") >> ../dist/source.txt
base=https://github.com/cctv18/oneplus_sm8650_toolchain/releases/download/LLVM-Clang19-r536225
while read -r hash zip; do
  curl --proto '=https' --proto-redir '=https' -fLsS --retry 3 --max-time 300 "$base/$zip" -o "$zip"
done < "$root/config/tools.sha256"
sha256sum -c "$root/config/tools.sha256"
unzip -q clang-r536225.zip -d clang19
unzip -q rust.zip -d rust
unzip -q build-tools.zip
rm -f clang-r536225.zip rust.zip build-tools.zip
ls -ld clang19/bin/clang rust/bin/rustc build-tools/bin
cd common
python3 "$root/scripts/kmi.py"
