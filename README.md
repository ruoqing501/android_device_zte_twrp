# TWRP device tree for ZTE SM88XX / NX809J

## Supported devices

- REDMAGIC 11 Pro / NX809J
- ZTE Z80 Ultra

## Build

```shell
mkdir twrp && cd twrp
repo init --depth=1 -u https://github.com/TWRP-Test/platform_manifest_twrp_aosp.git -b twrp-16.0
repo sync
git clone --depth=1 https://github.com/Coding-BR/android_device_zte_sm88XX-twrp device/zte/sm88XX
```

### One-script local build (recommended)

`build_twrp.sh` (in this repo, copy it to the root of the synced tree) applies all
source patches (wpa_supplicant recovery targets, touch, haptics, Decrypt_DE retry,
WLAN layout, Asia/Shanghai timezone, ROM download page), builds, and retries on
flaky failures:

```shell
./build_twrp.sh           # incremental build (JOBS=10 default, JOBS=8 to lower load)
./build_twrp.sh --sync    # repo sync + device tree pull first
./build_twrp.sh --clean   # wipe out/ for a full rebuild
```

### Manual build

```shell
source build/envsetup.sh
lunch twrp_sm88XX-aosp_current-eng
m recoveryimage
```

> [!NOTE]
> If your local tree fails with `panic: Missing config trunk_staging`, its
> `build/release` is older than CI's; use `lunch twrp_sm88XX-bp2a-eng` instead
> (matches this tree's BUILD_ID `BP2A.250605.031.A2`). The build script already
> uses it.

If there is no error, `recovery.img` will be generated at:

```text
out/target/product/sm88XX/recovery.img
```

## Features

Works:

- [X] ADB
- [X] Display
- [X] Decryption (PIN / pattern via Gatekeeper + KeyMint + Secretkeeper)
- [X] Fastbootd
- [X] Flashing
- [X] Haptic feedback / vibration
- [X] MTP
- [X] ADB sideload mode
- [X] Touchscreen
- [X] USB OTG
- [X] Wi-Fi
- [X] WPA2-PSK connection
- [X] DHCP / DNS / internet access from TWRP
- [X] ROM downloader (Advanced -> Extension): downloads a ROM zip over HTTP/HTTPS
      to internal storage `Download/`, ready to flash from Install
- [X] Default language Simplified Chinese, default timezone Asia/Shanghai

Needs more testing:

- [ ] Full sideload ZIP installation flow

## Install

> [!CAUTION]
> Do not try to fix or change the device fingerprint after using this TWRP.

> [!CAUTION]
> Do not install this TWRP while Magisk or KernelSU modules are active.

Using a userdebug ABL can make installation easier because it enables fastboot access. The `abl_unlock.elf` file is included in this repository.

To enable fastboot with ZTE Toolbox:

1. Open ZTE Toolbox.
2. Select option `12`.
3. Enter the target ABL partition name: `abl_a` or `abl_b`.
4. Flash the included `abl_unlock.elf` userdebug ABL.
5. Reboot the phone into fastboot:

```shell
adb reboot bootloader
```

You can also flash the recovery image directly with ZTE Toolbox:

1. Select option `12`.
2. Enter the target recovery partition name: `recovery_a` or `recovery_b`.
3. Repeat the same step for the other recovery slot if you want to flash both `recovery_a` and `recovery_b`.

Manual fastboot commands:

```shell
fastboot flash recovery recovery.img
```

or flash both recovery slots:

```shell
fastboot flash recovery_a recovery.img
fastboot flash recovery_b recovery.img
```

For GSI ROM installation, disable verity and verification on the vbmeta partitions from fastboot:

```shell
fastboot --disable-verity flash vbmeta_a vbmeta.img
fastboot --disable-verity flash vbmeta_b vbmeta.img
fastboot --disable-verity --disable-verification flash vbmeta_system_a vbmeta_system.img
fastboot --disable-verity --disable-verification flash vbmeta_system_b vbmeta_system.img
```

On the tested NX809J unit, flashing the active recovery slot was enough. No extra vbmeta disable step was required for the tested TWRP recovery image.

If the phone enters a bootloop after installation, open ZTE Toolbox and select option `19`.

## Notes

- Touchscreen was tested on REDMAGIC 11 Pro / NX809J.
- Touch coordinate mapping is fixed for the `synaptics_tcm_touch` panel.
- The touch debug pointer trail is disabled.
- Fastbootd was tested successfully.
- Wi-Fi scanning, WPA2 connection, DHCP, DNS, and network access were tested in TWRP.
- Haptic feedback was tested through the AWINIC driver using the `zte_vibrator` `duration_aw` / `activate_aw` path.
- ADB sideload mode was fixed and tested. The host now detects the device as `sideload` after starting sideload from TWRP.
- Full ZIP sideload installation still needs a harmless test package before marking the complete install flow as fully verified.
- It is not possible to fix the device fingerprint using TWRP.
- FBE decryption: persist must be mounted at `/mnt/vendor/persist` (done in `on fs`), otherwise qseecomd's GPFS file service fails and gatekeeper returns an empty auth token. The ROM downloader's TLS verification is disabled (recovery ships no CA store) — verify packages before flashing.
