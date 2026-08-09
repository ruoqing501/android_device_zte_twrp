# TWRP device tree for ZTE sm88XX (NX741J / NX809J)

Supported devices:

- REDMAGIC 11 Pro+ (NX809J)
- ZTE Z80 Ultra (NX741J)

## Build

Copy `build_twrp.sh` to the root of the synced TWRP tree and run it. The script
applies all source patches (wpa_supplicant recovery targets, touch, haptics,
Decrypt_DE retry, WLAN layout, Asia/Shanghai timezone, ROM download page,
p7zip build fix), builds, and retries on flaky failures:

```shell
./build_twrp.sh          # build
./build_twrp.sh --sync   # repo sync first, then build
./build_twrp.sh --clean  # clean build
```

Output image:

```text
out/target/product/sm88XX/recovery.img
```

## Working

- Display and touchscreen (coordinate mapping fixed for `synaptics_tcm_touch`;
  debug pointer trail disabled; tested on NX809J)
- FBE decryption — fully verified:
  - no lock-screen password: `/data` decrypts automatically
  - PIN / pattern: verified end-to-end (Gatekeeper + KeyMint + Secretkeeper)
- ADB, MTP, USB OTG, fastbootd
- Flashing, ADB sideload mode (host detects device as `sideload`)
- Haptic feedback (AWINIC driver via `zte_vibrator` `duration_aw` / `activate_aw`)
- Wi-Fi:
  - scanning, WPA2-PSK connection, DHCP / DNS / internet access from TWRP
  - credential persistence: on connect, the config is saved to
    `/persist/twrp/wpa_supplicant.conf` and restored at boot, so saved
    networks reconnect automatically (plaintext, same as Android's own
    wpa_supplicant.conf; `/persist` is not FBE-encrypted, so this works
    without decrypting `/data`)
- ROM downloader (Advanced → Extension): downloads a ROM zip over HTTP/HTTPS
  to internal storage `Download/`, ready to flash from Install; `.7z`
  packages are extracted automatically after download (bundled 7zr); shows a
  connect-Wi-Fi prompt when offline; downloads can be cancelled (partial
  files are cleaned up)
- Compressed package flashing (Install page): `.zst` and `.7z` packages are
  auto-detected by magic bytes and decompressed with the matching tool
  (bundled zstd / 7zr) before flashing; chained packages like `rom.7z.zst`
  are unpacked fully
- Incremental OTA flashing (Advanced → Extension → OTA 增量刷入): applies
  stock A/B incremental OTA packages (`.up`/`.zip` with `payload.bin`)
  in-place from recovery via the bundled `ota_apply` tool. All source
  partition hashes are verified against the device first — if the baseline
  (source build) does not match, nothing is written. Each new partition
  image is staged to `/sdcard/ota_apply_stage` and its hash verified before
  being written to the block device. Supports SOURCE_COPY / REPLACE /
  REPLACE_XZ / ZERO / DISCARD / BROTLI_BSDIFF operations; logical
  partitions inside super are mapped via device-mapper automatically.
  Requires free space in internal storage at least the size of the largest
  partition (about 10 GB for NX809J full system OTAs). Partitions can be
  excluded from both verification and writing (Advanced → Extension →
  OTA 增量刷入 → 跳过分区); the default skip list is
  `recovery,boot,vendor_boot,init_boot` so a flashed TWRP and rooted boot
  images survive the update. dm-verity hash trees (`hash_tree_extent`) are
  regenerated for logical partitions after applying operations.
  **详细中文文档:[docs/ota_incremental_flash.md](docs/ota_incremental_flash.md)**
- Defaults: Simplified Chinese, Asia/Shanghai timezone
- Bundled CLI tools: full `xz`, `lz4`, `brotli`, `zstd`, `7za`, plus
  [otaripper](https://github.com/syedinsaf/otaripper) (Apache-2.0) for
  extracting partitions from official OTA packages — usable from the TWRP
  terminal, e.g. `otaripper /sdcard/Download/ota.zip -p boot,init_boot`,
  or straight from a URL (`otaripper https://... -p boot`) over Wi-Fi

## Not fully verified

- Full ZIP sideload installation (mode itself works; needs a harmless test
  package before the complete install flow is called verified)

## Implementation notes

- FBE decryption requires persist mounted at `/mnt/vendor/persist` (done in
  `on fs`), otherwise qseecomd's GPFS file service fails and Gatekeeper
  returns an empty auth token.
- Wi-Fi startup (`recovery/root/system/bin/init_wlan.sh`) mounts partitions
  directly instead of using the `twrp mount` CLI — ORS commands go through
  the GUI main loop, and on the decrypt page the ORS pipe rebuild drops
  queued commands, which deadlocked the script.
- DHCP is started only after `wpa_state=COMPLETED` (the bundled `dhcpcd` is a
  toybox dhcp wrapper that cannot wait for carrier); the wrapper ignores
  dhcpcd-style flags so `dhcpcd -b -q wlan0` resolves the interface correctly.
- The ROM downloader's TLS verification is disabled (recovery ships no CA
  store) — verify packages before flashing.
- p7zip build: `patches/p7zip_Android.bp` adds `-Wno-non-virtual-dtor` to
  work around upstream 7-Zip's `CBaseHandle_WFMO` non-virtual destructor
  tripping `-Werror=non-virtual-dtor`.
