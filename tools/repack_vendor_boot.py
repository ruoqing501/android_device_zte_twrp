#!/usr/bin/env python3
"""Assemble a REDMAGIC NX819J (RedMagic 12 Pro+) vendor_boot image.

The stock NX819J vendor_boot (header v4) carries three ramdisk table entries:

    0  platform ramdisk  (4K kernel modules + first_stage fstab)  type=platform
    1  recovery ramdisk  (stock recovery / TWRP)                  type=recovery
    2  "16K" ramdisk     (16K kernel modules)                     name=16K

TWRP is built as a dedicated RECOVERY vendor ramdisk fragment
(BOARD_INCLUDE_RECOVERY_RAMDISK_IN_VENDOR_BOOT).  The stock platform ramdisk,
16K ramdisk, DTB and bootconfig are kept verbatim so the result has the exact
stock layout and only swaps the recovery fragment.

Finally an unsigned AVB hash footer (algorithm NONE), matching what the
twrp-16 build system emits for recovery.img when no OEM signing key is
configured, is appended for the whole 96 MiB vendor_boot partition.
"""

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile

CMD_VENDOR = (
    "video=vfb:640x400,bpp=32,memsize=3072000 nosoftlockup console=ttynull "
    "qcom_geni_serial.con_enabled=0 bootconfig bootconfig"
)
PAGE_SIZE = 4096
PARTITION_SIZE = 100663296  # 96 MiB, matches /dev/block/by-name/vendor_boot

STOCK_FILES = {
    "platform-4k.lz4": "64dde334d1d120322f52c027e727494af3efce7922f7d4305b0a7d7e69a887ee",
    "ramdisk-16k.lz4": "725db5a34f78ad9811c972d2954035e98c60bd321942675a1ac2776e386e8537",
    "dtb/00_dtb.dtb": "fe624ee329112d79758b52988a7eed18dd76bd2b121e4f02e3ef92c7d9f273c9",
    "bootconfig": "422c5efb56b6fd707a1e9960813bc71a3dbbee350089c31e8382d9be2538cb43",
}


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_stock(prebuilt_dir):
    for rel, expected in STOCK_FILES.items():
        path = os.path.join(prebuilt_dir, rel)
        if not os.path.isfile(path):
            raise SystemExit(f"缺少 stock vendor_boot 组件: {path}")
        actual = sha256_file(path)
        if actual != expected:
            raise SystemExit(
                f"stock 组件校验失败: {rel}\n  期望 {expected}\n  实际 {actual}"
            )


def check_recovery_fragment(path):
    if not os.path.isfile(path):
        raise SystemExit(f"recovery fragment 不存在: {path}")
    size = os.path.getsize(path)
    if size == 0:
        raise SystemExit(f"recovery fragment 为空: {path}")
    with open(path, "rb") as f:
        head = f.read(4)
    # TWRP is built with BOARD_RAMDISK_USE_LZ4: lz4 -l (legacy frame), same as stock.
    # Also accept zstd frames for older experimental builds.
    if head not in (b"\x02\x21\x4c\x18", b"\x28\xb5\x2f\xfd"):
        raise SystemExit(
            f"recovery fragment 不是 lz4 legacy/zstd 压缩 ({head.hex()}): {path}"
        )
    return size


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mkbootimg", required=True, help="path to mkbootimg.py")
    parser.add_argument("--avbtool", required=True, help="path to avbtool.py")
    parser.add_argument(
        "--prebuilt-dir",
        default=os.path.join(
            os.path.dirname(os.path.abspath(__file__)), "..", "prebuilt", "vendor_boot"
        ),
    )
    parser.add_argument("--recovery", required=True, help="TWRP recovery fragment (.lz4)")
    parser.add_argument("--output", required=True, help="output vendor_boot.img")
    parser.add_argument(
        "--fingerprint",
        default="REDMAGIC/twrp_NX819J/NX819J:16/BP2A/eng",
        help="value for the AVB vendor_boot fingerprint property",
    )
    parser.add_argument("--salt", default="", help="optional AVB salt (hex)")
    args = parser.parse_args()

    prebuilt = os.path.abspath(args.prebuilt_dir)
    verify_stock(prebuilt)
    rec_size = check_recovery_fragment(args.recovery)

    output = os.path.abspath(args.output)
    os.makedirs(os.path.dirname(output), exist_ok=True)

    tmpdir = tempfile.mkdtemp(prefix="nx819j_vb_")
    try:
        raw = os.path.join(tmpdir, "vendor_boot.raw.img")
        cmd = [
            sys.executable,
            os.path.abspath(args.mkbootimg),
            "--header_version", "4",
            "--pagesize", str(PAGE_SIZE),
            "--base", "0",
            "--vendor_cmdline", CMD_VENDOR,
            "--vendor_ramdisk", os.path.join(prebuilt, "platform-4k.lz4"),
            "--dtb", os.path.join(prebuilt, "dtb/00_dtb.dtb"),
            "--vendor_bootconfig", os.path.join(prebuilt, "bootconfig"),
            "--ramdisk_type", "recovery",
            "--ramdisk_name", "recovery",
            "--vendor_ramdisk_fragment", os.path.abspath(args.recovery),
            "--ramdisk_type", "none",
            "--ramdisk_name", "16K",
            "--vendor_ramdisk_fragment", os.path.join(prebuilt, "ramdisk-16k.lz4"),
            "--vendor_boot", raw,
        ]
        subprocess.run(cmd, check=True)

        # Leave headroom for the AVB footer (vbmeta + 64-byte footer).
        if os.path.getsize(raw) > PARTITION_SIZE - 65536:
            raise SystemExit(
                f"vendor_boot 内容过大: {os.path.getsize(raw)} bytes, "
                f"分区 {PARTITION_SIZE} bytes (recovery fragment {rec_size} bytes)"
            )

        shutil.copyfile(raw, output)
        os.chmod(output, 0o644)

        avb_cmd = [
            sys.executable,
            os.path.abspath(args.avbtool),
            "add_hash_footer",
            "--image", output,
            "--partition_size", str(PARTITION_SIZE),
            "--partition_name", "vendor_boot",
            "--prop", f"com.android.build.vendor_boot.fingerprint:{args.fingerprint}",
        ]
        if args.salt:
            avb_cmd += ["--salt", args.salt]
        subprocess.run(avb_cmd, check=True)
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)

    final_size = os.path.getsize(output)
    if final_size != PARTITION_SIZE:
        raise SystemExit(f"输出大小异常: {final_size} != {PARTITION_SIZE}")
    print(f"[vendor_boot] {output}")
    print(f"  recovery fragment: {rec_size} bytes sha256={sha256_file(args.recovery)}")
    print(f"  image size: {final_size} bytes sha256={sha256_file(output)}")


if __name__ == "__main__":
    main()
