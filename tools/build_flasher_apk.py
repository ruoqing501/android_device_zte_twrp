#!/usr/bin/env python3
"""Build the NX819J TWRP card-flash (in-system) APK.

The APK bundles the recovery ramdisk fragment extracted from the freshly built
vendor_boot.img, the matching recovery.meta and the static
nx819j-vendorboot-update helper.  Running the app on an NX819J with
KernelSU/Magisk root backs up the current slot's vendor_boot and replaces only
its RECOVERY fragment (same helper as the recovery zip), without needing a PC
or an already installed TWRP.

The APK is signed with the AOSP testkey via apksigner (v1+v2+v3).
"""

import argparse
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import make_recovery_zip as mr  # noqa: E402

ZIP_TIMESTAMP = (2026, 1, 1, 0, 0, 0)


def run(cmd, cwd=None):
    cmd = [str(c) for c in cmd]
    print("[apk]", " ".join(cmd))
    proc = subprocess.run(cmd, cwd=cwd)
    if proc.returncode != 0:
        raise SystemExit(f"命令失败 ({proc.returncode}): {' '.join(cmd)}")


def add_entry(zf, name, data, compress, mode=0o644):
    info = zipfile.ZipInfo(name, date_time=ZIP_TIMESTAMP)
    info.compress_type = compress
    info.create_system = 3
    info.external_attr = (0o100000 | mode) << 16
    zf.writestr(info, data)


def copy_apk_entry(zf, info, data, compress=None):
    out = zipfile.ZipInfo(info.filename, date_time=ZIP_TIMESTAMP)
    out.compress_type = info.compress_type if compress is None else compress
    out.create_system = 3
    out.external_attr = info.external_attr
    zf.writestr(out, data)


def check_helper(helper_path, helper):
    if helper[:4] != b"\x7fELF" or helper[4] != 2 or helper[5] != 1:
        raise SystemExit(f"更新器不是 64 位小端 ELF: {helper_path}")
    if struct.unpack_from("<H", helper, 18)[0] != 183:
        raise SystemExit(f"更新器不是 aarch64 可执行文件: {helper_path}")


