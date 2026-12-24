#!/usr/bin/env python3
"""Create a TWRP card-flash (recovery installer) zip for REDMAGIC NX819J.

The zip is installed from TWRP's Install page.  It carries the TWRP recovery
fragment extracted from the freshly built vendor_boot.img plus the static
nx819j-vendorboot-update helper; the helper repacks the current slot's
vendor_boot in place (only replacing the recovery fragment), backs up the old
partition to /sdcard/TWRP/Backups/vendor_boot/ and verifies the readback.

Optionally the zip is whole-file signed with the AOSP testkey via signapk so
TWRP's optional "zip signature verification" passes.
"""

import argparse
import hashlib
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import time
import zipfile

PARTITION_SIZE = 100663296
PAGE_SIZE = 4096
HEADER_V4_SIZE = 2128
FINGERPRINT_KEY = "com.android.build.vendor_boot.fingerprint"
ZIP_TIMESTAMP = (2026, 1, 1, 0, 0, 0)


def align_up(value, alignment):
    return (value + alignment - 1) // alignment * alignment


def parse_fingerprint(raw):
    if len(raw) != PARTITION_SIZE or raw[:8] != b"VNDRBOOT":
        raise ValueError("输入不是 96 MiB 的 NX819J vendor_boot 镜像")
    footer = raw[-64:]
    if footer[:4] != b"AVBf":
        raise ValueError("vendor_boot 缺少 AVB footer")
    major, minor, _orig, vb_off, vb_size = struct.unpack_from(">IIQQQ", footer, 4)
    if major != 1 or minor != 0 or vb_off + vb_size > len(raw) - 64:
        raise ValueError("vendor_boot AVB footer 无效")
    vb = raw[vb_off:vb_off + vb_size]
    if vb[:4] != b"AVB0":
        raise ValueError("vendor_boot vbmeta 无效")
    auth_size = struct.unpack_from(">Q", vb, 12)[0]
    desc_off, desc_size = struct.unpack_from(">QQ", vb, 96)
    pos = 256 + auth_size + desc_off
    end = pos + desc_size
    if end > len(vb):
        raise ValueError("vbmeta 描述符越界")
    while pos < end:
        tag, nbf = struct.unpack_from(">QQ", vb, pos)
        total = 16 + nbf
        if pos + total > end:
            raise ValueError("vbmeta 描述符长度异常")
        if tag == 0:
            key_size, value_size = struct.unpack_from(">QQ", vb, pos + 16)
            body = pos + 32
            key = vb[body:body + key_size].decode("utf-8", "replace")
            val = vb[body + key_size + 1:body + key_size + 1 + value_size]
            if key == FINGERPRINT_KEY:
                return val.decode("utf-8")
        pos += total
    raise ValueError("vendor_boot vbmeta 中缺少 fingerprint 属性")


def extract_recovery_fragment(raw):
    if len(raw) != PARTITION_SIZE or raw[:8] != b"VNDRBOOT":
        raise ValueError("输入不是 96 MiB 的 vendor_boot 镜像")
    version, page = struct.unpack_from("<II", raw, 8)
    if version != 4 or page != PAGE_SIZE:
        raise ValueError("仅支持 header v4 / 4K 页的 vendor_boot")
    if struct.unpack_from("<I", raw, 2096)[0] != HEADER_V4_SIZE:
        raise ValueError("vendor_boot header_size 异常")
    ramdisk_size = struct.unpack_from("<I", raw, 24)[0]
    dtb_size = struct.unpack_from("<I", raw, 2100)[0]
    table_size, count, entry_size, bootconfig_size = struct.unpack_from("<IIII", raw, 2112)
    if not (1 <= count <= 32) or not (108 <= entry_size <= 4096):
        raise ValueError("vendor ramdisk 片段表异常")
    if table_size != count * entry_size:
        raise ValueError("vendor ramdisk 片段表大小不一致")
    dtb_start = align_up(PAGE_SIZE + ramdisk_size, PAGE_SIZE)
    table_start = align_up(dtb_start + dtb_size, PAGE_SIZE)
    bc_start = align_up(table_start + table_size, PAGE_SIZE)
    content_end = align_up(bc_start + bootconfig_size, PAGE_SIZE)
    if content_end > PARTITION_SIZE - 64:
        raise ValueError("vendor_boot 内容区超出分区容量")

    payload = None
    for i in range(count):
        entry = raw[table_start + i * entry_size:table_start + (i + 1) * entry_size]
        size, offset, kind = struct.unpack_from("<III", entry, 0)
        name = entry[12:44].split(b"\0", 1)[0]
        if not size or offset + size > ramdisk_size:
            raise ValueError("vendor ramdisk 片段范围无效")
        if kind == 2:
            if name != b"recovery" or payload is not None:
                raise ValueError("recovery 片段不唯一或标识异常")
            payload = raw[PAGE_SIZE + offset:PAGE_SIZE + offset + size]
    if payload is None:
        raise ValueError("vendor_boot 中未找到 recovery 片段")
    if len(payload) < 4 or payload[:4] not in (b"\x02\x21\x4c\x18", b"\x04\x22\x4d\x18"):
        raise ValueError("recovery 片段不是 LZ4 压缩的 cpio")
    return payload


