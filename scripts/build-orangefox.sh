#!/usr/bin/env bash
set -euo pipefail

usage() {
    echo "Usage: $0 <OrangeFox source root> <OS4.0.8.0 images dir> [output dir]" >&2
    echo "Images dir must contain matching init_boot.img and vendor_boot.img." >&2
}

if [[ $# -lt 2 || $# -gt 3 ]]; then
    usage
    exit 2
fi

repo_root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
source_root=$(realpath -- "$1")
images_dir=$(realpath -- "$2")
output_dir=$(realpath -m -- "${3:-$repo_root/out}")
device_tree="$source_root/device/xiaomi/dew"
expected_init_boot_sha256=2435a77e05cc322988af3c6f629ef62a943eeec1be3a9138831354c7911cec3e
expected_vendor_boot_sha256=de90956342aca4d00d194d8aa756a87210a22feaa595fdf679679b99700274b4

[[ -f "$source_root/build/envsetup.sh" ]] || { echo "OrangeFox source tree is missing: $source_root" >&2; exit 1; }
[[ -f "$images_dir/init_boot.img" && -f "$images_dir/vendor_boot.img" ]] || {
    echo "Matching OS4.0.8.0.XBNMIXM init_boot.img and vendor_boot.img are required" >&2
    exit 1
}
printf '%s  %s\n%s  %s\n' \
    "$expected_init_boot_sha256" "$images_dir/init_boot.img" \
    "$expected_vendor_boot_sha256" "$images_dir/vendor_boot.img" | sha256sum --check --status || {
    echo "OS4.0.8.0.XBNMIXM init_boot.img or vendor_boot.img checksum mismatch" >&2
    exit 1
}

if [[ -e "$device_tree" ]]; then
    if git -C "$device_tree" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
        [[ -z "$(git -C "$device_tree" status --porcelain --untracked-files=all)" && \
           -z "$(git -C "$device_tree" clean -ndx)" ]] || {
            echo "$device_tree has local or ignored files; preserve or remove them manually before building" >&2
            exit 1
        }
        find "$device_tree" -mindepth 1 -maxdepth 1 ! -name .git -exec rm -rf -- {} +
    elif ! diff -qr --exclude=.git --exclude=.github --exclude=.gitignore --exclude=README.md \
        --exclude='conversation_*.zip' --exclude=scripts --exclude=manifest --exclude=out \
        "$repo_root" "$device_tree" >/dev/null; then
        echo "$device_tree is not a clean repo checkout and differs from this tree; resolve it manually" >&2
        exit 1
    fi
else
    mkdir -p "$device_tree"
fi

tar --exclude=.git --exclude=.github --exclude=.gitignore --exclude=README.md \
    --exclude='conversation_*.zip' --exclude=scripts --exclude=manifest --exclude=out \
    -C "$repo_root" -cf - . | tar -C "$device_tree" -xf -

mkdir -p "$output_dir"
OUT_DIR=$(realpath -m -- "${OUT_DIR:-$source_root/out}")
export OUT_DIR
export ALLOW_MISSING_DEPENDENCIES=true
export FOX_BUILD_DEVICE=dew
export LC_ALL=C
export BUILD_USERNAME=builder
export BUILD_HOSTNAME=dew-orangefox

cd "$source_root"
set +u
source build/envsetup.sh
source "$device_tree/vendorsetup.sh"
lunch twrp_dew-ap2a-eng
mka adbd vendorbootimage -j"${JOBS:-8}"

image="$output_dir/OrangeFox-dew-OS4.0.8.0-XBNMIXM-vendor_boot.img"
python3 "$repo_root/scripts/repack-vendor-boot.py" \
    --source "$source_root" \
    --stock "$images_dir/vendor_boot.img" \
    --init-boot "$images_dir/init_boot.img" \
    --built "$OUT_DIR/target/product/dew/vendor_boot.img" \
    --output "$image"
sha256sum "$image"
echo "Built: $image"