def main():
    device_dir = Path(__file__).resolve().parent.parent
    src_dir = device_dir / "flasher"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--vendor-boot", required=True, help="built vendor_boot.img")
    parser.add_argument("--helper", required=True, help="nx819j-vendorboot-update (aarch64 static)")
    parser.add_argument("--output", required=True, help="output APK path")
    parser.add_argument("--version", default="TWRP-3.7.1-17-NX819J")
    parser.add_argument("--fingerprint", default="", help="AVB fingerprint prop (default: from image)")
    parser.add_argument("--tree-root", default="", help="source tree root with prebuilts")
    args = parser.parse_args()

    vendor_boot = Path(args.vendor_boot)
    raw = vendor_boot.read_bytes()
    payload = mr.extract_recovery_fragment(raw)
    image_fp = mr.parse_fingerprint(raw)
    fingerprint = args.fingerprint or image_fp
    if fingerprint != image_fp:
        raise SystemExit(f"--fingerprint 与 vendor_boot 中的属性不一致:\n  meta: {fingerprint}\n  image: {image_fp}")

    helper_path = Path(args.helper)
    helper = helper_path.read_bytes()
    check_helper(helper_path, helper)
    meta = mr.build_meta(payload, fingerprint, args.version)

    tree_root = mr.find_tree_root(args.tree_root)
    if tree_root is None:
        raise SystemExit("未找到源码树根目录（需要 prebuilts 与 build/target/product/security/testkey）")

    aapt2 = tree_root / "prebuilts/sdk/tools/linux/bin/aapt2"
    d8_jar = tree_root / "prebuilts/sdk/tools/linux/lib/d8.jar"
    if not d8_jar.is_file():
        d8_jar = tree_root / "prebuilts/sdk/tools/lib/d8.jar"
    apksigner_jar = tree_root / "prebuilts/sdk/tools/linux/lib/apksigner.jar"
    zipalign = tree_root / "prebuilts/build-tools/linux-x86/bin/zipalign"
    android_jar = tree_root / "prebuilts/sdk/34/public/android.jar"
    if not android_jar.is_file():
        android_jar = tree_root / "prebuilts/sdk/current/public/android.jar"
    pem = tree_root / "build/target/product/security/testkey.x509.pem"
    pk8 = tree_root / "build/target/product/security/testkey.pk8"
    javac = tree_root / "prebuilts/jdk/jdk21/linux-x86/bin/javac"
    if not javac.is_file():
        javac = shutil.which("javac")
    java = tree_root / "prebuilts/jdk/jdk21/linux-x86/bin/java"
    if not java.is_file():
        java = shutil.which("java")
    for tool, label in ((aapt2, "aapt2"), (d8_jar, "d8.jar"), (apksigner_jar, "apksigner.jar"),
                        (zipalign, "zipalign"), (android_jar, "android.jar"),
                        (pem, "testkey.x509.pem"), (pk8, "testkey.pk8"),
                        (javac, "javac"), (java, "java")):
        if not tool or not Path(tool).is_file():
            raise SystemExit(f"缺少构建工具 {label}: {tool}")

    manifest = src_dir / "AndroidManifest.xml"
    res_dir = src_dir / "res"
    java_files = sorted(str(p) for p in (src_dir / "src").rglob("*.java"))
    if not java_files:
        raise SystemExit("未找到 Java 源文件")

    tmp = Path(tempfile.mkdtemp(prefix="nx819j-flasher-apk-"))
    try:
        print("[apk] 1/6 编译资源")
        res_zip = tmp / "res.zip"
        run([aapt2, "compile", "--dir", res_dir, "-o", res_zip])
        base_apk = tmp / "base.apk"
        run([aapt2, "link", "-o", base_apk, "-I", android_jar,
             "--manifest", manifest, res_zip])

        print("[apk] 2/6 编译 Java")
        classes_dir = tmp / "classes"
        classes_dir.mkdir()
        run([javac, "-source", "8", "-target", "8", "-Xlint:-options",
             "-encoding", "UTF-8", "-bootclasspath", android_jar,
             "-d", classes_dir] + java_files)

        print("[apk] 3/6 转换 dex")
        dex_dir = tmp / "dex"
        dex_dir.mkdir()
        class_files = sorted(str(p) for p in classes_dir.rglob("*.class"))
        run([java, "-Xmx2G", "-cp", d8_jar, "com.android.tools.r8.D8",
             "--release", "--min-api", "24", "--lib", android_jar,
             "--output", dex_dir] + class_files)
        dex = dex_dir / "classes.dex"
        if not dex.is_file():
            raise SystemExit("d8 未生成 classes.dex")

        print("[apk] 4/6 打包 APK（payload/更新器以 Stored 存放）")
        unsigned = tmp / "unsigned.apk"
        with zipfile.ZipFile(base_apk) as base, \
                zipfile.ZipFile(unsigned, "w", allowZip64=True) as out:
            for info in base.infolist():
                if info.is_dir():
                    continue
                data = base.read(info.filename)
                # resources.arsc 在 targetSdk>=30 时必须不压缩
                compress = zipfile.ZIP_STORED if info.filename == "resources.arsc" else info.compress_type
                copy_apk_entry(out, info, data, compress)
            add_entry(out, "classes.dex", dex.read_bytes(), zipfile.ZIP_DEFLATED)
            add_entry(out, "assets/recovery.meta", meta, zipfile.ZIP_DEFLATED)
            add_entry(out, "assets/nx819j-vendorboot-update.bin", helper,
                      zipfile.ZIP_STORED, mode=0o755)
            add_entry(out, "assets/recovery.cpio.lz4", payload, zipfile.ZIP_STORED)

        print("[apk] 5/6 zipalign")
        aligned = tmp / "aligned.apk"
        run([zipalign, "-f", "-p", "4", unsigned, aligned])

        print("[apk] 6/6 apksigner 签名 (AOSP testkey)")
        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        tmp_out = output.with_name(output.name + ".tmp")
        if tmp_out.exists():
            tmp_out.unlink()
        run([java, "-Xmx2G", "-jar", apksigner_jar, "sign",
             "--key", pk8, "--cert", pem,
             "--min-sdk-version", "24",
             "--v1-signing-enabled", "true",
             "--v2-signing-enabled", "true",
             "--v3-signing-enabled", "true",
             "--out", tmp_out, aligned])
        os.replace(tmp_out, output)
        os.chmod(output, 0o644)

        verify = subprocess.run([str(java), "-Xmx2G", "-jar", str(apksigner_jar),
                                 "verify", "--verbose", "--print-certs", str(output)],
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if verify.returncode != 0:
            raise SystemExit("APK 签名校验失败:\n" + (verify.stdout or ""))

        final = output.read_bytes()
        print(f"[apk] {output}")
        print(f"  recovery fragment: {len(payload)} bytes sha256={mr.sha256_hex(payload)}")
        print(f"  apk size: {len(final)} bytes sha256={mr.sha256_hex(final)}")
        cert_line = next((l.strip() for l in verify.stdout.splitlines()
                          if "Signer #1 certificate DN:" in l), "")
        if cert_line:
            print(f"  {cert_line}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