def sha256_hex(data):
    return hashlib.sha256(data).hexdigest()


def build_meta(payload, fingerprint, version):
    payload_sha = sha256_hex(payload)
    return "\n".join([
        "schema=1",
        "device=NX819J",
        "partition=vendor_boot",
        f"partition_size={PARTITION_SIZE}",
        "fragment=recovery",
        "payload=recovery.cpio.lz4",
        f"payload_size={len(payload)}",
        f"payload_sha256={payload_sha}",
        f"fingerprint={fingerprint}",
        f"version={version}",
        f"built={time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}",
        "",
    ]).encode("utf-8")


def add_zip_entry(zf, name, data, mode=0o644, compress=zipfile.ZIP_DEFLATED):
    info = zipfile.ZipInfo(name, date_time=ZIP_TIMESTAMP)
    info.compress_type = compress
    info.create_system = 3
    info.external_attr = ((0o100000 | mode) << 16)
    zf.writestr(info, data)


def find_tree_root(explicit):
    candidates = []
    if explicit:
        candidates.append(Path(explicit).resolve())
    candidates.append(Path.cwd().resolve())
    script = Path(__file__).resolve()
    candidates.extend(script.parents)
    seen = set()
    for candidate in candidates:
        if candidate in seen:
            continue
        seen.add(candidate)
        if (candidate / "prebuilts/sdk/tools/lib/signapk.jar").is_file() and \
           (candidate / "build/target/product/security/testkey.x509.pem").is_file() and \
           (candidate / "build/target/product/security/testkey.pk8").is_file():
            return candidate
    return None


def sign_zip(zip_path, tree_root):
    jar = tree_root / "prebuilts/sdk/tools/lib/signapk.jar"
    lib_dir = tree_root / "prebuilts/sdk/tools/linux/lib64"
    pem = tree_root / "build/target/product/security/testkey.x509.pem"
    pk8 = tree_root / "build/target/product/security/testkey.pk8"
    java = shutil.which("java")
    if not java:
        return False, "未找到 java"
    signed = zip_path.with_name(zip_path.name + ".signed")
    if signed.exists():
        signed.unlink()
    cmd = [java]
    if lib_dir.is_dir():
        cmd.append(f"-Djava.library.path={lib_dir}")
    cmd += ["-jar", str(jar), "-w", str(pem), str(pk8), str(zip_path), str(signed)]
    try:
        proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if proc.returncode != 0 or not signed.is_file():
            lines = (proc.stdout or "").strip().splitlines()
            return False, lines[-1] if lines else "signapk 执行失败"
        with zipfile.ZipFile(signed) as archive:
            if "META-INF/com/android/otacert" not in archive.namelist():
                return False, "签名后的 zip 缺少 otacert"
        os.replace(signed, zip_path)
        return True, ""
    finally:
        if signed.exists():
            signed.unlink()


