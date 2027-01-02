#!/usr/bin/env bash
# Reproduce the CT11SVC changes in a disposable Git index without a kernel build.
set -euo pipefail
[[ $GITHUB_ACTIONS == true && $RUNNER_ENVIRONMENT == github-hosted ]]
root=$PWD
PROFILE=${KIT:-ct11svc}
[[ $PROFILE == ct11svc || $PROFILE == ct11tail || $PROFILE == ct11fit || $PROFILE == ct11frame || $PROFILE == ct11gki || $PROFILE == ct11oki ]]
source scripts/base.sh
source scripts/profile.sh
out=$root/source-kit
mkdir "$out"
if [[ $PROFILE == ct11fit || $PROFILE == ct11frame || $PROFILE == ct11gki || $PROFILE == ct11oki ]]; then
    # Reuse the verified checkout but never modify its index or working tree.
    repo=$(head -1 dist/source.txt)
    cd work/common
    [[ $(git rev-parse HEAD) == "$rev" && $(git rev-parse 'HEAD^{tree}') == "$tree" ]]
    export GIT_INDEX_FILE="$RUNNER_TEMP/fit.index"
else
    common=$(mktemp -d "$RUNNER_TEMP/kernel.XXXXXXXX")
    git init -q "$common"
    for repo in cctv18/android_gki_kernel_common TheGreatEclipse/android_kernel_spinel; do
        if git -C "$common" fetch --no-tags -q --depth=1 "https://github.com/$repo.git" "$rev"; then
            break
        fi
    done
    cd "$common"
    [[ $(git rev-parse FETCH_HEAD) == "$rev" && $(git rev-parse 'FETCH_HEAD^{tree}') == "$tree" ]]
fi
git read-tree "$rev"
for patch in "${patches[@]}"; do
    git apply --cached --whitespace=error "$root/$patch"
done
patched=$(git write-tree)
[[ $patched != "$tree" ]]
git diff --cached --check "$rev"
git diff --cached --full-index --binary --no-renames "$rev" > "$out/$PROFILE.patch"
git diff --cached --stat "$rev" > "$out/stat.txt"
git read-tree "$rev"
git apply --cached --whitespace=error "$out/$PROFILE.patch"
[[ $(git write-tree) == "$patched" ]]
if [[ $PROFILE == ct11frame || $PROFILE == ct11gki || $PROFILE == ct11oki ]]; then
    # Only checked-in inputs and the verified patched index, never common/out.
    stage=$(mktemp -d "$RUNNER_TEMP/plk110-source.XXXXXXXX")
    mkdir "$stage/common" "$stage/manifest" "$root/full-source"
    git checkout-index --all --prefix="$stage/common/"
    git --work-tree="$stage/common" update-index -q --refresh
    git --work-tree="$stage/common" diff-files --quiet
fi
git apply -R --cached "$out/$PROFILE.patch"
[[ $(git write-tree) == "$tree" ]]
unset GIT_INDEX_FILE
cd "$root"
cp "${fragments[@]}" "$out/"
sha256sum "${patches[@]}" > "$out/inputs.txt"
sed -e "s/ct11svc/$PROFILE/g" -e "s/CT11SVC/${PROFILE^^}/g" -e "s/七份/${#patches[@]} 份/g" scripts/source-kit.md > "$out/README.md"
printf 'repo=%s\nrev=%s\ntree=%s\npatched=%s\nrecipe=%s\n' "$repo" "$rev" "$tree" "$patched" "$(git rev-parse HEAD)" | tee "$out/source.txt"
cd "$out"
sha256sum README.md *.fragment *.txt *.patch > SHA256SUMS
sha256sum -c SHA256SUMS
if [[ $PROFILE == ct11frame || $PROFILE == ct11gki || $PROFILE == ct11oki ]]; then
    cp source.txt inputs.txt "$root/dist/"{kernel.config,toolchain.txt,release.txt} "$stage/manifest/"
    git -C "$root" archive --format=tar --prefix=recipe/ HEAD | tar -xf - -C "$stage"
    cp "$root/BUILD-PLK110.md" "$stage/"
    cd "$root/full-source"
    tar -C "$stage" -cf - BUILD-PLK110.md common recipe manifest | gzip -1 > PLK110-${PROFILE^^}.tar.gz
    sha256sum PLK110-${PROFILE^^}.tar.gz | tee SHA256SUMS
fi
