# OrangeFox recovery device tree for `dew`

OrangeFox 14.1 device configuration for Redmi 15C / POCO C85 (`dew`). The
recovery ramdisk is built for Android 14-based OrangeFox, then repacked with
the stock HyperOS 4 platform ramdisk and DTB. The supported firmware input is
**Global `OS4.0.8.0.XBNMIXM` only**. The repacker rejects other stock
`vendor_boot.img` files by SHA-256 so a mismatched HyperOS build cannot be
silently used.

The stock OS4 `vendor_boot` carries Xiaomi's
`android_arch_task_struct_size=1024` boot argument and the matching
`system_heap.ko`. The known-good recovery release confirms that these platform
parts must stay intact. The build script preserves the stock platform fragment,
DTB, header settings, and command line, and replaces only the recovery
fragment. Do not flash the raw `out/target/product/dew/vendor_boot.img` from
Android's build output.

The reference image is
[OrangeFox-dew-OS4.0.8.0-XBNMIXM-vendor_boot.img](https://github.com/0xra0/Dew_Kernel/releases/download/v6.6.118-hyperos4-20261221/OrangeFox-dew-OS4.0.8.0-XBNMIXM-vendor_boot.img).
Its published SHA-256 is `d735381c019adff4125fb57794503a2a32bc54473f88a8f4d917f8c16417773d`.
A local build is a new image and has **not** been boot-tested on a device.

## Build

Use a Linux x86-64 build host with the OrangeFox `repo` sources, Java, Python 3,
Git, LZ4, and normal Android build dependencies. The pinned manifest and
resolved project revisions are stored in `manifest/source-manifest.xml` and
`manifest/source-revisions.json`. The manifest repository is pinned to
Dew_Recovery commit `83de357731606fd86936d0a6fbafc9b1af91aa40`:

```sh
mkdir /tmp/fox_14.1
cd /tmp/fox_14.1
repo init -u https://github.com/0xra0/Dew_Recovery.git -b 83de357731606fd86936d0a6fbafc9b1af91aa40 -m manifest/source-manifest.xml
repo sync -j4 --retry-fetches=3
```

Extract `init_boot.img` and `vendor_boot.img` from Global firmware
`OS4.0.8.0.XBNMIXM` into one directory. Use the original images, not a
repacked or modified recovery image. Return to this device-tree repository and
run:

```sh
scripts/build-orangefox.sh /tmp/fox_14.1 /path/to/OS4.0.8.0/images
```

The script installs this device tree under `device/xiaomi/dew`, builds the
OrangeFox recovery fragment, verifies the firmware input, checks the ramdisk
address gap against the matching `init_boot.img`, and repacks the final image
into `out/OrangeFox-dew-OS4.0.8.0-XBNMIXM-vendor_boot.img`.

Pushes to the `ofox-hos4` branch run the GitHub Actions build. A quick
validation job checks the device tree and build helpers first. The build syncs
the pinned source manifest, downloads the stock images bundle, verifies the
`init_boot.img` and `vendor_boot.img` hashes, and uploads the repacked image as
a workflow artifact.

## Device validation and safety

The linked release reports a successful OrangeFox boot on `dew` with Global
`OS4.0.8.0.XBNMIXM` on slot A. This repository's rebuild has not been tested
on hardware. Userdata decryption, fastbootd, OTA, and slot B remain
unverified. Keep known-working `boot` and `vendor_boot` backups for the
currently active slot. Use bootloader fastboot, verify the device and slot,
and only flash a build that matches the phone's exact firmware. An unlocked
bootloader is required.
