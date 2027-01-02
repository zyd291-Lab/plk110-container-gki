#!/usr/bin/env bash
set -euo pipefail
root=$(pwd); dist=$root/dist; work=$root/work
source scripts/profile.sh
[[ $(cat "$dist/profile.txt") == "$PROFILE" ]]
export PATH="$work/rust/bin:$work/build-tools/bin:$work/clang19/bin:$PATH"
if [[ $PROFILE == ct10* || $PROFILE == ct11* ]]; then
  [[ ${RUST_PACK:-legacy} == p2 && ${RUST_ID_MODE:-native} == kleaf ]] || {
    echo 'CT10/CT11 require the p2 toolchain with Kleaf identity' >&2; exit 1;
  }
fi
case ${RUST_PACK:-legacy} in
  legacy) ;;
  p2)
    rust_p2="$work/rust-p2/linux-x86/1.82.0.p2"
    export PATH="$rust_p2/bin:$PATH"
    [[ $(command -v rustc) == "$rust_p2/bin/rustc" ]]
    [[ $(rustc --print sysroot) == "$rust_p2" ]]
    [[ $(rustc -V) == *'(Android Rust Toolchain version linux-glibc-15545352)' ]]
    ;;
  *) echo 'Unknown Rust toolchain' >&2; exit 1;;
esac
# Match the stable crate identity policy of Kleaf, without changing rustc -V,
# the kernel release, module version records, or symbol matching rules.
# kernel/build 72896261a1612d43fc2fa4c7788fd3ecddbed8d3, kleaf/impl/kernel_env.bzl
case ${RUST_ID_MODE:-native} in
  native) [[ ! -v RUSTC_FORCE_RUSTC_VERSION ]] ;;
  kleaf)
    [[ ${RUST_PACK:-legacy} == p2 && ! -v RUSTC_FORCE_RUSTC_VERSION ]]
    native_version=$(rustc -V)
    export RUSTC_FORCE_RUSTC_VERSION=rustc-android
    [[ $(rustc -V) == "$native_version" ]]
    ;;
  *) echo 'Unknown Rust identity mode' >&2; exit 1;;
esac
export LIBCLANG_PATH="$work/clang19/lib" RUSTC=rustc BINDGEN=bindgen
export ARCH=arm64 LLVM=1 LLVM_IAS=1 CROSS_COMPILE=aarch64-linux-gnu-
export LOCALVERSION='' KBUILD_GENDWARFKSYMS_STABLE=1 KBUILD_BUILD_USER=plk110 KBUILD_BUILD_HOST=github-actions
# Rust inline helpers pass KBUILD_CFLAGS to Clang for already-preprocessed LLVM IR.
# Keep preprocessing-only flags out of that step; map both debug and macro paths.
export KCFLAGS="-fdebug-prefix-map=$work=."
export KCPPFLAGS="-fmacro-prefix-map=$work=. -D__ANDROID_COMMON_KERNEL__"
cd "$work/common"
jobs=$(nproc)
args=(-j"$jobs" O=out)
if [[ -n ${CCACHE_DIR:-} ]]; then
  # Cache only C/assembly compiler invocations; never restore out/ or keys.
  # The archive was verified during prepare. Avoid hashing clang for each file.
  export CCACHE_COMPILERCHECK="string:$(sha256sum < "$root/config/tools.sha256" | cut -d' ' -f1)"
  args+=("CC=ccache clang")
