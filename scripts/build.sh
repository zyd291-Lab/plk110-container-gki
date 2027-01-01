#!/usr/bin/env bash
set -euo pipefail
root=$(pwd); dist=$root/dist; work=$root/work
export PATH="$work/rust/bin:$work/build-tools/bin:$work/clang19/bin:$PATH"
export LIBCLANG_PATH="$work/clang19/lib" RUSTC=rustc BINDGEN=bindgen
export ARCH=arm64 LLVM=1 LLVM_IAS=1 CROSS_COMPILE=aarch64-linux-gnu-
export LOCALVERSION='' KBUILD_GENDWARFKSYMS_STABLE=1 KBUILD_BUILD_USER=plk110 KBUILD_BUILD_HOST=github-actions
# Rust inline helpers pass KBUILD_CFLAGS to Clang for already-preprocessed LLVM IR.
# Keep preprocessing-only flags out of that step; map both debug and macro paths.
export KCFLAGS="-fdebug-prefix-map=$work=."
export KCPPFLAGS="-fmacro-prefix-map=$work=. -D__ANDROID_COMMON_KERNEL__"
cd "$work/common"
kmake() { make -j"$(nproc)" O=out "$@"; }
if [[ $1 == config ]]; then
  { clang --version; ld.lld --version; rustc -V; bindgen --version; pahole --version; } | tee "$dist/toolchain.txt"
  grep -q 'r536225' "$dist/toolchain.txt"; grep -q 'rustc 1.82' "$dist/toolchain.txt"
  kmake rustavailable
  kmake gki_defconfig
  cp out/.config "$dist/base.config"
  scripts/kconfig/merge_config.sh -m -O out "$dist/base.config" "$root"/config/{gki,containers}.fragment
  kmake olddefconfig
  # Refresh include/config/auto.conf before reading the release of the merged config.
  kmake syncconfig
  kmake prepare
  cp out/.config "$dist/kernel.config"
  scripts/diffconfig "$dist/base.config" out/.config | tee "$dist/changes.txt"
  kmake -s kernelrelease | tee "$dist/release.txt"
  grep -qx '6.12.69-android16-6-plk110-ct1-4k' "$dist/release.txt"
  failed=0
  while IFS= read -r line; do
    if ! grep -Fqx "$line" out/.config; then echo "::error::Missing $line"; failed=1; fi
  done < <(grep -hE '^(CONFIG_|# CONFIG_)' "$root"/config/*.fragment)
  exit "$failed"
fi
[[ $1 == image ]]
df -h .
kmake Image > "$work/make.log" 2>&1 || { grep -E 'error:|Error [0-9]|ERROR:|not found' "$work/make.log" |tail -40 || :; tail -55 "$work/make.log"; exit 1; }
cp out/vmlinux.symvers "$dist/"
# Fail closed if a binderfs helper was trimmed or lost its GPL namespace.
for sym in rust_binder_is_initial_ipc_ns rust_binder_put_ipc_ns; do
  awk -v sym="$sym" '$2 == sym && $3 == "vmlinux" && $4 == "EXPORT_SYMBOL_GPL" && $5 == "ANDROID_RUST_BINDER_IPC" {ok=1} END {exit !ok}' out/vmlinux.symvers || {
    echo "::error::Missing namespaced Binder helper $sym"; exit 1;
  }
done
cp out/arch/arm64/boot/Image "$dist/Image"
cp out/abi_symbollist.raw out/protected_module_names_list "$dist/"
cd "$dist"
python3 - <<'PY'
from pathlib import Path
with open('Image','rb') as f:
    hdr = f.read(64)
assert hdr[56:60] == b'ARM\x64' and ((int.from_bytes(hdr[24:32],'little') >> 1) & 3) == 1
print('ARM64/4K Image bytes:', Path('Image').stat().st_size)
PY
lz4 -l -12 -f Image Image.lz4
gzip -n -8 -c Image > Image.gz
sha256sum Image* *.config *.symvers *.txt > SHA256SUMS
cat SHA256SUMS
