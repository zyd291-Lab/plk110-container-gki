#!/usr/bin/env bash
# Fetch just the x86-64 host compiler, matching host sysroot and Rust sources.
# Run in a fresh work/ from prepare.sh. No mutable branch or Kbuild overrides.
set -euo pipefail
rev=5c78b1e636b2bf68d46a6980437590fddca64147
sub=linux-x86/1.82.0.p2
tree=94ac5b5f1377b32edbde5359d17a7994a80363b1
mkdir rust-p2
cd rust-p2
git init -q
git remote add upstream https://android.googlesource.com/platform/prebuilts/rust
git config remote.upstream.promisor true
git config remote.upstream.partialclonefilter blob:none
for attempt in 1 2 3; do
  if timeout 180 git -c protocol.version=2 fetch -q --no-tags --depth=1 --filter=blob:none upstream "$rev"; then break; fi
  if [[ $attempt == 3 ]]; then exit 1; fi
  sleep $((5 * attempt))
done
[[ $(git rev-parse FETCH_HEAD) == "$rev" && $(git rev-parse "$rev:$sub") == "$tree" ]]
for attempt in 1 2 3; do
  if timeout 300 git checkout -q "$rev" -- "$sub/bin/rustc" "$sub/bin/rustdoc" \
    "$sub/lib64" "$sub/lib/*.so" "$sub/lib/rustlib/x86_64-unknown-linux-gnu" \
    "$sub/lib/rustlib/src/rust"; then break; fi
  if [[ $attempt == 3 ]]; then exit 1; fi
  sleep $((5 * attempt))
done
[[ -x $sub/bin/rustc && -s $sub/lib/rustlib/src/rust/library/core/src/lib.rs ]]
[[ -s $sub/lib/librustc_driver-5bb1ae3fb3c17f81.so ]]
printf 'AOSP prebuilts/rust %s %s tree %s\n' "$rev" "$sub" "$tree" > ../rust-p2.txt