fi
kmake() { make "${args[@]}" "$@"; }
if [[ $1 == config ]]; then
  { clang --version; ld.lld --version; rustc -V; bindgen --version; pahole --version; } | tee "$dist/toolchain.txt"
  grep -q 'r536225' "$dist/toolchain.txt"; grep -q 'rustc 1.82' "$dist/toolchain.txt"
  if [[ ${RUST_PACK:-legacy} == p2 ]]; then
    cat "$work/rust-p2.txt" | tee -a "$dist/toolchain.txt"
    grep -Fxq 'bindgen 0.69.5' "$dist/toolchain.txt"
    if [[ ${RUST_ID_MODE:-native} == kleaf ]]; then
      echo "RUSTC_FORCE_RUSTC_VERSION=$RUSTC_FORCE_RUSTC_VERSION" | tee -a "$dist/toolchain.txt"
    fi
  fi
  kmake rustavailable
  kmake gki_defconfig
  cp out/.config "$dist/base.config"
  scripts/kconfig/merge_config.sh -m -O out "$dist/base.config" "${fragments[@]}"
  kmake olddefconfig
  # Refresh include/config/auto.conf before reading the release of the merged config.
  kmake syncconfig
  kmake prepare
  cp out/.config "$dist/kernel.config"
  if [[ ${RUST_PACK:-legacy} == p2 ]]; then
    grep -Fxq "CONFIG_RUSTC_VERSION_TEXT=\"$(rustc -V)\"" out/.config
  fi
  scripts/diffconfig "$dist/base.config" out/.config | tee "$dist/changes.txt"
  kmake -s kernelrelease | tee "$dist/release.txt"
  grep -Fqx "6.12.69-android16-6-plk110-$PROFILE-4k" "$dist/release.txt"
  failed=0
  while IFS= read -r line; do
    if ! grep -Fqx "$line" out/.config; then echo "::error::Missing $line"; failed=1; fi
  done < <(grep -hE '^(CONFIG_|# CONFIG_)' "${fragments[@]}")
  python3 "$root/scripts/verify-profile.py" "$PROFILE" out/.config
  case "$PROFILE" in
    ct11bpx|ct11set|ct11recent|ct11svc|ct11tail|ct11priv|ct11fit|ct11frame|ct11gki|ct11oki|ct11ipvs|ct11vlan|ct11edge)
      python3 "$root/tools/service_config.py" "$PROFILE" out/.config ;;
  esac
  exit "$failed"
fi
if [[ $1 == binder ]]; then
  # Use the same out/ as the finished Image. Never export the module or keys.
  diag="$root/binder-report"
  mkdir -p "$diag"
  grep -qx 'CONFIG_ANDROID_BINDER_IPC_RUST=m' out/.config
  grep -qx 'drivers/android/binder/rust_binder' out/protected_module_names_list
  cp "$dist"/{vmlinux.symvers,kernel.config,profile.txt,source.txt,release.txt,toolchain.txt} "$diag/"
  kmake modules >> "$work/make.log" 2>&1 || { tail -60 "$work/make.log"; exit 1; }
  cmp "$dist/kernel.config" out/.config
  cmp "$dist/vmlinux.symvers" out/vmlinux.symvers
  cmp "$dist/Image" out/arch/arm64/boot/Image
  python3 "$root/tools/binder_versions.py" out/drivers/android/binder/rust_binder.ko "$dist/vmlinux.symvers" "$diag"
  (cd "$diag" && sha256sum *.txt kernel.config vmlinux.symvers > SHA256SUMS)
  exit 0
fi
[[ $1 == image ]]
df -h .
kmake Image > "$work/make.log" 2>&1 || { grep -E 'error:|Error [0-9]|ERROR:|not found' "$work/make.log" |tail -40 || :; tail -55 "$work/make.log"; exit 1; }
cp out/vmlinux.symvers "$dist/"
python3 "$root/tools/oplus.py" gki/aarch64/symbols/oplus out/vmlinux.symvers | tee "$dist/oplus-exports.txt"
awk '$2=="module_layout" && $3=="vmlinux" {print $1, $2; ok=1} END{exit !ok}' out/vmlinux.symvers | tee "$dist/layout.txt"
if (( binder_ipc )); then
  # Fail closed if a binderfs helper was trimmed or lost its GPL namespace.
  for sym in rust_binder_is_initial_ipc_ns rust_binder_put_ipc_ns; do
    awk -v sym="$sym" '$2 == sym && $3 == "vmlinux" && $4 == "EXPORT_SYMBOL_GPL" && $5 == "ANDROID_RUST_BINDER_IPC" {ok=1} END {exit !ok}' out/vmlinux.symvers || {
      echo "::error::Missing namespaced Binder helper $sym"; exit 1;
    }
  done
fi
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
case "$PROFILE" in
  ct7s|ct7si) python3 "$root/tools/task_gap.py" Image | tee task-gap.txt;;
esac
lz4 -l -9 -f Image Image.lz4 &
lzpid=$!
gzip -n -6 -c Image > Image.gz
wait "$lzpid"
sha256sum Image* *.config *.symvers *.txt > SHA256SUMS
cat SHA256SUMS