def main():
    device_dir = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--vendor-boot", required=True, help="built vendor_boot.img")
    parser.add_argument("--helper", required=True, help="nx819j-vendorboot-update (aarch64 static)")
    parser.add_argument("--output", required=True, help="output zip path")
    parser.add_argument("--version", default="TWRP-3.7.1-17-NX819J")
    parser.add_argument("--fingerprint", default="", help="AVB fingerprint prop (default: from image)")
    parser.add_argument("--update-binary", default=str(device_dir / "tools/recovery_zip/update-binary"))
    parser.add_argument("--updater-script", default=str(device_dir / "tools/recovery_zip/updater-script"))
    parser.add_argument("--tree-root", default="", help="source tree root for optional signapk")
    parser.add_argument("--sign", choices=("auto", "yes", "no"), default="auto",
                        help="whole-file sign the zip with testkey (default: auto)")
    args = parser.parse_args()

    vendor_boot = Path(args.vendor_boot)
    raw = vendor_boot.read_bytes()
    payload = extract_recovery_fragment(raw)
    image_fp = parse_fingerprint(raw)
    fingerprint = args.fingerprint or image_fp
    if fingerprint != image_fp:
        raise SystemExit(f"--fingerprint 与 vendor_boot 中的属性不一致:\n  meta: {fingerprint}\n  image: {image_fp}")

    helper = Path(args.helper).read_bytes()
    if helper[:4] != b"\x7fELF" or helper[4] != 2 or helper[5] != 1:
        raise SystemExit(f"更新器不是 64 位小端 ELF: {args.helper}")
    if struct.unpack_from("<H", helper, 18)[0] != 183:
        raise SystemExit(f"更新器不是 aarch64 可执行文件: {args.helper}")
    update_binary = Path(args.update_binary).read_text(encoding="utf-8")
    if "\r" in update_binary:
        raise SystemExit("update-binary 含 CRLF 换行")
    updater_script = Path(args.updater_script).read_text(encoding="utf-8")
    if "\r" in updater_script:
        raise SystemExit("updater-script 含 CRLF 换行")

    payload_sha = sha256_hex(payload)
    meta = build_meta(payload, fingerprint, args.version)

    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    tmp = output.with_name(output.name + ".tmp")
    if tmp.exists():
        tmp.unlink()
    with zipfile.ZipFile(tmp, "w", allowZip64=True) as zf:
        add_zip_entry(zf, "META-INF/com/google/android/update-binary", update_binary.encode("utf-8"),
                      mode=0o755, compress=zipfile.ZIP_DEFLATED)
        add_zip_entry(zf, "META-INF/com/google/android/updater-script", updater_script.encode("utf-8"),
                      mode=0o644, compress=zipfile.ZIP_DEFLATED)
        add_zip_entry(zf, "recovery.meta", meta, mode=0o644, compress=zipfile.ZIP_DEFLATED)
        add_zip_entry(zf, "nx819j-vendorboot-update", helper, mode=0o755, compress=zipfile.ZIP_STORED)
        add_zip_entry(zf, "recovery.cpio.lz4", payload, mode=0o644, compress=zipfile.ZIP_STORED)
    os.replace(tmp, output)
    os.chmod(output, 0o644)

    signed = False
    if args.sign != "no":
        tree_root = find_tree_root(args.tree_root)
        if tree_root is None:
            msg = "未找到源码树 signapk 工具"
            if args.sign == "yes":
                raise SystemExit("要求签名但" + msg)
            print(f"[zip] 跳过签名: {msg} (仍可直接卡刷)")
        else:
            ok, reason = sign_zip(output, tree_root)
            signed = ok
            if not ok:
                if args.sign == "yes":
                    raise SystemExit("zip 签名失败: " + reason)
                print(f"[zip] 签名失败，保留未签名卡刷包: {reason}")

    final = output.read_bytes()
    print(f"[zip] {output}")
    print(f"  recovery fragment: {len(payload)} bytes sha256={payload_sha}")
    print(f"  zip size: {len(final)} bytes sha256={sha256_hex(final)}")
    print(f"  signed: {'yes (testkey whole-file)' if signed else 'no'}")


if __name__ == "__main__":
    main()
