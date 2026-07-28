# TWRP device tree for NX741J / NX809J

## Supported devices

- REDMAGIC 11 Pro
- ZTE Z80 Ultra

## Build

`build_twrp.sh` (in this repo, copy it to the root of the synced tree) applies all
source patches (wpa_supplicant recovery targets, touch, haptics, Decrypt_DE retry,
WLAN layout, Asia/Shanghai timezone, ROM download page, p7zip build fix), builds,
and retries on flaky failures:

```shell
./build_twrp.sh           # incremental build (JOBS=10 default, JOBS=8 to lower load)
./build_twrp.sh --sync    # repo sync + device tree pull first
./build_twrp.sh --clean   # wipe out/ for a full rebuild
```

If there is no error, `recovery.img` will be generated at:

```text
out/target/product/sm88XX/recovery.img
```

## Features

Works:

- [X] ADB
- [X] Display
- [X] **FBE decryption — fully verified**
    - Data decrypts automatically when no lock-screen password is set
    - PIN / pattern decryption verified end-to-end (Gatekeeper + KeyMint + Secretkeeper)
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
- [X] Wi-Fi credential persistence: networks saved on connect
      (`/sdcard/TWRP/wpa_supplicant.conf`) and reconnected automatically
      on the next boot (plaintext, same as Android's own wpa_supplicant.conf)
- [X] ROM downloader (Advanced -> Extension): downloads a ROM zip over HTTP/HTTPS
      to internal storage `Download/`, ready to flash from Install;
      `.7z` packages are extracted automatically after download (bundled 7zr);
      shows a connect-Wi-Fi prompt when offline, downloads can be cancelled
      (partial files are cleaned up)
- [X] Compressed package flashing (Install page): `.zst` and `.7z` packages are
      auto-detected by magic bytes and decompressed with the matching tool
      (bundled zstd / 7zr) before flashing; chained packages like
      `rom.7z.zst` are unpacked fully
- [X] Default language Simplified Chinese, default timezone Asia/Shanghai

## Notes

- Decryption fix verified on device: with no lock-screen password, `/data` mounts
  decrypted on its own; with a PIN or pattern set, entering the correct credential
  in TWRP decrypts successfully.
- FBE decryption requirement: persist must be mounted at `/mnt/vendor/persist`
  (done in `on fs`), otherwise qseecomd's GPFS file service fails and gatekeeper
  returns an empty auth token.
- Touchscreen was tested on REDMAGIC 11 Pro / NX809J.
- Touch coordinate mapping is fixed for the `synaptics_tcm_touch` panel.
- The touch debug pointer trail is disabled.
- Fastbootd was tested successfully.
- Wi-Fi scanning, WPA2 connection, DHCP, DNS, and network access were tested in TWRP.
- Haptic feedback was tested through the AWINIC driver using the `zte_vibrator`
  `duration_aw` / `activate_aw` path.
- ADB sideload mode was fixed and tested. The host now detects the device as
  `sideload` after starting sideload from TWRP.
- Full ZIP sideload installation still needs a harmless test package before marking
  the complete install flow as fully verified.
- The ROM downloader's TLS verification is disabled (recovery ships no CA store) —
  verify packages before flashing.
- p7zip build: `patches/p7zip_Android.bp` adds `-Wno-non-virtual-dtor` to work
  around upstream 7-Zip's `CBaseHandle_WFMO` non-virtual destructor tripping
  `-Werror=non-virtual-dtor`.
