#!/usr/bin/env python3
"""Repack OrangeFox with the HyperOS 4.0.8.0 stock platform ramdisk."""

import argparse
import hashlib
import pathlib
import struct
import subprocess
import sys
import tempfile

PAGE_SIZE = 4096
PARTITION_SIZE = 64 * 1024 * 1024
STOCK_VENDOR_BOOT_SHA256 = "de90956342aca4d00d194d8aa756a87210a22feaa595fdf679679b99700274b4"


def align(size):
    return (size + PAGE_SIZE - 1) // PAGE_SIZE * PAGE_SIZE


def u32(data, offset):
    return struct.unpack_from("<I", data, offset)[0]


def parse_vendor_boot(path, require_partition_size=False):
    data = pathlib.Path(path).read_bytes()
    if data[:8] != b"VNDRBOOT":
        raise ValueError(f"{path}: not a vendor_boot image")
    if len(data) > PARTITION_SIZE or (require_partition_size and len(data) != PARTITION_SIZE):
        raise ValueError(f"{path}: vendor_boot image has an invalid partition size")
    if u32(data, 8) != 4 or u32(data, 12) != PAGE_SIZE:
        raise ValueError(f"{path}: expected vendor_boot header v4 / 4096-byte pages")

    header_size = u32(data, 2096)
    ramdisk_size = u32(data, 24)
    dtb_size = u32(data, 2100)
    table_size = u32(data, 2112)
    entry_count = u32(data, 2116)
    entry_size = u32(data, 2120)
    if header_size != 2128 or entry_size != 108 or table_size != entry_count * entry_size:
        raise ValueError(f"{path}: malformed vendor_boot v4 header or ramdisk table")

    ramdisk_start = align(header_size)
    dtb_start = ramdisk_start + align(ramdisk_size)
    table_start = dtb_start + align(dtb_size)
    if table_start + table_size > len(data):
        raise ValueError(f"{path}: ramdisk table lies outside the image")

    fragments = []
    for index in range(entry_count):
        entry = table_start + index * entry_size
        size, offset, kind = struct.unpack_from("<III", data, entry)
        name = data[entry + 12 : entry + 44].split(b"\0", 1)[0]
        if any(data[entry + 44 : entry + entry_size]):
            raise ValueError(f"{path}: nonzero board IDs are not supported")
        if offset + size > ramdisk_size:
            raise ValueError(f"{path}: ramdisk fragment exceeds vendor ramdisk")
        fragments.append((kind, name, data[ramdisk_start + offset : ramdisk_start + offset + size]))

    return data, data[dtb_start : dtb_start + dtb_size], fragments


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=pathlib.Path, required=True, help="OrangeFox source root")
    parser.add_argument("--stock", type=pathlib.Path, required=True, help="OS4.0.8.0.XBNMIXM stock vendor_boot.img")
    parser.add_argument("--init-boot", type=pathlib.Path, required=True, help="Matching stock init_boot.img")
    parser.add_argument("--built", type=pathlib.Path, required=True, help="OrangeFox build output vendor_boot.img")
    parser.add_argument("--output", type=pathlib.Path, required=True, help="Final flashable vendor_boot image")
    args = parser.parse_args()

    stock_hash = hashlib.sha256(args.stock.read_bytes()).hexdigest()
    if stock_hash != STOCK_VENDOR_BOOT_SHA256:
        raise ValueError("stock vendor_boot is not OS4.0.8.0.XBNMIXM Global (SHA-256 mismatch)")

    stock, stock_dtb, stock_fragments = parse_vendor_boot(args.stock, require_partition_size=True)
    built, built_dtb, built_fragments = parse_vendor_boot(args.built)
    platform = [(name, data) for kind, name, data in stock_fragments if kind == 1]
    stock_recovery = [
        (kind, name) for kind, name, _ in stock_fragments if kind == 2 and name == b"recovery"
    ]
    recovery = [data for kind, name, data in built_fragments if kind == 2 and name == b"recovery"]
    if len(platform) != 1 or len(stock_recovery) != 1 or len(stock_fragments) != 2 or len(recovery) != 1:
        raise ValueError("unexpected stock or built recovery fragment layout")
    if stock_dtb != built_dtb:
        raise ValueError("OrangeFox build DTB differs from the OS4 stock DTB")
    if platform[0][0] or stock[2080:2096] != bytes(16):
        raise ValueError("stock platform fragment or board name is unsupported")
    stock_cmdline = stock[28:2076].split(b"\0", 1)[0].decode()
    if "android_arch_task_struct_size=1024" not in stock_cmdline:
        raise ValueError("stock vendor_boot is missing the HyperOS 4 task-struct boot argument")
    if u32(stock, 2124) != 0:
        raise ValueError("stock vendor_boot has unsupported bootconfig data")
    platform_name, platform_data = platform[0]

    init_boot = args.init_boot.read_bytes()
    if init_boot[:8] != b"ANDROID!":
        raise ValueError("init_boot is not an Android boot image")
    init_ramdisk_size = u32(init_boot, 12)
    combined_size = sum(align(size) for size in (init_ramdisk_size, len(platform_data), len(recovery[0])))
    dtb_addr = struct.unpack_from("<Q", stock, 2104)[0]
    vendor_ramdisk_addr = u32(stock, 20)
    headroom = dtb_addr - vendor_ramdisk_addr
    if combined_size + 1024 * 1024 > headroom:
        raise ValueError(f"combined ramdisks exceed safe address gap: {combined_size} / {headroom} bytes")

    if stock[16:24] != built[16:24] or stock[2076:2080] != built[2076:2080]:
        raise ValueError("boot header address or tag settings differ from the stock image")

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="dew-orangefox-") as temp_dir:
        temp = pathlib.Path(temp_dir)
        (temp / "platform.lz4").write_bytes(platform_data)
        (temp / "recovery.lz4").write_bytes(recovery[0])
        (temp / "dtb").write_bytes(stock_dtb)
        mkbootimg = args.source / "system/tools/mkbootimg/mkbootimg.py"
        subprocess.run(
            [
                sys.executable,
                str(mkbootimg),
                "--header_version", "4",
                "--pagesize", str(PAGE_SIZE),
                "--base", "0x40078000",
                "--kernel_offset", "0x00008000",
                "--ramdisk_offset", "0x07c08000",
                "--tags_offset", "0x0bc08000",
                "--dtb_offset", "0x0bc08000",
                "--vendor_cmdline", stock_cmdline,
                "--board", "",
                "--dtb", str(temp / "dtb"),
                "--vendor_ramdisk", str(temp / "platform.lz4"),
                "--ramdisk_type", "recovery",
                "--ramdisk_name", "recovery",
                "--vendor_ramdisk_fragment", str(temp / "recovery.lz4"),
                "--vendor_boot", str(args.output),
            ],
            check=True,
        )
        avbtool = args.source / "external/avb/avbtool.py"
        subprocess.run(
            [
                sys.executable,
                str(avbtool),
                "add_hash_footer",
                "--image", str(args.output),
                "--partition_name", "vendor_boot",
                "--partition_size", str(PARTITION_SIZE),
                "--algorithm", "NONE",
                "--salt", stock_hash,
            ],
            check=True,
        )

    final, final_dtb, final_fragments = parse_vendor_boot(args.output, require_partition_size=True)
    if final_dtb != stock_dtb or len(final_fragments) != 2:
        raise ValueError("repacked image has an unexpected DTB or ramdisk-fragment count")
    if final_fragments[0][0] != 1 or final_fragments[0][2] != platform_data:
        raise ValueError("stock platform fragment changed during repack")
    if final_fragments[1][0:2] != (2, b"recovery") or final_fragments[1][2] != recovery[0]:
        raise ValueError("OrangeFox recovery fragment changed during repack")
    if len(final) != PARTITION_SIZE:
        raise ValueError("final vendor_boot image is not exactly 64 MiB")

    print(f"Combined aligned ramdisks: {combined_size} bytes; safe headroom: {headroom - combined_size} bytes")
    print("SHA-256:", hashlib.sha256(final).hexdigest())


if __name__ == "__main__":
    main()
