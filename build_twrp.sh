#!/bin/bash
# NX819J (REDMAGIC 12 Pro+) TWRP 本地完整构建脚本(含全部补丁,单文件自给自足)
#
# 用法:
#   ./build_twrp.sh              # 增量构建(默认 -j10,失败自动重试)
#   ./build_twrp.sh --sync       # 先 repo sync + 拉设备树最新代码再构建
#   ./build_twrp.sh --clean      # 清 out 全量构建
#   JOBS=16 ./build_twrp.sh      # 指定并行度
#
# 产物: out/target/product/NX819J/vendor_boot.img (TWRP recovery 位于 recovery fragment)
#       并复制为 out/target/product/NX819J/TWRP-3.7.1-17-NX819J-<日期>.img
#       以及可直接在 TWRP 里卡刷的 TWRP-3.7.1-17-NX819J-<日期>-recovery.zip

set -euo pipefail
cd "$(dirname "$0")"

JOBS="${JOBS:-10}"
LUNCH_COMBO="twrp_NX819J-bp2a-eng"   # 统一使用 bp2a(对应 BUILD_ID BP2A.250605.031.A2)
DEVICE_DIR="device/nubia/NX819J"
MANIFEST_URL="${TWRP_MANIFEST_URL:-https://github.com/TWRP-Test/platform_manifest_twrp_aosp}"
MANIFEST_REVISION="${TWRP_MANIFEST_REVISION:-814b553116ceedde197f70389cff9661d81d8337}"
WPA_REVISION="aef6ca77326c453b3c0884fdd5a710039bd21194"
P7ZIP_REVISION="6819e2dc1917e1267babddc6391cea56ead7123d"
RETRIES=3

DO_SYNC=false
DO_CLEAN=false
for arg in "$@"; do
	case "$arg" in
		--sync)  DO_SYNC=true ;;
		--clean) DO_CLEAN=true ;;
		*) echo "未知参数: $arg"; exit 1 ;;
	esac
done

echo "==> [1/5] 同步源码"
if $DO_SYNC; then
	repo init -u "$MANIFEST_URL" -b twrp-16.0 --depth=1
	git -C .repo/manifests fetch --depth=1 origin "$MANIFEST_REVISION"
	git -C .repo/manifests checkout -B default "$MANIFEST_REVISION"
	mkdir -p .repo/local_manifests
	cp -f "$DEVICE_DIR/patches/twrp-pins.xml" .repo/local_manifests/twrp-pins.xml
	if [ -f "$DEVICE_DIR/patches/twrp-sparse.xml" ]; then
		cp -f "$DEVICE_DIR/patches/twrp-sparse.xml" .repo/local_manifests/twrp-sparse.xml
	fi
	repo sync -j"$JOBS" --no-tags
	git -C "$DEVICE_DIR" pull --rebase || true
else
	echo "    跳过(加 --sync 开启)"
fi

echo "==> [2/5] 清理"
if $DO_CLEAN; then
	rm -rf out
	echo "    out/ 已删除"
else
	echo "    增量构建(加 --clean 全量)"
fi

echo "==> [3/5] 应用补丁(幂等)"

checkout_pinned_repo() {
	local url="$1" revision="$2" path="$3"
	if [ ! -d "$path" ]; then
		git clone --depth=1 "$url" "$path"
	fi
	if ! git -C "$path" rev-parse --git-dir >/dev/null 2>&1; then
		echo "错误:$path 已存在但不是 Git 仓库" >&2
		return 1
	fi
	if ! git -C "$path" cat-file -e "$revision^{commit}" 2>/dev/null; then
		if git -C "$path" remote get-url origin >/dev/null 2>&1; then
			git -C "$path" fetch --depth=1 origin "$revision"
		else
			git -C "$path" fetch --depth=1 "$url" "$revision"
		fi
	fi
	git -C "$path" checkout --detach "$revision"
}

checkout_pinned_repo https://android.googlesource.com/platform/external/wpa_supplicant_8 \
	"$WPA_REVISION" external/wpa_supplicant_8
checkout_pinned_repo https://github.com/p7zip-project/p7zip \
	"$P7ZIP_REVISION" external/p7zip
cp -f "$DEVICE_DIR/patches/p7zip_Android.bp" external/p7zip/Android.bp

# zstd 用 manifest 里 external/zstd 官方 CLI,无需额外克隆

python3 - <<'PY'
from pathlib import Path

def patch(name, path, old, new, append=False, skip_if=None):
    """幂等替换补丁:new 已存在则跳过;append=True 时把 new 追加到文件尾。"""
    p = Path(path)
    text = p.read_text()
    if skip_if and skip_if in text:
        print(f"[skip] {name}")
        return
    if new in text:
        print(f"[skip] {name}")
        return
    if append:
        p.write_text(text + new)
        print(f"[done] {name}")
        return
    if old not in text:
        alt_old = old.replace(".at(itemindex)", "[itemindex]")
        if alt_old in text:
            old = alt_old
    assert old in text, f"{name}: 锚点未找到,源码可能已变更,需要更新补丁"
    p.write_text(text.replace(old, new))
    print(f"[done] {name}")

# HTTPS 使用系统 CA 的 recovery 变体
patch("CA certificates recovery variant",
    "system/ca-certificates/Android.bp",
    '    name: "cacerts",\n    srcs: ["files/*"],',
    '    name: "cacerts",\n    recovery_available: true,\n    srcs: ["files/*"],')

# clang-r536225 的 compiler-rt builtins(sme-abi-init.c) 引用 __getauxval,
# 而本树 bionic 只导出 getauxval(clang 20 builtins 已改用 getauxval)。
# 补一个别名并加入 libc 导出符号表,否则 init_first_stage 等静态程序链接失败。
patch("TWRP version 3.7.1_17",
    "bootable/recovery/variables.h",
    '#define TW_MAIN_VERSION_STR       "3.7.1_16"',
    '#define TW_MAIN_VERSION_STR       "3.7.1_17"')

patch("bionic __getauxval alias",
    "bionic/libc/bionic/getauxval.cpp",
    '''extern "C" unsigned long getauxval(unsigned long type) __attribute__((no_sanitize("hwaddress"))) {
  bool exists;
  unsigned long result = __bionic_getauxval(type, &exists);
  if (!exists) errno = ENOENT;
  return result;
}''',
    '''extern "C" unsigned long getauxval(unsigned long type) __attribute__((no_sanitize("hwaddress"))) {
  bool exists;
  unsigned long result = __bionic_getauxval(type, &exists);
  if (!exists) errno = ENOENT;
  return result;
}

// Compatibility for older compiler-rt builtins (e.g. clang-r536225) which call
// __getauxval on Android.
extern "C" unsigned long __getauxval(unsigned long type) {
  return getauxval(type);
}''')

patch("bionic __getauxval map entry",
    "bionic/libc/libc.map.txt",
    "    getauxval;\n",
    "    getauxval;\n    __getauxval;\n")

# 瘦身主题包:主题 zip 里与 /twres/images 相同的图片不再打包,加载时回退到 /twres。
patch("gui images fallback to /twres",
    "bootable/recovery/gui/resources.cpp",
    "\telse if (!pZip)\n\t{\n\t\t// File name in xml may have included .png so try without adding .png\n\t\trc = res_create_surface(file.c_str(), surface);\n\t}",
    "\telse\n\t{\n\t\t// Fall back to /twres/images for files shared with the base theme (slim zips).\n\t\tstd::string fallback = std::string(TWRES \"images/\") + file + \".png\";\n\t\tif (access(fallback.c_str(), F_OK) == 0)\n\t\t\trc = res_create_surface(fallback.c_str(), surface);\n\t\telse if (!pZip)\n\t\t\trc = res_create_surface(file.c_str(), surface);\n\t\telse {\n\t\t\tfallback = std::string(TWRES \"images/\") + file;\n\t\t\tif (access(fallback.c_str(), F_OK) == 0)\n\t\t\t\trc = res_create_surface(fallback.c_str(), surface);\n\t\t}\n\t}")

# 瘦身主题包:语言 XML 只在 zip 根目录保留一份,加载时回退到根目录的 <lang>.xml。
patch("gui theme language fallback to zip root",
    "bootable/recovery/gui/pages.cpp",
    "\tlanguageFile = LoadFileToBuffer(\"languages/\" + curlang + \".xml\", ctx.zip);\n\tif (!languageFile) languageFile = LoadFileToBuffer(\"languages/en.xml\", ctx.zip);\n",
    "\tlanguageFile = LoadFileToBuffer(\"languages/\" + curlang + \".xml\", ctx.zip);\n\tif (!languageFile) languageFile = LoadFileToBuffer(\"languages/en.xml\", ctx.zip);\n\t// Slim theme zips keep language XMLs at the zip root only.\n\tif (!languageFile) languageFile = LoadFileToBuffer(curlang + \".xml\", ctx.zip);\n\tif (!languageFile) languageFile = LoadFileToBuffer(\"en.xml\", ctx.zip);\n")

# Android 17 的 qti-keymint-hal 上报 KeyMint v5(hal_version 500),本树 Android 16
# keystore2 只认到 v4,否则 panic: unexpected hal_version Some(500)。
patch("keystore2 KeyMint v5 support",
    "system/security/keystore2/src/globals.rs",
    "Some(400) | Some(300) | Some(200) => {",
    "Some(500) | Some(400) | Some(300) | Some(200) => {")

# keystore2 改为 disabled,由 prepdecrypt.sh 在属性修正、KeyMint/Gatekeeper
# 起来后再 ctl.start,避免用 TWRP 占位版本号初始化 KeyMint。
patch("keystore2 deferred start",
    "bootable/recovery/etc/init/keystore2.rc",
    "on late-init\n    start keystore2\n\nservice keystore2 /system/bin/keystore2 /tmp/misc/keystore\n    class early_hal\n",
    "service keystore2 /system/bin/keystore2 /tmp/misc/keystore\n    class early_hal\n    disabled\n")

# Android 17 内核固件加载新增 firmware_load 权限;本树 sepolicy 没有该向量,
# haptic 等内核驱动加载 firmware 被拒(permissive=0)。
patch("sepolicy firmware_load access vector",
    "system/sepolicy/private/access_vectors",
    "\tmodule_load\n}",
    "\tmodule_load\n\tfirmware_load\n}")
patch("sepolicy kernel firmware_load allow",
    "system/sepolicy/private/kernel.te",
    "typeattribute kernel coredomain;\n",
    "typeattribute kernel coredomain;\nallow kernel self:system firmware_load;\n")

# 1 wpa_supplicant recovery 编译目标
patch("wpa_supplicant recovery targets",
    "external/wpa_supplicant_8/wpa_supplicant/Android.bp",
    None,
    r'''
cc_binary {
    name: "wpa_cli_recovery",
    recovery: true,
    srcs: [
        "wpa_cli.c",
        "src/common/cli.c",
        "src/common/wpa_ctrl.c",
        "src/utils/common.c",
        "src/utils/edit.c",
        "src/utils/eloop.c",
        "src/utils/os_unix.c",
        "src/utils/wpa_debug.c",
    ],
    shared_libs: [
        "libcutils",
        "liblog",
    ],
    defaults: [
        "wpa_supplicant_no_aidl_cflags_default",
        "wpa_supplicant_includes_default",
    ],
}
cc_binary {
    name: "wpa_supplicant_recovery",
    recovery: true,
    shared_libs: [
        "libc",
        "libcrypto",
        "libcutils",
        "libkeystore-engine-wifi-hidl",
        "liblog",
        "libnl",
        "libssl",
    ],
    defaults: [
        "wpa_supplicant_srcs_default",
        "wpa_supplicant_no_aidl_cflags_default",
        "wpa_supplicant_includes_default",
    ],
}
''',
    append=True)

# 2 触屏:按键事件放行 BTN_TOUCH/BTN_TOOL_FINGER
patch("touch key events",
    "bootable/recovery/minuitwrp/events.cpp",
    "\t// Handle keyboard events, value of 1 indicates key down, 0 indicates key up\n"
    "\tif (ev->type == EV_KEY) {\n"
    "\t\treturn 0;\n"
    "\t}\n",
    "\t// Handle keyboard events, value of 1 indicates key down, 0 indicates key up\n"
    "\tif (ev->type == EV_KEY) {\n"
    "\t\tif (ev->code == BTN_TOUCH || ev->code == BTN_TOOL_FINGER)\n"
    "\t\t\treturn 1;\n"
    "\t\treturn 0;\n"
    "\t}\n")

# 3 触屏:高分屏坐标缩放
patch("touch coordinate scaling",
    "bootable/recovery/minuitwrp/events.cpp",
    "    *x = (p->x - p->xi.minimum) * (fb_width - 1) / (p->xi.maximum - p->xi.minimum);\n"
    "    *y = (p->y - p->yi.minimum) * (fb_height - 1) / (p->yi.maximum - p->yi.minimum);\n",
    "    if (p->xi.maximum > fb_width * 4 && p->yi.maximum > fb_height * 4 &&\n"
    "        p->x >= 0 && p->x < fb_width && p->y >= 0 && p->y < fb_height) {\n"
    "        *x = p->x;\n"
    "        *y = p->y;\n"
    "    } else {\n"
    "        *x = (p->x - p->xi.minimum) * (fb_width - 1) / (p->xi.maximum - p->xi.minimum);\n"
    "        *y = (p->y - p->yi.minimum) * (fb_height - 1) / (p->yi.maximum - p->yi.minimum);\n"
    "    }\n")

# 4 震动:ZTE 马达 sysfs 路径
patch("haptics sysfs paths",
    "bootable/recovery/minuitwrp/events.cpp",
    '#define LEDS_HAPTICS_DURATION_FILE\t"/sys/class/leds/vibrator/duration"\n'
    '#define LEDS_HAPTICS_ACTIVATE_FILE\t"/sys/class/leds/vibrator/activate"\n',
    '#define LEDS_HAPTICS_DURATION_FILE\t"/sys/class/leds/zte_vibrator/duration_aw"\n'
    '#define LEDS_HAPTICS_ACTIVATE_FILE\t"/sys/class/leds/zte_vibrator/activate_aw"\n')

# 5 开机解密:Decrypt_DE 重试 -> 500x20ms(等 keymint/gatekeeper HAL 就绪)
# 上游 d56473ebdc "Don't retry Decrypt_DE" 已把 3x2ms 重试改成单次调用,两种锚点都认
NEW5 = ("\t// keymint/gatekeeper/secretkeeper HALs may still be starting when TWRP\n"
    "\t// gets here (the keymint TEE channel alone can take seconds). 3x2ms is\n"
    "\t// not nearly enough; wait up to ~10s so the decrypt page reliably shows.\n"
    "\tint retry_count = 500;\n"
    "\twhile (!android::keystore::Decrypt_DE() && --retry_count)\n"
    "\t\tusleep(20000);\n"
    "\tif (retry_count > 0) {\n")
LEGACY5 = ("\tint retry_count = 3;\n"
    "\twhile (!android::keystore::Decrypt_DE() && --retry_count)\n"
    "\t\tusleep(2000);\n"
    "\tif (retry_count > 0) {\n")
SINGLE5 = ("\t// Not retried: every attempt installs keys and touches the key directories\n"
    "\t// again, so a retry only widens the damage when the first one went wrong.\n"
    "\tif (android::keystore::Decrypt_DE()) {\n")
p5 = Path("bootable/recovery/partition.cpp")
t5 = p5.read_text()
if NEW5 in t5:
    print("[skip] Decrypt_DE boot retry")
elif SINGLE5 in t5:
    p5.write_text(t5.replace(SINGLE5, NEW5))
    print("[done] Decrypt_DE boot retry (upstream single-call variant)")
elif LEGACY5 in t5:
    p5.write_text(t5.replace(LEGACY5, NEW5))
    print("[done] Decrypt_DE boot retry (legacy upstream)")
else:
    raise SystemExit("Decrypt_DE boot retry: 锚点未找到,源码可能已变更")

# 6 WLAN 页:日志框下边缘 row16a -> row14a(不再盖住第一排按钮)
patch("wlan page logbox",
    "bootable/recovery/gui/theme/common/portrait.xml",
    '<borderedlogbox toprow="%row3_y%" bottomrow="%row16a_y%"',
    '<borderedlogbox toprow="%row3_y%" bottomrow="%row14a_y%"')


# 9 下载进度显示:新增 romdl GUI 动作(实时输出 + 进度条)
patch("romdl action decl",
    "bootable/recovery/gui/objects.hpp",
    "\tint terminalcommand(std::string arg);",
    "\tint terminalcommand(std::string arg);\n\tint romdl(std::string arg);")
patch("romdl action register",
    "bootable/recovery/gui/action.cpp",
    "\t\tADD_ACTION(terminalcommand);",
    "\t\tADD_ACTION(terminalcommand);\n\t\tADD_ACTION(romdl);")
def romdl_impl():
    p = Path("bootable/recovery/gui/action.cpp")
    text = p.read_text()
    if "int GUIAction::romdl(" in text:
        print("[skip] romdl action impl")
        return
    anchor = "int GUIAction::terminalcommand(std::string arg)\n{"
    assert anchor in text, "romdl_impl: 锚点未找到"
    print("[done] romdl action impl")
    p.write_text(text.replace(anchor, """int GUIAction::romdl(std::string arg)
{
	int op_status = 0;
	operation_start("ROM Download");
	if (arg.empty()) {
		gui_print("未设置下载地址\\n");
		operation_end(1);
		return 0;
	}
	if (simulate) {
		simulate_progress_bar();
		operation_end(op_status);
		return 0;
	}
	std::string command = "romdl.sh " + RecoveryShellQuote(arg) + " 2>&1";
	LOGINFO("romdl command: '%s'\\n", command.c_str());
	FILE* fp = popen(command.c_str(), "r");
	if (fp == NULL) {
		gui_print("无法启动下载: %s\\n", strerror(errno));
		operation_end(1);
		return 0;
	}
	char line[512];
	while (fgets(line, sizeof(line), fp) != NULL) {
		gui_print("%s", line);
		int pct = 0;
		long got = 0, total = 0;
		if (sscanf(line, "nxdl: %d%% (%ld/%ld bytes)", &pct, &got, &total) == 3)
			DataManager::SetValue("ui_progress", pct);
	}
	int rc = pclose(fp);
	if (rc != 0) {
		op_status = 1;
	} else {
		DataManager::SetValue("ui_progress", 100);
	}
	operation_end(op_status);
	return 0;
}

""" + anchor, 1))

def shell_quote_helper():
    p = Path("bootable/recovery/gui/action.cpp")
    text = p.read_text()
    if "std::string RecoveryShellQuote(" in text:
        print("[skip] recovery shell quote helper")
        return
    anchor = "int GUIAction::romdl(std::string arg)\n{"
    if anchor not in text:
        anchor = "int GUIAction::terminalcommand(std::string arg)\n{"
    assert anchor in text, "shell_quote_helper: 锚点未找到"
    helper = r'''static std::string RecoveryShellQuote(const std::string& value)
{
	std::string quoted = "'";
	for (char c : value) {
		if (c == '\'')
			quoted += "'\\''";
		else
			quoted += c;
	}
	quoted += "'";
	return quoted;
}

'''
    p.write_text(text.replace(anchor, helper + anchor, 1))
    print("[done] recovery shell quote helper")

shell_quote_helper()
romdl_impl()

# 9b 停止下载(romdlstop)+ Wi-Fi 状态检查(wlancheck)动作
patch("romdlstop wlancheck decl",
    "bootable/recovery/gui/objects.hpp",
    "\tint romdl(std::string arg);",
    "\tint romdl(std::string arg);\n\tint romdlstop(std::string arg);\n\tint wlancheck(std::string arg);")
patch("romdlstop wlancheck register",
    "bootable/recovery/gui/action.cpp",
    "\t\tADD_ACTION(togglebacklight);",
    "\t\tADD_ACTION(togglebacklight);\n\t\tADD_ACTION(wlancheck);")
patch("romdlstop register",
    "bootable/recovery/gui/action.cpp",
    "\t\tADD_ACTION(romdl);",
    "\t\tADD_ACTION(romdl);\n\t\tADD_ACTION(romdlstop);")
patch("romdl cancel flag reset",
    "bootable/recovery/gui/action.cpp",
    '\toperation_start("ROM Download");',
    '\toperation_start("ROM Download");\n\tDataManager::SetValue("tw_romdl_cancel", 0);')
# 跳过判断用特征行:9d 解析块插入后整段 new 不再是子串
if 'GetIntValue("tw_romdl_cancel"))\n\t\t\tbreak;' in Path("bootable/recovery/gui/action.cpp").read_text():
    print("[skip] romdl cancel check in loop")
else:
    patch("romdl cancel check in loop",
        "bootable/recovery/gui/action.cpp",
        '\twhile (fgets(line, sizeof(line), fp) != NULL) {\n\t\tgui_print("%s", line);',
        '\twhile (fgets(line, sizeof(line), fp) != NULL) {\n\t\tif (DataManager::GetIntValue("tw_romdl_cancel"))\n\t\t\tbreak;\n\t\tgui_print("%s", line);')
patch("romdl cancel result",
    "bootable/recovery/gui/action.cpp",
    '\tint rc = pclose(fp);\n\tif (rc != 0) {\n\t\top_status = 1;\n\t} else {\n\t\tDataManager::SetValue("ui_progress", 100);\n\t}',
    '\tint rc = pclose(fp);\n\tif (DataManager::GetIntValue("tw_romdl_cancel")) {\n\t\tgui_print("下载已停止\\n");\n\t\top_status = 1;\n\t} else if (rc != 0) {\n\t\top_status = 1;\n\t} else {\n\t\tDataManager::SetValue("ui_progress", 100);\n\t}')
def romdlstop_impl():
    p = Path("bootable/recovery/gui/action.cpp")
    text = p.read_text()
    if "int GUIAction::romdlstop(" in text:
        print("[skip] romdlstop wlancheck impl")
        return
    anchor = "int GUIAction::terminalcommand(std::string arg)\n{"
    assert anchor in text, "romdlstop_impl: 锚点未找到"
    print("[done] romdlstop wlancheck impl")
    p.write_text(text.replace(anchor, """int GUIAction::romdlstop(std::string arg __unused)
{
	DataManager::SetValue("tw_romdl_cancel", 1);
	gui_print("正在停止下载...\\n");
	TWFunc::Exec_Cmd("pkill nxdl; pkill -f romdl.sh");
	return 0;
}

int GUIAction::wlancheck(std::string arg __unused)
{
	std::string out;
	TWFunc::Exec_Cmd("ifconfig wlan0 2>/dev/null", out, false);
	bool connected = out.find("inet addr:") != std::string::npos || out.find(" inet ") != std::string::npos;
	DataManager::SetValue("tw_wlan_connected", connected ? 1 : 0);
	return 0;
}

""" + anchor, 1))

romdlstop_impl()

# 9c 取消下载走独立 cancel 线程(否则排队冲突报线程错误;跳过判断兼容 otaripstop 扩展)
if 'func == "cancelbackup" || func == "romdlstop"' in Path("bootable/recovery/gui/action.cpp").read_text():
    print("[skip] romdlstop cancel thread")
else:
    patch("romdlstop cancel thread",
        "bootable/recovery/gui/action.cpp",
        '\tif (needsThread) {\n\t\tif (func == "cancelbackup")\n\t\t\treturn THREAD_CANCEL;',
        '\tif (needsThread) {\n\t\tif (func == "cancelbackup" || func == "romdlstop")\n\t\t\treturn THREAD_CANCEL;')

# 9d 下载完成后一键刷机:ROMDL_FILE 标记 -> tw_romdl_file,完成页重启按钮换成安装
patch("romdl file var clear on start",
    "bootable/recovery/gui/action.cpp",
    '\toperation_start("ROM Download");\n\tDataManager::SetValue("tw_romdl_cancel", 0);',
    '\toperation_start("ROM Download");\n\tDataManager::SetValue("tw_romdl_cancel", 0);\n\tDataManager::SetValue("tw_romdl_file", "");')
# 新树此时 otarip 尚未由下方 otarip_impl() 插入,改为仅对旧树迁移;新树在插入模板里自带清空
if 'operation_start("OTA Extract");' in Path("bootable/recovery/gui/action.cpp").read_text():
    patch("romdl file var clear on otarip",
        "bootable/recovery/gui/action.cpp",
        '\toperation_start("OTA Extract");\n\tDataManager::SetValue("tw_otarip_cancel", 0);',
        '\toperation_start("OTA Extract");\n\tDataManager::SetValue("tw_otarip_cancel", 0);\n\tDataManager::SetValue("tw_romdl_file", "");')
else:
    print("[skip] romdl file var clear on otarip (inserted with otarip_impl)")
patch("romdl file marker parse",
    "bootable/recovery/gui/action.cpp",
    '\t\tgui_print("%s", line);\n\t\tint pct = 0;',
    '\t\tif (strncmp(line, "ROMDL_FILE:", 11) == 0) {\n'
    '\t\t\tstd::string dl(line + 11);\n'
    '\t\t\twhile (!dl.empty() && (dl.back() == \'\\n\' || dl.back() == \'\\r\'))\n'
    '\t\t\t\tdl.pop_back();\n'
    '\t\t\tDataManager::SetValue("tw_romdl_file", dl);\n'
    '\t\t\tcontinue;\n'
    '\t\t}\n'
    '\t\tgui_print("%s", line);\n\t\tint pct = 0;')

def romdl_install_button():
    theme = Path("bootable/recovery/gui/theme/common/portrait.xml")
    text = theme.read_text()
    # 注意 TWRP 条件在 var2 为空时的语义(object.cpp isConditionTrue):
    # 不带 op = "变量非空为真",op="!=" = "变量为空为真",与直觉相反。
    # 所以:重启按钮(文件为空时显示)要带 op="!=",安装按钮反而不能带。
    good_reboot = ("\t\t\t\t<condition var1=\"tw_romdl_file\" op=\"!=\" var2=\"\"/>\n"
                   "\t\t\t\t<placement x=\"%center_x%\" y=\"%row21a_y%\"/>\n"
                   "\t\t\t\t<text>{@reboot_system_btn=Reboot System}</text>")
    if good_reboot in text:
        print("[skip] romdl install button")
        return
    # 迁移 2026-08-01 版:两个按钮的条件写反了,直接互换
    bad_reboot = good_reboot.replace(' op="!="', "")
    bad_install = ("\t\t\t\t<condition var1=\"tw_romdl_file\" op=\"!=\" var2=\"\"/>\n"
                   "\t\t\t\t<placement x=\"%center_x%\" y=\"%row21a_y%\"/>\n"
                   "\t\t\t\t<text>{@install_btn=Install}</text>")
    good_install = bad_install.replace(' op="!="', "")
    if bad_reboot in text and bad_install in text:
        text = text.replace(bad_reboot, good_reboot).replace(bad_install, good_install)
        theme.write_text(text)
        print("[done] romdl install button (fix inverted conditions)")
        return
    old = ("\t\t\t<button style=\"main_button_half_height\">\n"
           "\t\t\t\t<placement x=\"%center_x%\" y=\"%row21a_y%\"/>\n"
           "\t\t\t\t<text>{@reboot_system_btn=Reboot System}</text>\n"
           "\t\t\t\t<actions>\n"
           "\t\t\t\t\t<action function=\"set\">tw_back=main2</action>\n"
           "\t\t\t\t\t<action function=\"page\">reboot_system_routine</action>\n"
           "\t\t\t\t</actions>\n"
           "\t\t\t</button>")
    new = ("\t\t\t<button style=\"main_button_half_height\">\n"
           "\t\t\t\t<condition var1=\"tw_romdl_file\" op=\"!=\" var2=\"\"/>\n"
           "\t\t\t\t<placement x=\"%center_x%\" y=\"%row21a_y%\"/>\n"
           "\t\t\t\t<text>{@reboot_system_btn=Reboot System}</text>\n"
           "\t\t\t\t<actions>\n"
           "\t\t\t\t\t<action function=\"set\">tw_back=main2</action>\n"
           "\t\t\t\t\t<action function=\"page\">reboot_system_routine</action>\n"
           "\t\t\t\t</actions>\n"
           "\t\t\t</button>\n"
           "\n"
           "\t\t\t<!-- ROM 下载成功时替换上面的重启按钮:安装刚下载的包 -->\n"
           "\t\t\t<button style=\"main_button_half_height\">\n"
           "\t\t\t\t<condition var1=\"tw_romdl_file\" var2=\"\"/>\n"
           "\t\t\t\t<placement x=\"%center_x%\" y=\"%row21a_y%\"/>\n"
           "\t\t\t\t<text>{@install_btn=Install}</text>\n"
           "\t\t\t\t<actions>\n"
           "\t\t\t\t\t<action function=\"set\">tw_filename=%tw_romdl_file%</action>\n"
           "\t\t\t\t\t<action function=\"set\">tw_file=%tw_romdl_file%</action>\n"
           "\t\t\t\t\t<action function=\"set\">tw_zip_location=/sdcard/Download</action>\n"
           "\t\t\t\t\t<action function=\"queuezip\"/>\n"
           "\t\t\t\t\t<action function=\"set\">tw_romdl_file=</action>\n"
           "\t\t\t\t\t<action function=\"page\">flash_confirm</action>\n"
           "\t\t\t\t</actions>\n"
           "\t\t\t</button>")
    assert text.count(old) == 1, "romdl_install_button: 锚点不唯一或未找到,主题可能已变更"
    theme.write_text(text.replace(old, new))
    print("[done] romdl install button")

romdl_install_button()

# 9e 主题中心:themectl 动作(同步复制/删除 ui.zip 后 RequestReload,避免
#    terminalcommand 线程竞争);高级页"重载主题"入口换成主题中心页,
#    主题包存 recovery/root/twres/themes/ 随 ramdisk 发布
def insert_before_unique(name, path, anchor, block, marker):
    """在 anchor 行前插入 block;marker(块内独有的单行)已存在则跳过。"""
    p = Path(path)
    text = p.read_text()
    if marker in text:
        print(f"[skip] {name}")
        return
    assert anchor in text, f"{name}: 锚点未找到,源码可能已变更,需要更新补丁"
    p.write_text(text.replace(anchor, block + anchor, 1))
    print(f"[done] {name}")

insert_before_unique("themectl decl",
    "bootable/recovery/gui/objects.hpp",
    "\tint killterminal(std::string arg);",
    "\tint themectl(std::string arg);\n",
    "\tint themectl(std::string arg);")
insert_before_unique("themectl register",
    "bootable/recovery/gui/action.cpp",
    "\t\tADD_ACTION(reflashtwrp);",
    "\t\tADD_ACTION(themectl);\n",
    "\t\tADD_ACTION(themectl);")

def themectl_impl():
    p = Path("bootable/recovery/gui/action.cpp")
    text = p.read_text()
    if "int GUIAction::themectl(" in text:
        print("[skip] themectl impl")
        return
    anchor = "int GUIAction::terminalcommand(std::string arg)\n{"
    assert anchor in text, "themectl_impl: 锚点未找到"
    p.write_text(text.replace(anchor, """int GUIAction::themectl(std::string arg)
{
	if (arg.empty())
		TWFunc::Exec_Cmd("rm -f /sdcard/TWRP/theme/ui.zip /persist/TWRP/active_theme && rm -rf /persist/TWRP/theme");
	else
		TWFunc::Exec_Cmd("mkdir -p /sdcard/TWRP/theme /persist/TWRP && cp \\"/twres/themes/" + arg + "\\" /sdcard/TWRP/theme/ui.zip && echo " + arg + " > /persist/TWRP/active_theme && rm -rf /persist/TWRP/theme");
	PageManager::RequestReload();
	return 0;
}

""" + anchor, 1))
    print("[done] themectl impl")

themectl_impl()

# 9e3 Skyward 搜索:输入关键词后按回车,按中英文关键词过滤真实功能入口
patch("skywardsearch decl",
    "bootable/recovery/gui/objects.hpp",
    "\tint themectl(std::string arg);",
    "\tint themectl(std::string arg);\n\tint skywardsearch(std::string arg);")
patch("skywardsearch register",
    "bootable/recovery/gui/action.cpp",
    "\t\tADD_ACTION(themectl);",
    "\t\tADD_ACTION(themectl);\n\t\tADD_ACTION(skywardsearch);")

def skywardsearch_impl():
    p = Path("bootable/recovery/gui/action.cpp")
    text = p.read_text()
    if "int GUIAction::skywardsearch(" in text:
        old_terms = '''\t\t{"install", "安装 刷机 刷入 install zip"},
\t\t{"backup", "备份 backup"},
\t\t{"restore", "恢复 restore"},
\t\t{"mount", "挂载 mount"},
\t\t{"wipe", "清除 清空 格式化 wipe format"},
\t\t{"advanced", "高级 工具 advanced"},
\t\t{"settings", "设置 settings"},
\t\t{"reboot", "重启 关机 reboot power"},
\t\t{"wlan", "wlan wifi 网络 无线"},
\t\t{"terminal", "终端 命令 terminal shell"},
\t\t{"files", "文件 文件管理 file files"},
\t\t{"theme", "主题 theme"},
\t\t{"extension", "扩展 下载 extension rom ota"},
\t\t{"display", "显示 亮度 振动 息屏 display brightness vibration"},
\t\t{"language", "语言 language"},
\t\t{"timezone", "时区 时间 timezone time"},'''
        new_terms = '''\t\t{"install", "安装 刷机 刷入 install zip anzhuang shuaji"},
\t\t{"backup", "备份 backup beifen"},
\t\t{"restore", "恢复 restore huifu"},
\t\t{"mount", "挂载 mount guazai"},
\t\t{"decrypt", "解密 解锁 密码 decrypt unlock jiemi jiesuo"},
\t\t{"wipe", "清除 清空 格式化 wipe format qingchu qingkong geshihua"},
\t\t{"advanced", "高级 工具 advanced gaoji gongju"},
\t\t{"settings", "设置 settings shezhi"},
\t\t{"reboot", "重启 关机 reboot power chongqi guanji"},
\t\t{"wlan", "wlan wifi 网络 无线 wangluo wuxian"},
\t\t{"terminal", "终端 命令 terminal shell zhongduan mingling"},
\t\t{"files", "文件 文件管理 file files wenjian"},
\t\t{"theme", "主题 theme zhuti"},
\t\t{"extension", "扩展 下载 extension rom ota kuozhan xiazai"},
\t\t{"display", "显示 亮度 振动 息屏 display brightness vibration xianshi liangdu zhendong xibing"},
\t\t{"language", "语言 language yuyan"},
\t\t{"timezone", "时区 时间 timezone time shiqu shijian"},'''
        if old_terms in text:
            p.write_text(text.replace(old_terms, new_terms, 1))
            print("[done] skywardsearch pinyin keywords")
        else:
            print("[skip] skywardsearch impl")
        return
    anchor = "int GUIAction::themectl(std::string arg)\n{"
    assert anchor in text, "skywardsearch impl: 锚点未找到"
    if "#include <algorithm>" not in text:
        text = text.replace("#include <fstream>", "#include <fstream>\n#include <algorithm>", 1)
    if "#include <cctype>" not in text:
        text = text.replace("#include <algorithm>", "#include <algorithm>\n#include <cctype>", 1)
    implementation = r'''int GUIAction::skywardsearch(std::string arg __unused)
{
	std::string query = DataManager::GetStrValue("tw_skyward_search");
	std::transform(query.begin(), query.end(), query.begin(),
		[](unsigned char c) { return std::tolower(c); });
	static const struct {
		const char* key;
		const char* terms;
	} entries[] = {
			{"decrypt", "解密 解锁 密码 decrypt unlock jiemi jiesuo"},
		{"install", "安装 刷机 刷入 install zip anzhuang shuaji"},
		{"backup", "备份 backup beifen"},
		{"restore", "恢复 restore huifu"},
		{"mount", "挂载 mount guazai"},
		{"wipe", "清除 清空 格式化 wipe format qingchu qingkong geshihua"},
		{"advanced", "高级 工具 advanced gaoji gongju"},
		{"settings", "设置 settings shezhi"},
		{"reboot", "重启 关机 reboot power chongqi guanji"},
		{"wlan", "wlan wifi 网络 无线 wangluo wuxian"},
		{"terminal", "终端 命令 terminal shell zhongduan mingling"},
		{"files", "文件 文件管理 file files wenjian"},
		{"theme", "主题 theme zhuti"},
		{"extension", "扩展 下载 extension rom ota kuozhan xiazai"},
		{"display", "显示 亮度 振动 息屏 display brightness vibration xianshi liangdu zhendong xibing"},
		{"language", "语言 language yuyan"},
		{"timezone", "时区 时间 timezone time shiqu shijian"},
	};
	int count = 0;
	for (const auto& entry : entries) {
		bool match = query.empty() || std::string(entry.terms).find(query) != std::string::npos;
		DataManager::SetValue(std::string("tw_search_") + entry.key, match ? 1 : 0);
		if (match)
			count++;
	}
	DataManager::SetValue("tw_skyward_search_count", count);
	DataManager::SetValue("tw_skyward_search_done", 1);
	return 0;
}

'''
    text = text.replace(anchor, implementation + anchor, 1)
    p.write_text(text)
    print("[done] skywardsearch impl")

skywardsearch_impl()
patch("skywardsearch complete pinyin keywords",
    "bootable/recovery/gui/action.cpp",
    '\t\t{"install", "安装 刷机 刷入 install zip anzhuang shuaji"},\n'
    '\t\t{"backup", "备份 backup beifen"},\n'
    '\t\t{"restore", "恢复 restore huifu"},\n'
    '\t\t{"mount", "挂载 mount guazai"},\n'
    '\t\t{"wipe", "清除 清空 格式化 wipe format qingchu qingkong geshihua"},\n'
    '\t\t{"advanced", "高级 工具 advanced gaoji gongju"},\n'
    '\t\t{"settings", "设置 settings shezhi"},\n'
    '\t\t{"reboot", "重启 关机 reboot power chongqi guanji"},\n'
    '\t\t{"wlan", "wlan wifi 网络 无线 wangluo wuxian"},\n'
    '\t\t{"terminal", "终端 命令 terminal shell zhongduan mingling"},\n'
    '\t\t{"files", "文件 文件管理 file files wenjian"},\n'
    '\t\t{"theme", "主题 theme zhuti"},\n'
    '\t\t{"extension", "扩展 下载 extension rom ota kuozhan xiazai"},\n'
    '\t\t{"display", "显示 亮度 振动 息屏 display brightness vibration xianshi liangdu zhendong xibing"},\n'
    '\t\t{"language", "语言 language yuyan"},\n'
    '\t\t{"timezone", "时区 时间 timezone time shiqu shijian"},',
    '\t\t{"decrypt", "解密 解锁 密码 decrypt unlock jiemi jiesuo jm js"},\n'
    '\t\t{"install", "安装 刷机 刷入 install zip anzhuang shuaji az sj"},\n'
    '\t\t{"backup", "备份 backup beifen bf"},\n'
    '\t\t{"restore", "恢复 restore huifu hf"},\n'
    '\t\t{"mount", "挂载 mount guazai gz"},\n'
    '\t\t{"wipe", "清除数据 清空 格式化 wipe format qingchushuju qingchu qingkong geshihua qcsj gsh"},\n'
    '\t\t{"advanced", "高级 工具 advanced gaoji gongju gj"},\n'
    '\t\t{"settings", "设置 settings shezhi sz"},\n'
    '\t\t{"reboot", "重启 关机 reboot power chongqi guanji cq gj"},\n'
    '\t\t{"wlan", "wlan wifi 网络 无线 wangluo wuxian wx wl"},\n'
    '\t\t{"terminal", "终端 命令 terminal shell zhongduan mingling zd"},\n'
    '\t\t{"files", "文件 文件管理 file files wenjian wenjianguanli wjgl"},\n'
    '\t\t{"sideload", "sideload adb 电脑 刷机 diannao shuaji dn sj"},\n'
    '\t\t{"filesystem", "文件系统 修复 fsck filesystem wenjianxitong wjxt xiufu xf"},\n'
    '\t\t{"logs", "日志 导出 log logs rizhi rz daochu dc"},\n'
    '\t\t{"brightness", "屏幕亮度 亮度 brightness pingmuliangdu pmld liangdu ld"},\n'
    '\t\t{"timeout", "息屏时间 屏幕超时 timeout screenoff xipingshijian xpsj"},\n'
    '\t\t{"specs", "全部参数与信息 全部参数 参数 设备信息 specs quanbucanshu canshu qbcs"},\n'
    '\t\t{"theme", "主题 theme zhuti zt"},\n'
    '\t\t{"extension", "扩展 下载 extension rom ota kuozhan xiazai kz xz"},\n'
    '\t\t{"display", "显示与交互 显示 亮度 振动 息屏 display brightness vibration xianshi liangdu zhendong xibing xs"},\n'
    '\t\t{"language", "语言 language yuyan yy"},\n'
    '\t\t{"timezone", "时区 时间 timezone time shiqu shijian sq"},')

def theme_center_page():
    theme = Path("bootable/recovery/gui/theme/common/portrait.xml")
    text = theme.read_text()
    old_item = ("\t\t\t\t<listitem name=\"{@reload_theme_btn=Reload Theme}\">\n"
                "\t\t\t\t\t<action function=\"reload\"/>\n"
                "\t\t\t\t</listitem>")
    new_item = ("\t\t\t\t<listitem name=\"主题中心\">\n"
                "\t\t\t\t\t<action function=\"page\">theme_center</action>\n"
                "\t\t\t\t</listitem>")
    page_block = Path("device/nubia/NX819J/patches/theme_center_page.xml").read_text()
    if new_item not in text:
        assert text.count(old_item) == 1, "theme_center_page: 重载主题入口未找到"
        text = text.replace(old_item, new_item)
    if '<page name="theme_center">' in text:
        if page_block in text:
            print("[skip] theme center page")
            return
        start = text.index('<page name="theme_center">')
        start = text.rindex('\n', 0, start) + 1
        end = text.index('</page>', start) + len('</page>')
        if text[end:end + 1] == '\n':
            end += 1
        text = text[:start] + page_block + text[end:]
    else:
        anchor = '\t\t<page name="advanced">'
        assert anchor in text, "theme_center_page: advanced 页锚点未找到"
        text = text.replace(anchor, page_block + anchor, 1)
    theme.write_text(text)
    print("[done] theme center page")

theme_center_page()

# 9e2 删除主题中心/扩展菜单/ROM下载/分区提取页底部的说明文字(官方主题同步处理)
def strip_hint_texts():
    theme = Path("bootable/recovery/gui/theme/common/portrait.xml")
    text = theme.read_text()
    hints = ["默认主题:恢复内置样式", "提示:应用主题需已解密内部存储",
             "ROM 下载:直链下载刷机包到", "分区提取:从官方 OTA 包提取",
             "下载文件保存到 内部存储/Download", "下载完成后到 安装 页面选择刷入",
             "镜像输出到 内部存储/Download", "提取后到 安装 页选 Install Image"]
    if not any(h in text for h in hints):
        print("[skip] strip hint texts")
        return
    for h in hints:
        i = text.find(h)
        if i < 0:
            continue
        s = text.rfind('<text style="text_m">', 0, i)
        e = text.index('</text>', text.index('</text>', i) + 7) + 7
        if text[e:e+1] == '\n':
            e += 1
        text = text[:s] + text[e:]
    theme.write_text(text)
    print("[done] strip hint texts")

strip_hint_texts()

# 9f 各主题启动图与官方资源共存,开机按 active_theme 内容选择(9m)
def theme_splashes():
    import hashlib
    md5 = lambda p: hashlib.md5(p.read_bytes()).hexdigest()
    jobs = [
        ("device/nubia/NX819J/themes/stock/splash.xml", "bootable/recovery/gui/theme/portrait_hdpi/splash.xml"),
        ("device/nubia/NX819J/patches/keqing_splash.xml", "bootable/recovery/gui/theme/portrait_hdpi/splash_keqing.xml"),
        ("device/nubia/NX819J/patches/skyward_splash.xml", "bootable/recovery/gui/theme/portrait_hdpi/splash_skyward.xml"),
        ("device/nubia/NX819J/themes/stock/images/splashlogo.png", "bootable/recovery/gui/theme/portrait_hdpi/images/splashlogo.png"),
        ("device/nubia/NX819J/themes/stock/images/splashteamwin.png", "bootable/recovery/gui/theme/portrait_hdpi/images/splashteamwin.png"),
        ("device/nubia/NX819J/themes/keqing/splashlogo.png", "bootable/recovery/gui/theme/portrait_hdpi/images/keqing_splash.png"),
        ("device/nubia/NX819J/themes/keqing/splashteamwin.png", "bootable/recovery/gui/theme/portrait_hdpi/images/keqing_teamwin.png"),
        ("device/nubia/NX819J/themes/skyward/splashlogo.png", "bootable/recovery/gui/theme/portrait_hdpi/images/skyward_splash.png"),
        ("device/nubia/NX819J/themes/skyward/splashteamwin.png", "bootable/recovery/gui/theme/portrait_hdpi/images/skyward_teamwin.png"),
    ]
    done = True
    for src, dst in jobs:
        src, dst = Path(src), Path(dst)
        if not src.exists():
            print(f"[warn] splash 缺文件 {src}")
            continue
        if not dst.exists() or md5(src) != md5(dst):
            dst.write_bytes(src.read_bytes())
            print(f"[done] {dst.name}")
            done = False
    if done:
        print("[skip] theme splashes")

theme_splashes()

patch("Skyward battery state variables",
    "bootable/recovery/twrp.cpp",
    'DataManager::SetValue("tw_battery", value);',
    'DataManager::SetValue("tw_battery", value);\n'
    '\t\t\tDataManager::SetValue("tw_battery_level", lastVal);\n'
    '\t\t\tDataManager::SetValue("tw_battery_charging", charging == \'+\' ? 1 : 0);')

patch("Skyward default-password decrypted state",
    "bootable/recovery/partitionmanager.cpp",
    'if (Decrypt_Device("!") == 0) {\n'
    '\t\t\t\t\tgui_msg("decrypt_success=Successfully decrypted with default password.");\n'
    '\t\t\t\t\tDataManager::SetValue(TW_IS_ENCRYPTED, 0);',
    'if (Decrypt_Device("!") == 0) {\n'
    '\t\t\t\t\tgui_msg("decrypt_success=Successfully decrypted with default password.");\n'
    '\t\t\t\t\tDataManager::SetValue(TW_IS_ENCRYPTED, 0);\n'
    '\t\t\t\t\tDataManager::SetValue(TW_IS_DECRYPTED, 1);')

# 9g 修复 zip 主题语言列表为空:ExtractPackageRecursive 传 "/" 会被
#    "must be a relative path" 拒绝,导致 customlanguages 永不解压,
#    zip 主题的设置-语言列表必然为空(原生 bug)
patch("zip theme language list fix",
    "bootable/recovery/gui/pages.cpp",
    'ExtractPackageRecursive(package, "/", TWRES "customlanguages", nullptr, nullptr);',
    'ExtractPackageRecursive(package, "", TWRES "customlanguages", nullptr, nullptr);')

# 9h 修复切换 zip 主题后界面变英语:字符串加载写死 en,重载后不恢复当前语言
patch("zip theme keep current language",
    "bootable/recovery/gui/pages.cpp",
    '\tlanguageFile = LoadFileToBuffer("languages/en.xml", ctx.zip);',
    '\tstd::string curlang = DataManager::GetStrValue("tw_language");\n\tif (curlang.empty()) curlang = "en";\n\tlanguageFile = LoadFileToBuffer("languages/" + curlang + ".xml", ctx.zip);\n\tif (!languageFile) languageFile = LoadFileToBuffer("languages/en.xml", ctx.zip);')

# 9h2 语言包 fontoverride 使用 zip 自包含字体,内置路径不存在时回退 customlanguages
patch("zip custom font fallback",
    "bootable/recovery/gui/resources.cpp",
    '\t\t\tfile = std::string(TWRES "fonts/") + file;\n\t\t\tmFont = twrpTruetype::gr_ttf_loadFont(file.c_str(), font_size, dpi);',
    '\t\t\tstd::string custom_file = std::string(TWRES "customlanguages/fonts/") + file;\n'
    '\t\t\tfile = std::string(TWRES "fonts/") + file;\n'
    '\t\t\tif (!pZip && access(file.c_str(), F_OK) != 0 && access(custom_file.c_str(), F_OK) == 0)\n'
    '\t\t\t\tfile = custom_file;\n'
    '\t\t\tmFont = twrpTruetype::gr_ttf_loadFont(file.c_str(), font_size, dpi);')

# 9j 修复恢复默认设置后状态栏文字全部叠到左上角:ResetDefaults 清空主题变量
#    但不重载主题,位置类变量 unset 导致自定义定位分支误触发;重置后重载主题
patch("restore defaults reload theme",
    "bootable/recovery/gui/action.cpp",
    "\t\tDataManager::ResetDefaults();\n\t\tPartitionManager.Update_System_Details();",
    "\t\tDataManager::ResetDefaults();\n\t\tPageManager::RequestReload();\n\t\tPartitionManager.Update_System_Details();")

# 9j2 恢复默认不再清空 mData:运行时/设备变量(网络/槽位/线程状态/主题位置)保留,
#     否则高级页和 WLAN 按钮、状态栏等大量 UI 条件失效
patch("reset defaults keep mData",
    "bootable/recovery/data.cpp",
    "\tmPersist.Clear();\n\tmData.Clear();\n\tmConst.Clear();",
    "\tmPersist.Clear();\n\tmConst.Clear();")

# 9j3 Skyward 主页设备信息变量
patch("skyward device info vars",
    "bootable/recovery/data.cpp",
    '    mConst.SetValue(TW_VERSION_VAR, TWFunc::Get_TWRP_Version_Str());',
    '    mConst.SetValue(TW_VERSION_VAR, TWFunc::Get_TWRP_Version_Str());\n'
    '    char skyward_model[PROPERTY_VALUE_MAX];\n'
    '    char skyward_codename[PROPERTY_VALUE_MAX];\n'
    '    property_get("ro.product.model", skyward_model, "REDMAGIC NX819J");\n'
    '    property_get("ro.product.device", skyward_codename, "NX819J");\n'
    '    mConst.SetValue("tw_device_model", skyward_model);\n'
    '    mConst.SetValue("tw_device_codename", skyward_codename);')

# 9j4 Skyward 关于本机硬件信息
patch("skyward about hardware vars",
    "bootable/recovery/data.cpp",
    '    mConst.SetValue("tw_device_codename", skyward_codename);',
    '    mConst.SetValue("tw_device_codename", skyward_codename);\n'
    '    char skyward_resolution[64] = "1216 × 2688";\n'
    '    {\n'
    '        FILE* skyward_fp = fopen("/sys/class/drm/card0-DSI-1/modes", "r");\n'
    '        char skyward_line[128];\n'
    '        if (skyward_fp) {\n'
    '            if (fgets(skyward_line, sizeof(skyward_line), skyward_fp)) {\n'
    '                int skyward_w = 0, skyward_h = 0;\n'
    '                if (sscanf(skyward_line, "%dx%d", &skyward_w, &skyward_h) == 2 && skyward_w > 0 && skyward_h > 0)\n'
    '                    snprintf(skyward_resolution, sizeof(skyward_resolution), "%d × %d", skyward_w, skyward_h);\n'
    '            }\n'
    '            fclose(skyward_fp);\n'
    '        }\n'
    '    }\n'
    '    mConst.SetValue("tw_device_resolution", skyward_resolution);\n'
    '    char skyward_ram[64] = "未知";\n'
    '    {\n'
    '        FILE* skyward_fp = fopen("/proc/meminfo", "r");\n'
    '        char skyward_line[256];\n'
    '        unsigned long long skyward_kb = 0;\n'
    '        if (skyward_fp) {\n'
    '            while (fgets(skyward_line, sizeof(skyward_line), skyward_fp)) {\n'
    '                if (sscanf(skyward_line, "MemTotal: %llu kB", &skyward_kb) == 1)\n'
    '                    break;\n'
    '            }\n'
    '            fclose(skyward_fp);\n'
    '        }\n'
    '        if (skyward_kb > 0) {\n'
    '            double skyward_gb = (double)skyward_kb * 1024.0 / 1000000000.0;\n'
    '            static const long skyward_ram_caps[] = {4, 6, 8, 12, 16, 24, 32, 48, 64};\n'
    '            long skyward_cap = (long)(skyward_gb + 0.5);\n'
    '            for (long skyward_c : skyward_ram_caps) {\n'
    '                if (skyward_gb >= skyward_c * 0.75 && skyward_gb < skyward_c * 1.25) {\n'
    '                    skyward_cap = skyward_c;\n'
    '                    break;\n'
    '                }\n'
    '            }\n'
    '            snprintf(skyward_ram, sizeof(skyward_ram), "%.1f GB", (double)skyward_cap);\n'
    '        }\n'
    '    }\n'
    '    mConst.SetValue("tw_device_ram", skyward_ram);\n'
    '    char skyward_storage[64] = "未知";\n'
    '    {\n'
    '        double skyward_bytes = 0;\n'
    '        FILE* skyward_fp = fopen("/sys/block/sda/size", "r");\n'
    '        unsigned long long skyward_sectors = 0;\n'
    '        if (skyward_fp) {\n'
    '            if (fscanf(skyward_fp, "%llu", &skyward_sectors) == 1)\n'
    '                skyward_bytes = (double)skyward_sectors * 512.0;\n'
    '            fclose(skyward_fp);\n'
    '        }\n'
    '        if (skyward_bytes <= 0) {\n'
    '            struct statvfs skyward_st;\n'
    '            if (statvfs("/data", &skyward_st) == 0 && skyward_st.f_blocks > 0)\n'
    '                skyward_bytes = (double)skyward_st.f_blocks * (double)skyward_st.f_frsize;\n'
    '        }\n'
    '        if (skyward_bytes > 0) {\n'
    '            double skyward_gb = skyward_bytes / 1000000000.0;\n'
    '            static const long skyward_caps[] = {64, 128, 256, 512, 1024, 2048, 4096};\n'
    '            long skyward_cap = 0;\n'
    '            for (long skyward_c : skyward_caps) {\n'
    '                if (skyward_gb >= skyward_c * 0.8 && skyward_gb < skyward_c * 1.2) {\n'
    '                    skyward_cap = skyward_c;\n'
    '                    break;\n'
    '                }\n'
    '            }\n'
    '            if (skyward_cap == 0)\n'
    '                skyward_cap = (long)(skyward_gb + 0.5);\n'
    '            if (skyward_cap >= 1024 && skyward_cap % 1024 == 0)\n'
    '                snprintf(skyward_storage, sizeof(skyward_storage), "%ld TB", skyward_cap / 1024);\n'
    '            else\n'
    '                snprintf(skyward_storage, sizeof(skyward_storage), "%ld GB", skyward_cap);\n'
    '        }\n'
    '    }\n'
    '    mConst.SetValue("tw_device_storage", skyward_storage);\n'
    '    char skyward_processor[128] = "未知";\n'
    '    {\n'
    '        int skyward_soc_id = 0;\n'
    '        FILE* skyward_fp = fopen("/sys/devices/soc0/soc_id", "r");\n'
    '        if (skyward_fp) {\n'
    '            if (fscanf(skyward_fp, "%d", &skyward_soc_id) != 1)\n'
    '                skyward_soc_id = 0;\n'
    '            fclose(skyward_fp);\n'
    '        }\n'
    '        char skyward_plat[PROPERTY_VALUE_MAX];\n'
    '        property_get("ro.board.platform", skyward_plat, "");\n'
    '        char skyward_soc_model[PROPERTY_VALUE_MAX];\n'
    '        property_get("ro.soc.model", skyward_soc_model, "");\n'
    '        if (skyward_soc_id == 707 || std::string(skyward_plat) == "art")\n'
    '            snprintf(skyward_processor, sizeof(skyward_processor), "%s", "第六代骁龙8超级至尊版");\n'
    '        else if (skyward_soc_model[0])\n'
    '            snprintf(skyward_processor, sizeof(skyward_processor), "%s", skyward_soc_model);\n'
    '        else if (skyward_plat[0])\n'
    '            snprintf(skyward_processor, sizeof(skyward_processor), "%s", skyward_plat);\n'
    '    }\n'
    '    mConst.SetValue("tw_device_processor", skyward_processor);')
patch("skyward about os vars",
    "bootable/recovery/data.cpp",
    '    mConst.SetValue("tw_device_processor", skyward_processor);',
    '    mConst.SetValue("tw_device_processor", skyward_processor);\n'
    '    char skyward_os[PROPERTY_VALUE_MAX];\n'
    '    property_get("ro.bootimage.build.id", skyward_os, "");\n'
    '    if (skyward_os[0] == \'\\0\')\n'
    '        property_get("ro.build.id", skyward_os, "未知");\n'
    '    mConst.SetValue("tw_device_os_version", skyward_os);\n'
    '    char skyward_android[PROPERTY_VALUE_MAX];\n'
    '    property_get("ro.build.version.release", skyward_android, "未知");\n'
    '    mConst.SetValue("tw_device_android", skyward_android);\n'
    '    char skyward_patch[PROPERTY_VALUE_MAX];\n'
    '    property_get("ro.vendor.build.security_patch", skyward_patch, "");\n'
    '    if (skyward_patch[0] == \'\\0\')\n'
    '        property_get("ro.build.version.security_patch", skyward_patch, "未知");\n'
    '    mConst.SetValue("tw_device_security_patch", skyward_patch);\n'
    '    struct utsname skyward_uts;\n'
    '    if (uname(&skyward_uts) == 0) {\n'
    '        std::string skyward_kernel = skyward_uts.release;\n'
    '        size_t skyward_suffix = skyward_kernel.find("-g");\n'
    '        mConst.SetValue("tw_device_kernel", skyward_kernel);\n'
    '        mConst.SetValue("tw_device_kernel_short", skyward_kernel.substr(0, skyward_suffix));\n'
    '        mConst.SetValue("tw_device_kernel_build", skyward_suffix == std::string::npos ? "" : skyward_kernel.substr(skyward_suffix + 1));\n'
    '    } else {\n'
    '        mConst.SetValue("tw_device_kernel", "未知");\n'
    '        mConst.SetValue("tw_device_kernel_short", "未知");\n'
    '        mConst.SetValue("tw_device_kernel_build", "");\n'
    '    }')
patch("skyward about stdio include",
    "bootable/recovery/data.cpp",
    '#include <fstream>\n',
    '#include <fstream>\n#include <cstdio>\n#include <sys/statvfs.h>\n')
patch("skyward about cstring include",
    "bootable/recovery/data.cpp",
    '#include <cctype>\n',
    '#include <cctype>\n#include <cstring>\n')
patch("skyward about uname include",
    "bootable/recovery/data.cpp",
    '#include <unistd.h>',
    '#include <unistd.h>\n#include <sys/utsname.h>')

# 9j6 OS 版本显示 RedMagicOS 版本号(需 /vendor 挂载后再读取 /vendor/build.prop)
patch("skyward infomanager const setter decl",
    "bootable/recovery/infomanager.hpp",
    '\tint SetValue(const string& varName, const string& value);\n',
    '\tint SetValue(const string& varName, const string& value);\n\tint SetConstValue(const string& varName, const string& value);\n')

patch("skyward infomanager const setter impl",
    "bootable/recovery/infomanager.cpp",
    'int InfoManager::SetValue(const string& varName, const int value) {\n',
    "int InfoManager::SetConstValue(const string& varName, const string& value) {\n\tif (varName.empty() || (varName[0] >= '0' && varName[0] <= '9'))\n\t\treturn -1;\n\tmValues[varName] = value;\n\treturn 0;\n}\n\nint InfoManager::SetValue(const string& varName, const int value) {\n")

patch("skyward dirent include",
    "bootable/recovery/data.cpp",
    '#include <cstring>\n',
    '#include <cstring>\n#include <dirent.h>\n')

patch("skyward cpu temp dynamic 1",
    "bootable/recovery/data.cpp",
    '#ifdef TW_CUSTOM_CPU_TEMP_PATH\n\tcpu_temp_file = EXPAND(TW_CUSTOM_CPU_TEMP_PATH);\n#else\n\tcpu_temp_file = "/sys/class/thermal/thermal_zone0/temp";\n#endif\n',
    '\tcpu_temp_file = skyward_cpu_temp_file();\n')

patch("skyward cpu temp dynamic 2",
    "bootable/recovery/data.cpp",
    '#ifdef TW_CUSTOM_CPU_TEMP_PATH\n\t\t\tcpu_temp_file = EXPAND(TW_CUSTOM_CPU_TEMP_PATH);\n\t\t\tif (TWFunc::read_file(cpu_temp_file, results) != 0)\n\t\t\t\treturn -1;\n#else\n\t\t\tcpu_temp_file = "/sys/class/thermal/thermal_zone0/temp";\n\t\t\tif (TWFunc::read_file(cpu_temp_file, results) != 0)\n\t\t\t\treturn -1;\n#endif\n',
    '\t\t\tcpu_temp_file = skyward_cpu_temp_file();\n\t\t\tif (TWFunc::read_file(cpu_temp_file, results) != 0)\n\t\t\t\treturn -1;\n')

patch("skyward os version declaration",
    "bootable/recovery/data.hpp",
    "\tstatic void SetDefaultValues();",
    "\tstatic void SetDefaultValues();\n\tstatic void Update_Skyward_OS_Version(void);")
patch("skyward os version helper",
    "bootable/recovery/data.cpp",
    'void DataManager::SetDefaultValues()\n{',
    'static string skyward_cpu_temp_file() {\n'
    '    DIR* dir = opendir("/sys/class/thermal");\n'
    '    string fallback;\n'
    '    if (dir) {\n'
    '        struct dirent* de;\n'
    '        while ((de = readdir(dir))) {\n'
    '            if (strncmp(de->d_name, "thermal_zone", 12) != 0)\n'
    '                continue;\n'
    '            string base = string("/sys/class/thermal/") + de->d_name;\n'
    '            string type;\n'
    '            if (TWFunc::read_file(base + "/type", type) != 0)\n'
    '                continue;\n'
    "            while (!type.empty() && (type.back() == '\\n' || type.back() == '\\r' || type.back() == ' '))\n"
    '                type.pop_back();\n'
    '            if (type == "cpu-0-0") {\n'
    '                closedir(dir);\n'
    '                return base + "/temp";\n'
    '            }\n'
    '            if (fallback.empty() && type.compare(0, 4, "cpu-") == 0)\n'
    '                fallback = base + "/temp";\n'
    '        }\n'
    '        closedir(dir);\n'
    '    }\n'
    '    if (!fallback.empty())\n'
    '        return fallback;\n'
    '#ifdef TW_CUSTOM_CPU_TEMP_PATH\n'
    '    return EXPAND(TW_CUSTOM_CPU_TEMP_PATH);\n'
    '#else\n'
    '    return "/sys/class/thermal/thermal_zone0/temp";\n'
    '#endif\n'
    '}\n'
    '\n'
    'void DataManager::Update_Skyward_OS_Version(void)\n'
    '{\n'
    '    std::string display_id = TWFunc::Partition_Property_Get("ro.build.display.id", PartitionManager, "/vendor", "build.prop");\n'
    '    std::string android_ver = TWFunc::Partition_Property_Get("ro.vendor.build.version.release", PartitionManager, "/vendor", "build.prop");\n'
    '    std::string security_patch = TWFunc::Partition_Property_Get("ro.vendor.build.security_patch", PartitionManager, "/vendor", "build.prop");\n'
    '    char prop[PROPERTY_VALUE_MAX];\n'
    '    if (display_id.empty()) {\n'
    '        property_get("ro.bootimage.build.id", prop, "");\n'
    '        display_id = prop;\n'
    '    }\n'
    '    if (android_ver.empty()) {\n'
    '        property_get("ro.bootimage.build.version.release", prop, "");\n'
    '        android_ver = prop;\n'
    '    }\n'
    '    if (android_ver.empty()) {\n'
    '        property_get("ro.build.version.release", prop, "未知");\n'
    '        android_ver = prop;\n'
    '    }\n'
    '    if (security_patch.empty()) {\n'
    '        property_get("ro.build.version.security_patch", prop, "未知");\n'
    '        security_patch = prop;\n'
    '    }\n'
    '    if (display_id.compare(0, 10, "RedMagicOS") == 0 && display_id.size() > 10 && display_id[10] != \' \')\n'
    '        display_id.insert(10, " ");\n'
    '    LOGINFO("Skyward device info: OS=\'%s\' Android=\'%s\' patch=\'%s\'\\n",\n'
    '            display_id.c_str(), android_ver.c_str(), security_patch.c_str());\n'
    '    pthread_mutex_lock(&m_valuesLock);\n'
    '    mConst.SetConstValue("tw_device_os_version", display_id);\n'
    '    mConst.SetConstValue("tw_device_android", android_ver);\n'
    '    mConst.SetConstValue("tw_device_security_patch", security_patch);\n'
    '    pthread_mutex_unlock(&m_valuesLock);\n'
    '}\n'
    '\n'
    'void DataManager::SetDefaultValues()\n'
    '{')
patch("skyward os version call",
    "bootable/recovery/twrp.cpp",
    '\tprintf("Starting the UI...\\n");\n',
    '\tDataManager::Update_Skyward_OS_Version();\n\tprintf("Starting the UI...\\n");\n')

# 9j5 Skyward 挂载页右侧开关与路径副标题
patch("skyward mount list members",
    "bootable/recovery/gui/objects.hpp",
    '\tImageResource* mIconSelected;\n\tImageResource* mIconUnselected;\n\tbool updateList;\n};\n\nclass GUIWlanList',
    '\tImageResource* mIconSelected;\n\tImageResource* mIconUnselected;\n'
    '\tFontResource* mSubtitleFont;\n\tCOLOR mSubtitleColor;\n\tbool mIconRight;\n\tbool updateList;\n};\n\nclass GUIWlanList')
patch("skyward mount list init",
    "bootable/recovery/gui/partitionlist.cpp",
    '\tmIconSelected = mIconUnselected = NULL;\n\tmUpdate = 0;',
    '\tmIconSelected = mIconUnselected = NULL;\n\tmSubtitleFont = NULL;\n\tmIconRight = false;\n\tmUpdate = 0;')
patch("skyward mount list style parser",
    "bootable/recovery/gui/partitionlist.cpp",
    '''\tif (child)
\t{
\t\tmIconSelected = LoadAttrImage(child, "selected");
\t\tmIconUnselected = LoadAttrImage(child, "unselected");
\t}

\t// Handle the result variable''',
    '''\tif (child)
\t{
\t\tmIconSelected = LoadAttrImage(child, "selected");
\t\tmIconUnselected = LoadAttrImage(child, "unselected");
\t\tattr = child->first_attribute("placement");
\t\tmIconRight = attr && strcmp(attr->value(), "right") == 0;
\t}

\tchild = FindNode(node, "subfont");
\tif (child) {
\t\tmSubtitleFont = LoadAttrFont(child, "resource");
\t\tmSubtitleColor = LoadAttrColor(child, "color", mFontColor);
\t}

\t// Handle the result variable''')
patch("skyward mount list rendering",
    "bootable/recovery/gui/partitionlist.cpp",
    '''void GUIPartitionList::RenderItem(size_t itemindex, int yPos, bool selected)
{
\t// note: the "selected" parameter above is for the currently touched item
\t// don't confuse it with the more persistent "selected" flag per list item used below
\tImageResource* icon = mList.at(itemindex).selected ? mIconSelected : mIconUnselected;
\tconst std::string& text = mList.at(itemindex).Display_Name;

\tRenderStdItem(yPos, selected, icon, text.c_str());
}''',
    '''void GUIPartitionList::RenderItem(size_t itemindex, int yPos, bool selected)
{
\t// note: the "selected" parameter above is for the currently touched item
\t// don't confuse it with the more persistent "selected" flag per list item used below
\tImageResource* icon = mList.at(itemindex).selected ? mIconSelected : mIconUnselected;
\tconst std::string& text = mList.at(itemindex).Display_Name;

\tif (ListType == "mount" && mIconRight) {
\t\tif (hasHighlightColor && selected) {
\t\t\tgr_color(mHighlightColor.red, mHighlightColor.green, mHighlightColor.blue, mHighlightColor.alpha);
\t\t\tgr_fill(mRenderX, yPos, mRenderW, actualItemHeight);
\t\t}
\t\tif (selected)
\t\t\tgr_color(mFontHighlightColor.red, mFontHighlightColor.green, mFontHighlightColor.blue, mFontHighlightColor.alpha);
\t\telse
\t\t\tgr_color(mFontColor.red, mFontColor.green, mFontColor.blue, mFontColor.alpha);
\t\tif (mFont && mFont->GetResource()) {
\t\t\tint textX = mRenderX + 24;
\t\t\tint textW = mRenderW - maxIconWidth - 72;
\t\t\tif (mSubtitleFont && mSubtitleFont->GetResource()) {
\t\t\t\tgr_textEx_scaleW(textX, yPos + actualItemHeight / 4, text.c_str(), mFont->GetResource(), textW, TEXT_ONLY_RIGHT, 0);
\t\t\t\tgr_color(mSubtitleColor.red, mSubtitleColor.green, mSubtitleColor.blue, mSubtitleColor.alpha);
\t\t\t\tgr_textEx_scaleW(textX, yPos + actualItemHeight * 3 / 4, mList.at(itemindex).Mount_Point.c_str(), mSubtitleFont->GetResource(), textW, TEXT_ONLY_RIGHT, 0);
\t\t\t} else {
\t\t\t\tgr_textEx_scaleW(textX, yPos + actualItemHeight / 2, text.c_str(), mFont->GetResource(), textW, TEXT_ONLY_RIGHT, 0);
\t\t\t}
\t\t}
\t\tif (icon && icon->GetResource()) {
\t\t\tint iconH = icon->GetHeight();
\t\t\tint iconW = icon->GetWidth();
\t\t\tint iconX = mRenderX + mRenderW - maxIconWidth - 24 + (maxIconWidth - iconW) / 2;
\t\t\tint iconY = yPos + (actualItemHeight - iconH) / 2;
\t\t\tgr_blit(icon->GetResource(), 0, 0, iconW, iconH, iconX, iconY);
\t\t}
\t\treturn;
\t}

\tRenderStdItem(yPos, selected, icon, text.c_str());
}''', skip_if='if (ListType == "mount" && mIconRight) {')

patch("skyward mount subtitle spacing",
    "bootable/recovery/gui/partitionlist.cpp",
    'yPos + actualItemHeight / 3, text.c_str()',
    'yPos + actualItemHeight / 4, text.c_str()')
patch("skyward mount path spacing",
    "bootable/recovery/gui/partitionlist.cpp",
    'yPos + actualItemHeight * 2 / 3, mList.at(itemindex).Mount_Point.c_str()',
    'yPos + actualItemHeight * 3 / 4, mList.at(itemindex).Mount_Point.c_str()')

# 9k 修复 zip 主题开机 CJK 不渲染:语言包的 fontoverride 在基础字体资源加载前
#    被跳过(origFontSize 未初始化),页面加载完成后重放当前语言(splash 除外)
patch("replay language after resource load",
    "bootable/recovery/gui/pages.cpp",
    "\tcurrentLoadingContext = NULL;\n\n\tif (ret == 0) {\n\t\tmCurrentSet->SetPage(startpage);",
    "\tcurrentLoadingContext = NULL;\n\n\tif (ret == 0) {\n\t\tstd::string cur_lang = DataManager::GetStrValue(\"tw_language\");\n\t\tif (!cur_lang.empty() && name != \"splash\")\n\t\t\tLoadLanguage(cur_lang);\n\t\tmCurrentSet->SetPage(startpage);")

# 9l 主题 zip 放 /sdcard/TWRP/theme/ui.zip(/persist 空间不够),/persist 只存
#    几字节标记文件 active_theme 供解密前判断(splash 选择用)
# 9m splash 跟随 active_theme 内容,未知/空值回退官方 splash
def splash_selector():
    p = Path("bootable/recovery/gui/gui.cpp")
    text = p.read_text()
    if 'TWRES "splash_skyward.xml"' in text:
        updated = text.replace('active_theme.find("skyward.zip")', 'active_theme.find("skyward")')
        if updated != text:
            p.write_text(updated)
            print("[done] splash follows Skyward dark theme")
        else:
            print("[skip] splash follows theme")
        return
    original = 'if (PageManager::LoadPackage("splash", TWRES "splash.xml", "splash")) {'
    keqing_only = 'if (PageManager::LoadPackage("splash", TWFunc::Path_Exists("/persist/TWRP/active_theme") ? TWRES "splash_keqing.xml" : TWRES "splash.xml", "splash")) {'
    new = ('std::string active_theme;\n'
           '\tstd::string splash_xml = TWRES "splash.xml";\n'
           '\tif (TWFunc::read_file("/persist/TWRP/active_theme", active_theme) == 0) {\n'
           '\t\tif (active_theme.find("skyward") != std::string::npos)\n'
           '\t\t\tsplash_xml = TWRES "splash_skyward.xml";\n'
           '\t\telse if (active_theme.find("keqing.zip") != std::string::npos)\n'
           '\t\t\tsplash_xml = TWRES "splash_keqing.xml";\n'
           '\t}\n'
           '\tif (PageManager::LoadPackage("splash", splash_xml, "splash")) {')
    assert original in text or keqing_only in text, "splash follows theme: 锚点未找到"
    p.write_text(text.replace(keqing_only if keqing_only in text else original, new, 1))
    print("[done] splash follows theme")

splash_selector()

# 9n 语言列表扫描跳过非语言 XML(zip 解压出的 ui.xml/portrait.xml 属误报)
patch("skip non-language xml quietly",
    "bootable/recovery/gui/pages.cpp",
    '\t\t\tLOGERR("Invalid language XML file \'%s\'\\n", language_entry.filename.c_str());',
    '\t\t\tLOGINFO("skip non-language XML \'%s\'\\n", language_entry.filename.c_str());')

# 9o 导出日志页:加 rec 日志勾选(默认勾),recovery.log 改为可选
patch("copylog page rec log option",
    "bootable/recovery/gui/theme/common/portrait.xml",
    '\t\t\t<checkbox>\n\t\t\t\t<placement x="%indent%" y="%row6_y%"/>\n\t\t\t\t<text>{@include_kernel_log=Include Kernel Log}</text>\n\t\t\t\t<data variable="tw_include_kernel_log" value="1"/>\n\t\t\t</checkbox>',
    '\t\t\t<checkbox>\n\t\t\t\t<placement x="%indent%" y="%row6_y%"/>\n\t\t\t\t<text>{@include_kernel_log=Include Kernel Log}</text>\n\t\t\t\t<data variable="tw_include_kernel_log" value="1"/>\n\t\t\t</checkbox>\n\n\t\t\t<checkbox>\n\t\t\t\t<placement x="%indent%" y="%row8_y%"/>\n\t\t\t\t<text>包含 recovery 日志</text>\n\t\t\t\t<data variable="tw_include_rec_log" value="1"/>\n\t\t\t</checkbox>')
patch("copylog rec log optional",
    "bootable/recovery/gui/action.cpp",
    '\t\tdst = curr_storage + "/recovery.log";\n\t\tTWFunc::copy_file("/tmp/recovery.log", dst.c_str(), 0755);\n\t\ttw_set_default_metadata(dst.c_str());',
    '\t\tint copy_rec_log = 1;\n\t\tDataManager::GetValue("tw_include_rec_log", copy_rec_log);\n\t\tif (copy_rec_log) {\n\t\t\tdst = curr_storage + "/recovery.log";\n\t\t\tTWFunc::copy_file("/tmp/recovery.log", dst.c_str(), 0755);\n\t\t\ttw_set_default_metadata(dst.c_str());\n\t\t}')
patch("copylog complete msg only when rec log copied",
    "bootable/recovery/gui/action.cpp",
    '\t\tsync();\n\t\tgui_msg(Msg("copy_log=Copied recovery log to {1}")(dst));',
    '\t\tsync();\n\t\tif (copy_rec_log)\n\t\t\tgui_msg(Msg("copy_log=Copied recovery log to {1}")(dst));')

# 9p 导出日志中文文案:"正在复制…"改"导出日志…"
patch("copying_log zh text",
    "bootable/recovery/gui/theme/extra-languages/languages/zh_CN.xml",
    '<string name="copying_log" version="2">正在复制…</string>',
    '<string name="copying_log" version="2">导出日志…</string>')

# 9q 修复勾选列表(listbox)默认全勾:变量未设置时 NotifyVarChange 里
#    val="" 而 "" != "0" 为真,被误判为选中;与构造时及读取处的
#    GetIntValue 语义统一(未设置 = 不勾)。影响跳过验证/指定分区两个勾选页
patch("listbox checklist unset means unchecked",
    "bootable/recovery/gui/listbox.cpp",
    '\t\t\t\tstd::string val;\n\t\t\t\tDataManager::GetValue(item.variableName, val);\n\t\t\t\titem.selected = (val != "0");',
    '\t\t\t\titem.selected = (DataManager::GetIntValue(item.variableName) != 0);\n\t\t\t\tmUpdate = 1;')

# 10 安装页直接刷压缩包:按 magic 识别 zstd/7z 解压(幂等)
def flash_unpack():
    p = Path("bootable/recovery/gui/action.cpp")
    text = p.read_text()
    if "Auto-decompress compressed ROM packages" in text:
        print("[skip] flash compressed package support")
        return
    anchor = ('\t\tDataManager::SetValue("tw_filename", zip_path);\n'
              '\t\tDataManager::SetValue("tw_file", zip_filename);\n'
              '\t\tDataManager::SetValue(TW_ZIP_INDEX, (i + 1));\n')
    assert anchor in text, "flash_unpack: 锚点未找到,源码可能已变更,需要更新补丁"
    # 移除紧贴锚点之前的旧版补丁块(旧 zstd 块 + 旧 7z 块,可能只有一个)
    for sig in ('zip_path.compare(zip_path.size() - 4, 4, ".zst") == 0',
                'zip_path.compare(zip_path.size() - 3, 3, ".7z") == 0'):
        while True:
            a = text.find(anchor)
            sig_pos = text.find(sig)
            if sig_pos < 0 or sig_pos > a:
                break
            start = text.rfind("\n\t\tif (zip_path", 0, sig_pos)
            assert start >= 0, "flash_unpack: 旧补丁块起点未找到"
            text = text[:start + 1] + text[a:]
    block = r"""		// Auto-decompress compressed ROM packages before flashing.
		// Detects zstd / 7z by magic bytes (extension-independent) and
		// loops so chained packages like rom.7z.zst unpack fully.
		bool unpack_failed = false;
		for (int unpack_round = 0; !unpack_failed && unpack_round < 3; unpack_round++) {
			unsigned char magic[4] = {0};
			FILE* mf = fopen(zip_path.c_str(), "rb");
			if (mf) {
				fread(magic, 1, sizeof(magic), mf);
				fclose(mf);
			}
			bool is_zst = magic[0] == 0x28 && magic[1] == 0xB5 && magic[2] == 0x2F && magic[3] == 0xFD;
			bool is_7z = magic[0] == 0x37 && magic[1] == 0x7A && magic[2] == 0xBC && magic[3] == 0xAF;
			if (!is_zst && !is_7z)
				break;
			if (is_zst) {
				// zstd frame: decompress, then loop to handle the result
				// (--long=31 accepts large-window archives)
				string out_path = zip_path;
				if (out_path.size() >= 4 && out_path.compare(out_path.size() - 4, 4, ".zst") == 0)
					out_path = out_path.substr(0, out_path.size() - 4);
				else
					out_path += ".decompressed";
				gui_msg("decompress_zstd=Decompressing zstd package...");
				if (TWFunc::Exec_Cmd("zstd -d --long=31 -f '" + zip_path + "' -o '" + out_path + "'") != 0 || !TWFunc::Path_Exists(out_path)) {
					gui_msg(Msg(msg::kError, "decompress_zstd_fail=Failed to decompress zstd package"));
					unpack_failed = true;
					break;
				}
				zip_path = out_path;
			} else {
				// 7z archive: extract and flash the inner zip
				string ext_dir = zip_path;
				if (ext_dir.size() >= 3 && ext_dir.compare(ext_dir.size() - 3, 3, ".7z") == 0)
					ext_dir = ext_dir.substr(0, ext_dir.size() - 3);
				ext_dir += "_extracted";
				gui_msg("extract_7z=Extracting 7z package...");
				if (TWFunc::Exec_Cmd("mkdir -p '" + ext_dir + "' && 7zr x '" + zip_path + "' -o'" + ext_dir + "' -y") != 0) {
					gui_msg(Msg(msg::kError, "extract_7z_fail=Failed to extract 7z package"));
					unpack_failed = true;
					break;
				}
				string inner;
				TWFunc::Exec_Cmd("ls '" + ext_dir + "'/*.zip 2>/dev/null | head -n1", inner, false);
				while (!inner.empty() && (inner.back() == '\n' || inner.back() == '\r'))
					inner.pop_back();
				if (inner.empty() || !TWFunc::Path_Exists(inner)) {
					gui_msg(Msg(msg::kError, "extract_7z_nozip=No zip file found in 7z package"));
					unpack_failed = true;
					break;
				}
				zip_path = inner;
			}
			size_t sp = zip_path.find_last_of('/');
			zip_filename = (sp == string::npos) ? zip_path : zip_path.substr(sp + 1);
		}
		if (unpack_failed) {
			ret_val = 1;
			break;
		}
"""
    text = text.replace(anchor, block + anchor)
    p.write_text(text)
    print("[done] flash compressed package support")

flash_unpack()

# 安装页文件过滤器:一次到位(兼容原始/仅 7z/完整三种现状,幂等)
def install_filter():
    p = Path("bootable/recovery/gui/theme/common/portrait.xml")
    text = p.read_text()
    old = '<filter extn=".zip;.ozip;.ZIP;.OZIP;.img;.IMG"'
    mid = '<filter extn=".zip;.ozip;.ZIP;.OZIP;.7z;.7Z;.img;.IMG"'
    new = '<filter extn=".zip;.ozip;.ZIP;.OZIP;.7z;.7Z;.zst;.ZST;.img;.IMG"'
    if new in text:
        print("[skip] install page filter")
        return
    if mid in text:
        text = text.replace(mid, new)
    else:
        assert old in text, "install_filter: 锚点未找到,主题可能已变更"
        text = text.replace(old, new)
    p.write_text(text)
    print("[done] install page filter")

install_filter()

# 8 扩展页:ROM 下载(页面块在设备仓库 patches/ 下,单一来源)
def nxdl_page():
    theme = Path("bootable/recovery/gui/theme/common/portrait.xml")
    block = Path("device/nubia/NX819J/patches/nxdl_extension_page.xml").read_text().strip()
    text = theme.read_text()
    if block in text:
        print("[skip] nxdl extension page")
        return
    # 插入点:旧 extension 页的位置(stock 主题必有)
    start = text.index('<page name="extension">')
    start = text.rindex('\n', 0, start) + 1
    # 删除本补丁会插入的所有页面(新旧版本都清理,防止重复插入)
    for name in ("extension", "extension_menu", "romdl", "romdl_nx809j", "romdl_nx741j", "nxdl_url", "ota_menu", "ota_extract", "ota_url", "ota_parts", "ota_flash", "ota_flash_hash", "ota_flash_skip", "ota_flash_skipv", "ota_flash_skipf"):
        tag = f'<page name="{name}">'
        while tag in text:
            s = text.index(tag)
            s = text.rindex('\n', 0, s) + 1
            e = text.index('</page>', s) + len('</page>')
            text = text[:s] + text[e:]
    text = text[:start] + block + text[start:]
    theme.write_text(text)
    print("[done] nxdl extension page")

nxdl_page()

# 15 分区提取:otarip 调 otaextract.sh(payload 包转 otaripper,线刷包 7zr 直抽);otaripstop 走 cancel 线程
patch("otarip decl",
    "bootable/recovery/gui/objects.hpp",
    "\tint romdlstop(std::string arg);\n\tint wlancheck(std::string arg);",
    "\tint romdlstop(std::string arg);\n\tint wlancheck(std::string arg);\n\tint otarip(std::string arg);\n\tint otaripstop(std::string arg);")
patch("otarip register",
    "bootable/recovery/gui/action.cpp",
    "\t\tADD_ACTION(romdlstop);",
    "\t\tADD_ACTION(romdlstop);\n\t\tADD_ACTION(otarip);\n\t\tADD_ACTION(otaripstop);")
patch("otaripstop cancel thread",
    "bootable/recovery/gui/action.cpp",
    '\t\tif (func == "cancelbackup" || func == "romdlstop")',
    '\t\tif (func == "cancelbackup" || func == "romdlstop" || func == "otaripstop")')
def otarip_impl():
    p = Path("bootable/recovery/gui/action.cpp")
    text = p.read_text()
    if "int GUIAction::otarip(" in text:
        print("[skip] otarip action impl")
        return
    anchor = "int GUIAction::terminalcommand(std::string arg)\n{"
    assert anchor in text, "otarip_impl: 锚点未找到"
    print("[done] otarip action impl")
    p.write_text(text.replace(anchor, """int GUIAction::otarip(std::string arg)
{
	int op_status = 0;
	operation_start("OTA Extract");
	DataManager::SetValue("tw_otarip_cancel", 0);
	DataManager::SetValue("tw_romdl_file", "");
	if (arg.empty()) {
		gui_print("未选择 OTA 包或地址\\n");
		operation_end(1);
		return 0;
	}
	// 与主题 ota_parts 页的分区勾选列表保持一致;全不勾 = 提取全部
	static const char* kParts[] = {"boot", "init_boot", "vendor_boot", "recovery", "dtbo",
		"vbmeta", "vbmeta_system", "system", "system_ext", "product",
		"vendor", "odm", "vendor_dlkm", "system_dlkm", "modem",
		"bluetooth", "dsp", "tz", "hyp", "xbl",
		"xbl_config", "xbl_ramdump", "xbl_ac_config", "abl", "aop",
		"aop_config", "cpucp", "cpucp_dtb", "dcp", "devcfg",
		"featenabler", "hyp_ac_config", "imagefv", "keymaster", "multiimgoem",
		"multiimgqti", "pdp", "pdp_cdb", "pvmfw", "pvmfw_signed",
		"qtvm_dtbo", "qupfw", "qweslicstore", "secretkeeper", "shrm",
		"soccp", "soccp_dcd", "soccp_debug", "splash", "spuservice",
		"tme_config", "tme_fw", "tme_seq_patch", "tz_ac_config", "tz_qti_config",
		"uefi", "uefisecapp", "vm-bootsys"};
	std::string parts;
	for (size_t i = 0; i < sizeof(kParts) / sizeof(kParts[0]); i++) {
		if (DataManager::GetIntValue(std::string("tw_otap_") + kParts[i])) {
			if (!parts.empty()) parts += ",";
			parts += kParts[i];
		}
	}
	if (parts.empty())
		DataManager::GetValue("tw_ota_parts", parts);
	std::string command = "otaextract.sh -n";
	if (!parts.empty())
		command += " -p " + RecoveryShellQuote(parts);
	command += " -o /sdcard/Download " + RecoveryShellQuote(arg) + " 2>&1";
	LOGINFO("otarip command: '%s'\\n", command.c_str());
	FILE* fp = popen(command.c_str(), "r");
	if (fp == NULL) {
		gui_print("无法启动 otaextract.sh: %s\\n", strerror(errno));
		operation_end(1);
		return 0;
	}
	char line[512];
	while (fgets(line, sizeof(line), fp) != NULL) {
		if (DataManager::GetIntValue("tw_otarip_cancel"))
			break;
		gui_print("%s", line);
	}
	int rc = pclose(fp);
	if (DataManager::GetIntValue("tw_otarip_cancel")) {
		gui_print("已停止提取\\n");
		op_status = 1;
	} else if (rc != 0) {
		op_status = 1;
	} else {
		DataManager::SetValue("ui_progress", 100);
	}
	operation_end(op_status);
	return 0;
}

int GUIAction::otaripstop(std::string arg __unused)
{
	DataManager::SetValue("tw_otarip_cancel", 1);
	gui_print("正在停止提取...\\n");
	TWFunc::Exec_Cmd("pkill otaripper; pkill -f otaextract.sh; pkill 7zr");
	return 0;
}

""" + anchor, 1))

otarip_impl()

# 旧树迁移:otarip 改调 otaextract.sh(新树自动 skip)
patch("otarip via otaextract.sh",
    "bootable/recovery/gui/action.cpp",
    '\tstd::string command = "/system/bin/otaripper -n";',
    '\tstd::string command = "otaextract.sh -n";')
patch("otaripstop kill otaextract",
    "bootable/recovery/gui/action.cpp",
    '\tTWFunc::Exec_Cmd("pkill otaripper");',
    '\tTWFunc::Exec_Cmd("pkill otaripper; pkill -f otaextract.sh; pkill 7zr");')

# 16 OTA 增量刷入:otaflash/otaflashcheck 调 otaflash.sh(官方 A/B 方式写非活动槽;勾选列表生成 --skip-verify/--skip-flash;成功后按需切槽)
insert_before_unique("otaflash decl",
    "bootable/recovery/gui/objects.hpp",
    "\tint killterminal(std::string arg);",
    "\tint otaflash(std::string arg);\n\tint otaflashcheck(std::string arg);\n\tint otaflash_run(const std::string& arg, bool dry);\n",
    "\tint otaflash(std::string arg);")
insert_before_unique("otaflash register",
    "bootable/recovery/gui/action.cpp",
    "\t\tADD_ACTION(reflashtwrp);",
    "\t\tADD_ACTION(otaflash);\n\t\tADD_ACTION(otaflashcheck);\n",
    "\t\tADD_ACTION(otaflash);")

def otaflash_impl():
    p = Path("bootable/recovery/gui/action.cpp")
    text = p.read_text()
    if "int GUIAction::otaflash_run(" in text:
        print("[skip] otaflash action impl")
        return
    anchor = "int GUIAction::terminalcommand(std::string arg)\n{"
    assert anchor in text, "otaflash_impl: 锚点未找到"
    print("[done] otaflash action impl")
    p.write_text(text.replace(anchor, """int GUIAction::otaflash_run(const std::string& arg, bool dry)
{
	int op_status = 0;
	operation_start(dry ? "OTA Verify" : "OTA Flash");
	if (arg.empty()) {
		gui_print("未选择 OTA 包\\n");
		operation_end(1);
		return 0;
	}
	if (!dry) {
		if (DataManager::GetIntValue("tw_otaf_set_active"))
			gui_print("提示: 已勾选自动切槽,本次刷入成功后将切换到新槽位\\n");
		else
			gui_print("提示: 未勾选自动切槽,刷入完成后保持当前槽位\\n");
	}
	// 与主题 ota_flash_skipv 页的分区列表保持一致
	static const char* kParts[] = {"boot", "init_boot", "vendor_boot", "recovery", "dtbo",
		"vbmeta", "vbmeta_system", "system", "system_ext", "product",
		"vendor", "odm", "vendor_dlkm", "system_dlkm", "modem",
		"bluetooth", "dsp", "tz", "hyp", "xbl",
		"xbl_config", "xbl_ramdump", "xbl_ac_config", "abl", "aop",
		"aop_config", "cpucp", "cpucp_dtb", "dcp", "devcfg",
		"featenabler", "hyp_ac_config", "imagefv", "keymaster", "multiimgoem",
		"multiimgqti", "pdp", "pdp_cdb", "pvmfw", "pvmfw_signed",
		"qtvm_dtbo", "qupfw", "qweslicstore", "secretkeeper", "shrm",
		"soccp", "soccp_dcd", "soccp_debug", "splash", "spuservice",
		"tme_config", "tme_fw", "tme_seq_patch", "tz_ac_config", "tz_qti_config",
		"uefi", "uefisecapp", "vm-bootsys"};
	std::string skipv;
	for (size_t i = 0; i < sizeof(kParts) / sizeof(kParts[0]); i++) {
		if (DataManager::GetIntValue(std::string("tw_otaf_skipv_") + kParts[i])) {
			if (!skipv.empty()) skipv += ",";
			skipv += kParts[i];
		}
	}
	std::string command = "otaflash.sh ";
	if (dry)
		command += "-d ";
	if (!skipv.empty())
		command += "--skip-verify " + RecoveryShellQuote(skipv) + " ";
	std::string expected_sha256 = DataManager::GetStrValue("tw_otaf_sha256");
	if (!expected_sha256.empty() && (expected_sha256.size() != 64 ||
		!std::all_of(expected_sha256.begin(), expected_sha256.end(),
			[](unsigned char c) { return std::isxdigit(c); }))) {
		gui_print("包 SHA-256 格式错误\\n");
		operation_end(1);
		return 0;
	}
	if (!expected_sha256.empty())
		command += "--expected-sha256 " + RecoveryShellQuote(expected_sha256) + " ";
	command += RecoveryShellQuote(arg) + " 2>&1";
	LOGINFO("otaflash command: '%s'\\n", command.c_str());
	FILE* fp = popen(command.c_str(), "r");
	if (fp == NULL) {
		gui_print("无法启动 otaflash.sh: %s\\n", strerror(errno));
		operation_end(1);
		return 0;
	}
	char line[512];
	while (fgets(line, sizeof(line), fp) != NULL)
		gui_print("%s", line);
	int rc = pclose(fp);
	if (rc != 0) {
		op_status = 1;
	} else {
		DataManager::SetValue("ui_progress", 100);
		if (!dry && DataManager::GetIntValue("tw_otaf_set_active")) {
			std::string cur = PartitionManager.Get_Active_Slot_Display();
			if (cur == "A" || cur == "B") {
				std::string other = (cur == "A") ? "B" : "A";
				gui_print("切换活动槽位: %s -> %s\\n", cur.c_str(), other.c_str());
				PartitionManager.Set_Active_Slot(other);
			} else {
				gui_print("无法确定当前槽位,请手动切换槽位\\n");
			}
		}
	}
	operation_end(op_status);
	return 0;
}

int GUIAction::otaflash(std::string arg)
{
	return otaflash_run(arg, false);
}

int GUIAction::otaflashcheck(std::string arg)
{
	return otaflash_run(arg, true);
}

""" + anchor, 1))

otaflash_impl()
def otaflash_hash_migration():
    p = Path("bootable/recovery/gui/action.cpp")
    text = p.read_text()
    if 'std::string expected_sha256 = DataManager::GetStrValue("tw_otaf_sha256");' in text:
        print("[skip] OTA GUI package SHA256 migration")
        return
    old = '\tcommand += "\\"" + arg + "\\" 2>&1";'
    new = ('\tstd::string expected_sha256 = DataManager::GetStrValue("tw_otaf_sha256");\n'
        '\tif (!expected_sha256.empty() && (expected_sha256.size() != 64 ||\n'
        '\t\t!std::all_of(expected_sha256.begin(), expected_sha256.end(),\n'
        '\t\t\t[](unsigned char c) { return std::isxdigit(c); }))) {\n'
        '\t\tgui_print("包 SHA-256 格式错误\\n");\n'
        '\t\toperation_end(1);\n'
        '\t\treturn 0;\n'
        '\t}\n'
        '\tif (!expected_sha256.empty())\n'
        '\t\tcommand += "--expected-sha256 " + RecoveryShellQuote(expected_sha256) + " ";\n'
        '\tcommand += RecoveryShellQuote(arg) + " 2>&1";')
    assert old in text, "OTA GUI package SHA256 migration: 锚点未找到"
    p.write_text(text.replace(old, new, 1))
    print("[done] OTA GUI package SHA256 migration")

otaflash_hash_migration()
patch("ROM download shell quoting migration",
    "bootable/recovery/gui/action.cpp",
    '\tstd::string command = "romdl.sh \\"" + arg + "\\" 2>&1";',
    '\tstd::string command = "romdl.sh " + RecoveryShellQuote(arg) + " 2>&1";')
patch("OTA extract parts shell quoting migration",
    "bootable/recovery/gui/action.cpp",
    '\t\tcommand += " -p \\"" + parts + "\\"";',
    '\t\tcommand += " -p " + RecoveryShellQuote(parts);')
patch("OTA extract source shell quoting migration",
    "bootable/recovery/gui/action.cpp",
    '\tcommand += " -o /sdcard/Download \\"" + arg + "\\" 2>&1";',
    '\tcommand += " -o /sdcard/Download " + RecoveryShellQuote(arg) + " 2>&1";')
patch("OTA skip list shell quoting migration",
    "bootable/recovery/gui/action.cpp",
    '\t\tcommand += "--skip-verify \\"" + skipv + "\\" ";',
    '\t\tcommand += "--skip-verify " + RecoveryShellQuote(skipv) + " ";')
patch("OTA package hash shell quoting migration",
    "bootable/recovery/gui/action.cpp",
    '\t\tcommand += "--expected-sha256 \\"" + expected_sha256 + "\\" ";',
    '\t\tcommand += "--expected-sha256 " + RecoveryShellQuote(expected_sha256) + " ";',
    skip_if='RecoveryShellQuote(expected_sha256)')
patch("OTA source shell quoting migration",
    "bootable/recovery/gui/action.cpp",
    '\tcommand += "\\"" + arg + "\\" 2>&1";',
    '\tcommand += RecoveryShellQuote(arg) + " 2>&1";',
    skip_if='command += RecoveryShellQuote(arg) + " 2>&1";')

# 切槽必须返回并回读真实 bootctrl 状态,不能把失败当成成功
patch("slot switch result declaration",
    "bootable/recovery/partitions.hpp",
    "void Set_Active_Slot(const string& Slot);",
    "bool Set_Active_Slot(const string& Slot);")
patch("slot switch result implementation",
    "bootable/recovery/partitionmanager.cpp",
    '''void TWPartitionManager::Set_Active_Slot(const string& Slot) {
	if (Slot != "A" && Slot != "B") {
		LOGERR("Set_Active_Slot invalid slot '%s'\\n", Slot.c_str());
		return;
	}
	if (Active_Slot_Display == Slot)
		return;
	LOGINFO("Setting active slot %s\\n", Slot.c_str());
#ifdef AB_OTA_UPDATER
	if (!Active_Slot_Display.empty()) {
		const auto module = BootControlClient::WaitForService();
		if (module == nullptr) {
			LOGERR("Error getting bootctrl module.\\n");
		} else {
			int32_t slot_number = 0;
			if (Slot == "B")
				slot_number = 1;
			CommandResult result = module->SetActiveBootSlot(slot_number);
			if (!result.success)
				gui_msg(Msg(msg::kError, "unable_set_boot_slot=Error changing bootloader boot slot to {1}")(Slot));
		}
		DataManager::SetValue("tw_active_slot", Slot); // Doing this outside of this if block may result in a seg fault because the DataManager may not be ready yet
	}
#else
	LOGERR("Boot slot feature not present\\n");
#endif
	Active_Slot_Display = Slot;
	if (Fstab_Processed())
		Update_System_Details();
}''',
    '''bool TWPartitionManager::Set_Active_Slot(const string& Slot) {
	if (Slot != "A" && Slot != "B") {
		LOGERR("Set_Active_Slot invalid slot '%s'\\n", Slot.c_str());
		return false;
	}
	if (Active_Slot_Display == Slot)
		return true;
	LOGINFO("Setting active slot %s\\n", Slot.c_str());
#ifdef AB_OTA_UPDATER
	if (!Active_Slot_Display.empty()) {
		const auto module = BootControlClient::WaitForService();
		if (module == nullptr) {
			LOGERR("Error getting bootctrl module.\\n");
			return false;
		}
		int32_t slot_number = Slot == "B" ? 1 : 0;
		CommandResult result = module->SetActiveBootSlot(slot_number);
		if (!result.success) {
			gui_msg(Msg(msg::kError, "unable_set_boot_slot=Error changing bootloader boot slot to {1}")(Slot));
			return false;
		}
		if (module->GetCurrentSlot() != slot_number) {
			LOGERR("Bootctrl readback did not switch to slot %s\\n", Slot.c_str());
			return false;
		}
		DataManager::SetValue("tw_active_slot", Slot); // Doing this outside of this if block may result in a seg fault because the DataManager may not be ready yet
	}
#else
	LOGERR("Boot slot feature not present\\n");
	return false;
#endif
	Active_Slot_Display = Slot;
	if (Fstab_Processed())
		Update_System_Details();
	return true;
}''')
def ota_slot_result_migration():
    p = Path("bootable/recovery/gui/action.cpp")
    original = p.read_text()
    text = original
    marker = 'if (!PartitionManager.Set_Active_Slot(other))'
    if marker not in text:
        old = '\t\t\t\tPartitionManager.Set_Active_Slot(other);'
        new = ('\t\t\t\tif (!PartitionManager.Set_Active_Slot(other)) {\n'
            '\t\t\t\t\tgui_print("切槽未获确认,请重启 recovery 核对槽位\\n");\n'
            '\t\t\t\t\top_status = 1;\n'
            '\t\t\t\t}')
        assert old in text, "OTA GUI checks slot switch result: 锚点未找到"
        text = text.replace(old, new, 1)
    text = text.replace('切槽失败,请勿重启到新槽位\\n', '切槽未获确认,请重启 recovery 核对槽位\\n')
    if text != original:
        p.write_text(text)
        print("[done] OTA GUI checks slot switch result")
    else:
        print("[skip] OTA GUI checks slot switch result")

ota_slot_result_migration()

# 16b 旧树迁移:已打过 otaflash 补丁的树补刷前切槽提示(新树由上面 impl 直接生成含提示版)
patch("otaflash pre-flash slot hint",
    "bootable/recovery/gui/action.cpp",
    '\t\tgui_print("未选择 OTA 包\\n");\n\t\toperation_end(1);\n\t\treturn 0;\n\t}\n',
    '\t\tgui_print("未选择 OTA 包\\n");\n\t\toperation_end(1);\n\t\treturn 0;\n\t}\n'
    '\tif (!dry) {\n'
    '\t\tif (DataManager::GetIntValue("tw_otaf_set_active"))\n'
    '\t\t\tgui_print("提示: 已勾选自动切槽,本次刷入成功后将切换到新槽位\\n");\n'
    '\t\telse\n'
    '\t\t\tgui_print("提示: 未勾选自动切槽,刷入完成后保持当前槽位\\n");\n'
    '\t}\n')

# 旧树迁移:otaflash 跳过验证列表扩为与 ota_parts 相同的全部 58 个分区
# (新树由上面的 impl 直接生成全量版;旧树替换旧的 6/7 项列表,两种历史形态都认)
def otaflash_skipv_all_parts():
    p = Path("bootable/recovery/gui/action.cpp")
    text = p.read_text()
    new = ('\tstatic const char* kParts[] = {"boot", "init_boot", "vendor_boot", "recovery", "dtbo",\n'
        '\t\t"vbmeta", "vbmeta_system", "system", "system_ext", "product",\n'
        '\t\t"vendor", "odm", "vendor_dlkm", "system_dlkm", "modem",\n'
        '\t\t"bluetooth", "dsp", "tz", "hyp", "xbl",\n'
        '\t\t"xbl_config", "xbl_ramdump", "xbl_ac_config", "abl", "aop",\n'
        '\t\t"aop_config", "cpucp", "cpucp_dtb", "dcp", "devcfg",\n'
        '\t\t"featenabler", "hyp_ac_config", "imagefv", "keymaster", "multiimgoem",\n'
        '\t\t"multiimgqti", "pdp", "pdp_cdb", "pvmfw", "pvmfw_signed",\n'
        '\t\t"qtvm_dtbo", "qupfw", "qweslicstore", "secretkeeper", "shrm",\n'
        '\t\t"soccp", "soccp_dcd", "soccp_debug", "splash", "spuservice",\n'
        '\t\t"tme_config", "tme_fw", "tme_seq_patch", "tz_ac_config", "tz_qti_config",\n'
        '\t\t"uefi", "uefisecapp", "vm-bootsys"};')
    olds = [
        '\tstatic const char* kParts[] = {"recovery", "boot", "init_boot", "vendor_boot",\n\t\t"vbmeta", "vbmeta_system"};',
        '\tstatic const char* kParts[] = {"recovery", "boot", "init_boot", "vendor_boot",\n\t\t"vbmeta", "vbmeta_system", "abl"};',
    ]
    for old in olds:
        if old in text:
            p.write_text(text.replace(old, new))
            print("[done] otaflash skipv all parts")
            return
    print("[skip] otaflash skipv all parts")

otaflash_skipv_all_parts()

# 17 ota_apply 依赖的静态库可见性放开(libbspatch/libxz 默认仅 update_engine 等可用)
patch("libbspatch visibility",
    "external/bsdiff/Android.bp",
    '        "//bootable/recovery:__subpackages__",',
    '        "//bootable/recovery:__subpackages__",\n        "//device/nubia/NX819J:__subpackages__",')
patch("libxz visibility",
    "external/xz-embedded/Android.bp",
    '        "//system/update_engine:__subpackages__",\n        "//tools/security/fuzzing/llm/xz_fuzzer:__subpackages__",',
    '        "//system/update_engine:__subpackages__",\n        "//tools/security/fuzzing/llm/xz_fuzzer:__subpackages__",\n        "//device/nubia/NX819J:__subpackages__",')
patch("libbrotli visibility",
    "external/brotli/Android.bp",
    '        "//bootable/recovery:__subpackages__",\n        "//bootable/deprecated-ota:__subpackages__",',
    '        "//bootable/recovery:__subpackages__",\n        "//bootable/deprecated-ota:__subpackages__",\n        "//device/nubia/NX819J:__subpackages__",')
patch("libbz visibility",
    "external/bzip2/Android.bp",
    '        "//bootable/recovery:__subpackages__",\n        "//bootable/deprecated-ota:__subpackages__",',
    '        "//bootable/recovery:__subpackages__",\n        "//bootable/deprecated-ota:__subpackages__",\n        "//device/nubia/NX819J:__subpackages__",')

# 18 设置列表支持右侧开关(icon placement="right"),不影响默认单选/多选列表
patch("listbox right icon member",
    "bootable/recovery/gui/objects.hpp",
    '\tbool isTextParsed;\n};\n\nclass GUIPartitionList',
    '\tbool isTextParsed;\n\tbool mIconOnRight;\n};\n\nclass GUIPartitionList')
patch("listbox right icon attr",
    "bootable/recovery/gui/listbox.cpp",
    '''\tmIconSelected = mIconUnselected = NULL;
\tmUpdate = 0;
\tisCheckList = isTextParsed = false;

\t// Get the icons, if any
\tchild = FindNode(node, "icon");
\tif (child) {
\t\tmIconSelected = LoadAttrImage(child, "selected");
\t\tmIconUnselected = LoadAttrImage(child, "unselected");
\t}''',
    '''\tmIconSelected = mIconUnselected = NULL;
\tmUpdate = 0;
\tisCheckList = isTextParsed = false;
\tmIconOnRight = false;

\t// Get the icons, if any
\tchild = FindNode(node, "icon");
\tif (child) {
\t\tmIconSelected = LoadAttrImage(child, "selected");
\t\tmIconUnselected = LoadAttrImage(child, "unselected");
\t\tattr = child->first_attribute("placement");
\t\tmIconOnRight = attr && !strcmp(attr->value(), "right");
\t}''')
patch("listbox right icon render",
    "bootable/recovery/gui/listbox.cpp",
    '''\tImageResource* icon = item.selected ? mIconSelected : mIconUnselected;
\tconst std::string& text = item.displayName;

\tRenderStdItem(yPos, selected, icon, text.c_str());
}''',
    '''\tImageResource* icon = item.customIcon ? item.customIcon : (item.selected ? mIconSelected : mIconUnselected);
\tconst std::string& text = item.displayName;

\tif (!mIconOnRight) {
\t\tRenderStdItem(yPos, selected, icon, text.c_str());
\t\treturn;
\t}

\tif (hasHighlightColor && selected) {
\t\tgr_color(mHighlightColor.red, mHighlightColor.green, mHighlightColor.blue, mHighlightColor.alpha);
\t\tgr_fill(mRenderX, yPos, mRenderW, actualItemHeight);
\t}
\tif (selected)
\t\tgr_color(mFontHighlightColor.red, mFontHighlightColor.green, mFontHighlightColor.blue, mFontHighlightColor.alpha);
\telse
\t\tgr_color(mFontColor.red, mFontColor.green, mFontColor.blue, mFontColor.alpha);

\tint padding = mFontHeight / 2;
\tint iconW = icon && icon->GetResource() ? icon->GetWidth() : 0;
\tint iconH = icon && icon->GetResource() ? icon->GetHeight() : 0;
\tif (mFont && mFont->GetResource()) {
\t\tint textW = mRenderW - iconW - padding * 3;
\t\tgr_textEx_scaleW(mRenderX + padding, yPos + actualItemHeight / 2, text.c_str(),
\t\t\tmFont->GetResource(), textW, TEXT_ONLY_RIGHT, 0);
\t}
\tif (icon && icon->GetResource()) {
\t\tgr_blit(icon->GetResource(), 0, 0, iconW, iconH,
\t\t\tmRenderX + mRenderW - iconW - padding, yPos + (actualItemHeight - iconH) / 2);
\t}
}''', skip_if='item.subtitle.empty()')

patch("listbox custom item icon declaration",
    "bootable/recovery/gui/objects.hpp",
    '''\t\tstd::vector<Condition> mConditions;
\t};''',
    '''\t\tstd::vector<Condition> mConditions;
\t\tImageResource* customIcon = NULL;
\t};''', skip_if='std::string subtitle;')
patch("listbox custom item icon parse",
    "bootable/recovery/gui/listbox.cpp",
    '''\t\titem.displayName = attr->value();
\t\titem.variableValue = gui_parse_text(child->value());''',
    '''\t\titem.displayName = attr->value();
\t\titem.customIcon = LoadAttrImage(child, "icon");
\t\tif (item.customIcon && item.customIcon->GetResource())
\t\t\tSetMaxIconSize(std::max(maxIconWidth, item.customIcon->GetWidth()),
\t\t\t\tstd::max(maxIconHeight, item.customIcon->GetHeight()));
\t\titem.variableValue = gui_parse_text(child->value());''')
patch("listbox custom item icon render",
    "bootable/recovery/gui/listbox.cpp",
    '\tImageResource* icon = item.selected ? mIconSelected : mIconUnselected;',
    '\tImageResource* icon = item.customIcon ? item.customIcon : (item.selected ? mIconSelected : mIconUnselected);')
patch("listbox search subtitle item",
    "bootable/recovery/gui/objects.hpp",
    '\t\tImageResource* customIcon = NULL;\n\t};',
    '\t\tstd::string subtitle;\n\t\tImageResource* customIcon = NULL;\n\t};')
patch("listbox search subtitle font declaration",
    "bootable/recovery/gui/objects.hpp",
    '\tbool isTextParsed;\n\tbool mIconOnRight;\n};\n\nclass GUIPartitionList',
    '\tFontResource* mSubtitleFont;\n\tCOLOR mSubtitleColor;\n\tbool isTextParsed;\n\tbool mIconOnRight;\n};\n\nclass GUIPartitionList')
patch("listbox search subtitle font parse",
    "bootable/recovery/gui/listbox.cpp",
    '\tSetMaxIconSize(iconWidth, iconHeight);\n',
    '\tSetMaxIconSize(iconWidth, iconHeight);\n'
    '\tmSubtitleFont = NULL;\n'
    '\tConvertStrToColor("white", &mSubtitleColor);\n'
    '\tchild = FindNode(node, "subfont");\n'
    '\tif (child) {\n'
    '\t\tmSubtitleFont = LoadAttrFont(child, "resource");\n'
    '\t\tmSubtitleColor = LoadAttrColor(child, "color", mFontColor);\n'
    '\t}\n')
patch("listbox search subtitle item parse",
    "bootable/recovery/gui/listbox.cpp",
    '\t\titem.variableValue = gui_parse_text(child->value());\n',
    '\t\titem.variableValue = gui_parse_text(child->value());\n'
    '\t\tattr = child->first_attribute("subtitle");\n'
    '\t\tif (attr) item.subtitle = attr->value();\n')
patch("listbox search subtitle translation",
    "bootable/recovery/gui/listbox.cpp",
    '\t\t\t\titem.displayName = gui_parse_text(item.displayName);\n',
    '\t\t\t\titem.displayName = gui_parse_text(item.displayName);\n'
    '\t\t\t\titem.subtitle = gui_parse_text(item.subtitle);\n')
patch("listbox search subtitle render",
    "bootable/recovery/gui/listbox.cpp",
    '\tif (!mIconOnRight) {\n\t\tRenderStdItem(yPos, selected, icon, text.c_str());',
    '\tif (!item.subtitle.empty() && mSubtitleFont && mSubtitleFont->GetResource()) {\n'
    '\t\tif (hasHighlightColor && selected) {\n'
    '\t\t\tgr_color(mHighlightColor.red, mHighlightColor.green, mHighlightColor.blue, mHighlightColor.alpha);\n'
    '\t\t\tgr_fill(mRenderX, yPos, mRenderW, actualItemHeight);\n'
    '\t\t}\n'
    '\t\tif (selected)\n'
    '\t\t\tgr_color(mFontHighlightColor.red, mFontHighlightColor.green, mFontHighlightColor.blue, mFontHighlightColor.alpha);\n'
    '\t\telse\n'
    '\t\t\tgr_color(mFontColor.red, mFontColor.green, mFontColor.blue, mFontColor.alpha);\n'
    '\t\tint textX = mRenderX + 50;\n'
    '\t\tint textW = mRenderW - 100;\n'
    '\t\tgr_textEx_scaleW(textX, yPos + actualItemHeight * 2 / 7, text.c_str(),\n'
    '\t\t\tmFont->GetResource(), textW, TEXT_ONLY_RIGHT, 0);\n'
    '\t\tgr_color(mSubtitleColor.red, mSubtitleColor.green, mSubtitleColor.blue, mSubtitleColor.alpha);\n'
    '\t\tgr_textEx_scaleW(textX, yPos + actualItemHeight * 3 / 4, item.subtitle.c_str(),\n'
    '\t\t\tmSubtitleFont->GetResource(), textW, TEXT_ONLY_RIGHT, 0);\n'
    '\t\treturn;\n'
    '\t}\n'
    '\tif (!mIconOnRight) {\n\t\tRenderStdItem(yPos, selected, icon, text.c_str());')
patch("slidervalue foreground declaration",
    "bootable/recovery/gui/objects.hpp",
    '\tImageResource *mBackgroundImage;\n\tImageResource *mHandleImage;',
    '\tImageResource *mBackgroundImage;\n\tImageResource *mForegroundImage;\n\tImageResource *mHandleImage;')
patch("slidervalue foreground init",
    "bootable/recovery/gui/slidervalue.cpp",
    '\tmBackgroundImage = NULL;\n\tmHandleImage = NULL;',
    '\tmBackgroundImage = NULL;\n\tmForegroundImage = NULL;\n\tmHandleImage = NULL;')
patch("slidervalue foreground parse",
    "bootable/recovery/gui/slidervalue.cpp",
    '\t\tmBackgroundImage = LoadAttrImage(child, "background");\n\t\tmHandleImage = LoadAttrImage(child, "handle");',
    '\t\tmBackgroundImage = LoadAttrImage(child, "background");\n\t\tmForegroundImage = LoadAttrImage(child, "foreground");\n\t\tmHandleImage = LoadAttrImage(child, "handle");')
patch("slidervalue foreground render",
    "bootable/recovery/gui/slidervalue.cpp",
    '\t// slider\n\tuint32_t sliderX = mLineX + (mValuePct*(mLineW - mSliderW))/100;',
    '\tif (mForegroundImage && mForegroundImage->GetResource()) {\n'
    '\t\tint fillW = (mValuePct * (mLineW - mSliderW)) / 100 + mSliderW / 2;\n'
    '\t\tgr_clip(mLineX, mLineY, fillW, mLineH);\n'
    '\t\tgr_blit(mForegroundImage->GetResource(), 0, 0, mLineW, mLineH, mLineX, mLineY);\n'
    '\t\tgr_noclip();\n'
    '\t}\n\n'
    '\t// slider\n\tuint32_t sliderX = mLineX + (mValuePct*(mLineW - mSliderW))/100;')

patch("listbox explicit default selection",
    "bootable/recovery/gui/listbox.cpp",
    '\t\titem.selected = (child->value() == currentValue);',
    '\t\titem.selected = (child->value() == currentValue);\n'
    '\t\tattr = child->first_attribute("selected");\n'
    '\t\tif (attr) item.selected = atoi(attr->value());')
patch("listbox explicit selection updates current value",
    "bootable/recovery/gui/listbox.cpp",
    '''\t\tattr = child->first_attribute("selected");
\t\tif (attr) item.selected = atoi(attr->value());''',
    '''\t\tattr = child->first_attribute("selected");
\t\tif (attr) item.selected = atoi(attr->value());
\t\tif (item.selected) {
\t\t\tcurrentValue = item.variableValue;
\t\t\tDataManager::SetValue(mVariable, currentValue);
\t\t}''')

# 11 ActionThread 忙碌状态变量(历史遗留,主题已不使用,保留无害)
patch("action thread busy var set",
    "bootable/recovery/gui/action.cpp",
    """void ActionThread::run(void *data)
{
	ThreadData *d = (ThreadData*)data;""",
    """void ActionThread::run(void *data)
{
	DataManager::SetValue("tw_action_thread_running", 1);
	ThreadData *d = (ThreadData*)data;""")
patch("action thread busy var clear",
    "bootable/recovery/gui/action.cpp",
    """	pthread_mutex_lock(&m_act_lock);
	m_thread_running = false;
	pthread_mutex_unlock(&m_act_lock);
	delete d;
}""",
    """	pthread_mutex_lock(&m_act_lock);
	m_thread_running = false;
	pthread_mutex_unlock(&m_act_lock);
	DataManager::SetValue("tw_action_thread_running", 0);
	delete d;
}""")

# 11b ActionThread 忙碌状态变量保留(SetValue 无副作用),但 WLAN 页按钮不再按
#     忙碌隐藏:一旦有动作线程未正常结束,该变量会卡在 1,所有 WLAN 按钮永久消失
def wlan_button_guard():
    theme = Path("bootable/recovery/gui/theme/common/portrait.xml")
    text = theme.read_text()
    cond = '\n\t\t\t\t<condition var1="tw_action_thread_running" var2="0"/>'
    if cond not in text:
        print("[skip] wlan button busy guard removed")
        return
    theme.write_text(text.replace(cond, ''))
    print("[done] wlan button busy guard removed")

wlan_button_guard()

# 12 Wi-Fi 记住密码:连接成功后由 root GUI 进程直接写 /persist/twrp/wpa_supplicant.conf
#    (supplicant 以 uid wifi 运行,SELinux 下无权写 /tmp/recovery 里的配置,
#     wpa_cli save_config 必然 EACCES,实测 FAIL;故不再走 save_config + cp)
def wifi_save_persist():
    p = Path("bootable/recovery/gui/action.cpp")
    text = p.read_text()
    if "std::string ssid_hex;" in text:
        print("[skip] wifi save config on connect")
        return
    anchor = """    gui_forceRender();
    return 0;
}

int GUIAction::wlangetstatus(std::string arg __unused) {"""
    old_start = text.find("    // Persist the configured network")
    if old_start >= 0:
        old_end = text.find(anchor, old_start)
        assert old_end >= 0, "wifi_save_persist: 旧补丁结束位置未找到"
        text = text[:old_start] + text[old_end:]
    import re
    text = re.sub(
        r"    // Persist the configured network\(s\).*?"
        r"run_command_get_output\([^\n]*wpa_supplicant\.conf[^\n]*\);\n"
        r"\n",
        "",
        text,
        flags=re.S,
    )
    lines = [l for l in text.split("\n")
             if "save_config" not in l and "wpa_supplicant.conf" not in l]
    text = "\n".join(lines)
    assert anchor in text, "wifi_save_persist: 锚点未找到,源码可能已变更"
    new_block = '''    // Write credentials atomically; keep the previous network on any failure.
    {
        std::string ssid_hex;
        static const char hex[] = "0123456789abcdef";
        for (unsigned char c : selectedWlan) {
            ssid_hex += hex[c >> 4];
            ssid_hex += hex[c & 0x0f];
        }
        std::string psk_escaped;
        bool psk_valid = true;
        for (unsigned char c : password) {
            if (c < 0x20 || c == 0x7f) {
                psk_valid = false;
                break;
            }
            if (c == '\\\\' || c == '"')
                psk_escaped += '\\\\';
            psk_escaped += c;
        }
        if (!psk_valid) {
            logBox->AddLogLine("[ERROR] Wi-Fi password contains unsupported control characters", "error");
        } else {
            std::string wconf = "ctrl_interface=/tmp/recovery/sockets\\nupdate_config=1\\nap_scan=1\\n\\nnetwork={\\n";
            wconf += "\\tssid=" + ssid_hex + "\\n";
            wconf += "\\tkey_mgmt=" + key_mgmt + "\\n";
            if (!password.empty() && encryption != "Open")
                wconf += "\\tpsk=\\"" + psk_escaped + "\\"\\n";
            wconf += "}\\n";
            TWFunc::Exec_Cmd("mkdir -p /persist/twrp");
            const std::string tmp_conf = "/persist/twrp/wpa_supplicant.conf.tmp";
            const std::string saved_conf = "/persist/twrp/wpa_supplicant.conf";
            int wcf = open(tmp_conf.c_str(), O_WRONLY | O_CREAT | O_TRUNC | O_NOFOLLOW, 0600);
            bool write_ok = wcf >= 0 && fchmod(wcf, 0600) == 0;
            size_t written = 0;
            while (write_ok && written < wconf.size()) {
                ssize_t n = write(wcf, wconf.data() + written, wconf.size() - written);
                if (n < 0 && errno == EINTR) continue;
                if (n <= 0) {
                    write_ok = false;
                    break;
                }
                written += n;
            }
            if (write_ok && fsync(wcf) != 0) write_ok = false;
            if (wcf >= 0 && close(wcf) != 0) write_ok = false;
            if (write_ok && rename(tmp_conf.c_str(), saved_conf.c_str()) == 0) {
                logBox->AddLogLine("[INFO] Wi-Fi config saved, auto-connect on next boot", "normal");
            } else {
                remove(tmp_conf.c_str());
                logBox->AddLogLine("[ERROR] Failed to save Wi-Fi config to /persist", "error");
            }
        }
    }

''' + anchor
    p.write_text(text.replace(anchor, new_block))
    print("[done] wifi save config on connect")

wifi_save_persist()

# 12b Skyward WLAN UI: 替换 Wi-Fi 动作实现为状态变量驱动的后端,并启用 Skyward 风格列表控件
def skyward_wlan_ui():
    patch_dir = Path("device/nubia/NX819J/patches")
    # 1) 列表控件
    wlanlist_dst = Path("bootable/recovery/gui/wlanlist.cpp")
    wlanlist_src = (patch_dir / "gui_wlanlist.cpp").read_text()
    if wlanlist_dst.read_text() != wlanlist_src:
        wlanlist_dst.write_text(wlanlist_src)
        print("[done] skyward wlanlist")
    else:
        print("[skip] skyward wlanlist")

    # 2) 动作声明
    p = Path("bootable/recovery/gui/objects.hpp")
    text = p.read_text()
    old_decl = """\tint wlanstart(std::string arg);
\tint wlanstop(std::string arg);
\tint wlanscan(std::string arg);
\tint wlanconnect(std::string arg);
\tint wlangetstatus(std::string arg);
\tint wlantest(std::string arg);"""
    new_decl = old_decl + """
\tint wlanrefresh(std::string arg);
\tint wlantoggle(std::string arg);
\tint wlaninfoselected(std::string arg);
\tint wlanjoineddetails(std::string arg);
\tint wlandisconnect(std::string arg);
\tint wlanforget(std::string arg);"""
    if "int wlanrefresh(std::string arg);" not in text:
        assert old_decl in text, "skyward_wlan_ui: action decl anchor not found"
        text = text.replace(old_decl, new_decl, 1)

    # 3) GUIWlanList 类定义
    if "bool mConditionActive;" not in text:
        cstart = text.index("class GUIWlanList : public GUIScrollList")
        cend = text.index("\n};\n", cstart) + len("\n};\n")
        new_class = """class GUIWlanList : public GUIScrollList
{
public:
\tGUIWlanList(xml_node<>* node);
\tvirtual ~GUIWlanList();

public:
\tvirtual int Update();
\tvirtual int NotifyVarChange(const std::string& varName, const std::string& value);
\tvirtual void SetPageFocus(int inFocus);
\tvirtual int NotifyTouch(TOUCH_STATE state, int x, int y);
\tvirtual size_t GetItemCount();
\tvirtual void RenderItem(size_t itemindex, int yPos, bool selected);
\tvirtual void NotifySelect(size_t item_selected);

public:
\tstruct WlanItem {
\t\tstd::string ssid;
\t\tstd::string signal;
\t\tstd::string encryption;
\t\tbool selected;
\t\tint kind;
\t\tint level;
\t\tint signal_dbm;
\t\tint freq_mhz;
\t\tint band_flags;
\t\tbool saved;
\t\tbool locked;
\t\tstd::string subtitle;
\t\tWlanItem() : selected(false), kind(0), level(0), signal_dbm(-100),
\t\t\tfreq_mhz(0), band_flags(0), saved(false), locked(false) {}
\t};

protected:
\tvoid SelectItem(size_t index);
\tvoid RunItemActions(const std::vector<GUIAction*>& actions);

protected:
\tstd::vector<WlanItem> mList;
\tstd::string mVariable;
\tstd::string currentValue;
\tImageResource* mIconSelected;
\tImageResource* mIconUnselected;
\tbool updateList;
\tbool mConditionActive;
\tsize_t mDetailsPressed;
\tint mRowHeight;
\tFontResource* mSubtitleFont;
\tCOLOR mSubtitleColor;
\tCOLOR mAccentColor;
\tImageResource* mFan[4];
\tImageResource* mLock;
\tImageResource* mRound;
\tImageResource* mTag[8];
\tstd::vector<GUIAction*> mSelectActions;
\tstd::vector<GUIAction*> mDetailsActions;
};
"""
        text = text[:cstart] + new_class + text[cend:]
    p.write_text(text)
    print("[done] skyward wlan objects.hpp")

    # 4) action.cpp: 注册表与实现
    p = Path("bootable/recovery/gui/action.cpp")
    text = p.read_text()
    old_reg = """#ifndef TW_NO_NETWORK
        ADD_ACTION(wlanstart);
        ADD_ACTION(wlanstop);
        ADD_ACTION(wlanscan);
        ADD_ACTION(wlanconnect);
        ADD_ACTION(wlangetstatus);
        ADD_ACTION(wlantest);
#endif"""
    new_reg = """#ifndef TW_NO_NETWORK
        ADD_ACTION(wlaninfoselected);
        ADD_ACTION(wlanjoineddetails);
#endif"""
    if old_reg in text:
        text = text.replace(old_reg, "", 1)
    if new_reg in text:
        text = text.replace(new_reg + "\n", "", 1)
    caller_anchor = "\t\tADD_ACTION(wlancheck);\n"
    caller_block = (caller_anchor +
                    "#ifndef TW_NO_NETWORK\n"
                    "\t\tADD_ACTION(wlaninfoselected);\n"
                    "\t\tADD_ACTION(wlanjoineddetails);\n"
                    "#endif\n")
    if "ADD_ACTION(wlaninfoselected);" not in text:
        assert caller_anchor in text, "skyward_wlan_ui: caller registration anchor not found"
        text = text.replace(caller_anchor, caller_block, 1)
    threaded_anchor = "\t\t// These actions will run in a separate thread\n\t\tADD_ACTION(flash);"
    threaded_block = """\t\t// These actions will run in a separate thread
#ifndef TW_NO_NETWORK
\t\tADD_ACTION(wlanstart);
\t\tADD_ACTION(wlanstop);
\t\tADD_ACTION(wlanscan);
\t\tADD_ACTION(wlanconnect);
\t\tADD_ACTION(wlangetstatus);
\t\tADD_ACTION(wlantest);
\t\tADD_ACTION(wlanrefresh);
\t\tADD_ACTION(wlantoggle);
\t\tADD_ACTION(wlandisconnect);
\t\tADD_ACTION(wlanforget);
#endif
\t\tADD_ACTION(flash);"""
    if "ADD_ACTION(wlantoggle);" not in text:
        assert threaded_anchor in text, "skyward_wlan_ui: threaded registration anchor not found"
        text = text.replace(threaded_anchor, threaded_block, 1)
    new_marker = "#ifndef TW_NO_NETWORK\n// ===== NX819J Skyward WLAN UI backend v1 ====="
    old_marker = "#ifndef TW_NO_NETWORK\nstatic GUIBorderedLogBox* s_wlanLogBox = NULL;"
    start = text.find(new_marker)
    if start < 0:
        start = text.find(old_marker)
    assert start >= 0, "skyward_wlan_actions.inc: wifi block start not found"
    end = text.find("\n#endif\n", start)
    assert end >= 0, "skyward_wlan_actions.inc: wifi block end not found"
    body = (patch_dir / "gui_wlan_actions.inc").read_text().rstrip("\n")
    new_block = "#ifndef TW_NO_NETWORK\n" + body + "\n#endif\n"
    if text[start:end + len("\n#endif\n")] != new_block:
        text = text[:start] + new_block + text[end + len("\n#endif\n"):]
        print("[done] skyward wlan actions")
    else:
        print("[skip] skyward wlan actions")
    p.write_text(text)
    print("[done] skyward wlan ui")

skyward_wlan_ui()

# 12c USB OTG storage: stock fstab.qcom xHCI wildcard entry matched with fnmatch
# so uevents (hotplug) and Coldboot (inserted at boot) only match the USB bus.
def usb_otg_storage():
    pm = Path("bootable/recovery/partitionmanager.cpp")
    text = pm.read_text()
    changed = False
    if "#include <fnmatch.h>" not in text:
        anchor = "#include <sys/socket.h>\n"
        assert anchor in text, "usb_otg_storage: socket include anchor not found"
        text = text.replace(anchor, anchor + "#include <fnmatch.h>\n", 1)
        changed = True

    new_match = ("\t\tif (!(*iter)->Sysfs_Entry.empty()) {\n"
                 "\t\t\tif (fnmatch((*iter)->Sysfs_Entry.c_str(), uevent_data.sysfs_path.c_str(), 0) == 0) {")
    if new_match not in text:
        old_match = ("\tfor (iter = Partitions.begin(); iter != Partitions.end(); iter++) {\n"
                     "\t\tif (!(*iter)->Sysfs_Entry.empty()) {\n"
                     "\t\t\tstring device;\n"
                     "\t\t\tsize_t wildcard = (*iter)->Sysfs_Entry.find(\"*\");\n"
                     "\t\t\tif (wildcard != string::npos) {\n"
                     "\t\t\t\tdevice = (*iter)->Sysfs_Entry.substr(0, wildcard);\n"
                     "\t\t\t} else {\n"
                     "\t\t\t\tdevice = (*iter)->Sysfs_Entry;\n"
                     "\t\t\t}\n"
                     "\t\t\tif (device == uevent_data.sysfs_path.substr(0, device.size())) {")
        assert old_match in text, "usb_otg_storage: uevent match anchor not found"
        text = text.replace(old_match,
            "\tfor (iter = Partitions.begin(); iter != Partitions.end(); iter++) {\n"
            "\t\tif (!(*iter)->Sysfs_Entry.empty()) {\n"
            "\t\t\tif (fnmatch((*iter)->Sysfs_Entry.c_str(), uevent_data.sysfs_path.c_str(), 0) == 0) {", 1)
        changed = True
    old_log = 'LOGINFO("Found a match \'%s\' \'%s\'\\n", uevent_data.block_device.c_str(), device.c_str());'
    new_log = 'LOGINFO("Found a match \'%s\' \'%s\'\\n", uevent_data.block_device.c_str(), (*iter)->Sysfs_Entry.c_str());'
    if old_log in text:
        text = text.replace(old_log, new_log, 1)
        changed = True

    new_cold = ("\t\tstring Match_Path = Real_Path;\n"
                "\t\tif (Match_Path.compare(0, 4, \"/sys\") == 0)\n"
                "\t\t\tMatch_Path = Match_Path.substr(4);\n"
                "\t\tfor (iter = sysfs_entries->begin(); iter != sysfs_entries->end(); iter++) {\n"
                "\t\t\tif (fnmatch(iter->c_str(), Match_Path.c_str(), 0) == 0) {")
    if new_cold not in text:
        old_cold = ("\t\tfor (iter = sysfs_entries->begin(); iter != sysfs_entries->end(); iter++) {\n"
                    "\t\t\tif (Real_Path.find((*iter)) != string::npos) {")
        assert old_cold in text, "usb_otg_storage: coldboot scan anchor not found"
        text = text.replace(old_cold, new_cold, 1)
        changed = True
    old_push = ("\t\tif (!(*iter)->Sysfs_Entry.empty()) {\n"
                "\t\t\tsize_t wildcard_pos = (*iter)->Sysfs_Entry.find(\"*\");\n"
                "\t\t\tif (wildcard_pos == string::npos)\n"
                "\t\t\t\twildcard_pos = (*iter)->Sysfs_Entry.size();\n"
                "\t\t\tsysfs_entries.push_back((*iter)->Sysfs_Entry.substr(0, wildcard_pos));\n"
                "\t\t}")
    new_push = ("\t\tif (!(*iter)->Sysfs_Entry.empty())\n"
                "\t\t\tsysfs_entries.push_back((*iter)->Sysfs_Entry);")
    if old_push in text:
        text = text.replace(old_push, new_push, 1)
        changed = True
    if changed:
        pm.write_text(text)
        print("[done] usb otg uevent matching")
    else:
        print("[skip] usb otg uevent matching")

    pp = Path("bootable/recovery/partition.cpp")
    pt = pp.read_text()
    old_label = ("\t\tstring display = Get_Volume_Label(item);\n"
                 "\t\tif (display.empty())\n"
                 "\t\t\tdisplay = Storage_Name;")
    new_label = ("\t\tstring display = Get_Volume_Label(item);\n"
                 "\t\tif (display.empty()) {\n"
                 "\t\t\tdisplay = Display_Name;\n"
                 "\t\t\tif (display.empty() || display == \"usb-otg\" || display == \"usb_otg\")\n"
                 "\t\t\t\tdisplay = \"USB OTG\";\n"
                 "\t\t}")
    if new_label not in pt:
        assert old_label in pt, "usb_otg_storage: wildcard label anchor not found"
        pp.write_text(pt.replace(old_label, new_label, 1))
        print("[done] usb otg wildcard label")
    else:
        print("[skip] usb otg wildcard label")

usb_otg_storage()

def usb_otg_scanner():
    inc = (Path("device/nubia/NX819J/patches/usb_otg_scanner.inc").read_text().rstrip("\n") + "\n")
    pm = Path("bootable/recovery/partitionmanager.cpp")
    text = pm.read_text()
    changed = False
    for inc_line, anchor in (("#include <algorithm>\n", "#include <map>\n"),
                             ("#include <limits.h>\n", "#include <unistd.h>\n")):
        if inc_line.strip() not in text:
            assert anchor in text, f"usb_otg_scanner: include anchor not found: {anchor.strip()}"
            text = text.replace(anchor, anchor + inc_line, 1)
            changed = True
    marker = "// ===== NX819J USB OTG storage scanner v1 ====="
    end_marker = "// ===== end NX819J USB OTG storage scanner =====\n"
    if marker in text:
        start = text.index(marker)
        end = text.index(end_marker, start) + len(end_marker)
        if text[start:end] != inc:
            text = text[:start] + inc + text[end:]
            changed = True
    else:
        anchor = ("void TWPartitionManager::Get_Partition_List(string ListType, "
                  "std::vector<PartitionList> *Partition_List) {\n")
        assert anchor in text, "usb_otg_scanner: Get_Partition_List anchor not found"
        text = text.replace(anchor, inc + "\n" + anchor, 1)
        changed = True
    old_body = ("void TWPartitionManager::Get_Partition_List(string ListType, "
                "std::vector<PartitionList> *Partition_List) {\n"
                "\tstd::vector<TWPartition*>::iterator iter;\n")
    new_body = ("void TWPartitionManager::Get_Partition_List(string ListType, "
                "std::vector<PartitionList> *Partition_List) {\n"
                "\tstd::vector<TWPartition*>::iterator iter;\n"
                "\tif (ListType == \"storage\" || ListType == \"mount\")\n"
                "\t\tRefresh_USB_Storage();\n")
    if new_body not in text:
        assert old_body in text, "usb_otg_scanner: list body anchor not found"
        text = text.replace(old_body, new_body, 1)
        changed = True
    if changed:
        pm.write_text(text)
        print("[done] usb otg storage scanner")
    else:
        print("[skip] usb otg storage scanner")

    hdr = Path("bootable/recovery/partitions.hpp")
    ht = hdr.read_text()
    decl_anchor = "\tvoid Get_Partition_List(string ListType, std::vector<PartitionList> *Partition_List);\n"
    decl_line = "\tvoid Refresh_USB_Storage();                                                // Discovers USB OTG mass-storage devices\n"
    if "void Refresh_USB_Storage();" not in ht:
        assert decl_anchor in ht, "usb_otg_scanner: header decl anchor not found"
        hdr.write_text(ht.replace(decl_anchor, decl_anchor + decl_line, 1))
        print("[done] usb otg storage scanner decl")
    else:
        print("[skip] usb otg storage scanner decl")

usb_otg_scanner()

# 13 刷机脚本环境修正:updater 去 CRLF/补 shebang,注入 PATH,ENOEXEC 兜底
def updater_env_fixup():
    p = Path("bootable/recovery/twrpinstall/twinstall.cpp")
    text = p.read_text()
    if "Sanitize_Updater_Binary" in text:
        print("[skip] updater env fixup")
        return

    inc_anchor = "#include <android-base/unique_fd.h>"
    assert inc_anchor in text, "updater_env_fixup: include 锚点未找到"
    text = text.replace(inc_anchor,
        inc_anchor + "\n\n#include <algorithm>\n#include <fstream>", 1)

    run_anchor = ("static int Run_Update_Binary(const char *path, int* wipe_cache, zip_type ztype) {\n"
                  "\tint ret_val, pipe_fd[2], status, zip_verify;\n")
    assert run_anchor in text, "updater_env_fixup: Run_Update_Binary 锚点未找到"
    sanitize_fn = r'''// Sanitize the extracted updater script: strip CR line endings and add a
// shebang to plain scripts that lack one. Some packages ship update-binary
// with CRLF line endings or without a #! line, which makes execve fail.
static void Sanitize_Updater_Binary() {
	struct stat st;
	if (stat(TMP_UPDATER_BINARY_PATH, &st) != 0 || st.st_size < 4)
		return;
	std::ifstream in(TMP_UPDATER_BINARY_PATH, std::ios::binary);
	std::string content((std::istreambuf_iterator<char>(in)), std::istreambuf_iterator<char>());
	in.close();
	if (content.compare(0, 4, "\x7f" "ELF") == 0)
		return;
	bool dirty = false;
	if (content.find('\r') != std::string::npos) {
		content.erase(std::remove(content.begin(), content.end(), '\r'), content.end());
		dirty = true;
	}
	if (content.compare(0, 2, "#!") != 0) {
		content.insert(0, "#!/sbin/sh\n");
		dirty = true;
	}
	if (dirty) {
		std::ofstream out(TMP_UPDATER_BINARY_PATH, std::ios::binary | std::ios::trunc);
		out << content;
	}
}

'''
    text = text.replace(run_anchor,
        sanitize_fn + run_anchor + "\n\tSanitize_Updater_Binary();", 1)

    fork_anchor = ("""\tif (pid == 0) {\n"""
                   """\t\tclose(pipe_fd[0]);\n"""
                   """\t\texecve(chr_args[0], const_cast<char**>(chr_args), environ);\n"""
                   """\t\tprintf("E:Can't execute '%s': %s\\n", chr_args[0], strerror(errno));\n"""
                   """\t\t_exit(-1);\n"""
                   """\t}\n""")
    assert fork_anchor in text, "updater_env_fixup: fork 锚点未找到"
    fork_new = ("""\tif (pid == 0) {\n"""
                """\t\tclose(pipe_fd[0]);\n"""
                """\t\t// Flash scripts often assume a full Android shell environment.\n"""
                """\t\tsetenv("PATH", "/sbin:/system/bin:/system/xbin:/vendor/bin:/odm/bin:/tmp", 1);\n"""
                """\t\tsetenv("LD_LIBRARY_PATH", "/sbin:/system/lib64:/vendor/lib64:/odm/lib64", 1);\n"""
                """\t\texecve(chr_args[0], const_cast<char**>(chr_args), environ);\n"""
                """\t\tif (errno == ENOEXEC) {\n"""
                """\t\t\t// Plain script without a shebang: run it with the recovery shell.\n"""
                """\t\t\tstd::vector<std::string> sh_args;\n"""
                """\t\t\tsh_args.push_back("/sbin/sh");\n"""
                """\t\t\tfor (size_t i = 0; i < args.size(); i++)\n"""
                """\t\t\t\tsh_args.push_back(args[i]);\n"""
                """\t\t\tconst char* sh_argv[sh_args.size() + 1];\n"""
                """\t\t\tsh_argv[sh_args.size()] = NULL;\n"""
                """\t\t\tfor (size_t i = 0; i < sh_args.size(); i++)\n"""
                """\t\t\t\tsh_argv[i] = sh_args[i].c_str();\n"""
                """\t\t\texecve("/sbin/sh", const_cast<char**>(sh_argv), environ);\n"""
                """\t\t}\n"""
                """\t\tprintf("E:Can't execute '%s': %s\\n", chr_args[0], strerror(errno));\n"""
                """\t\t_exit(-1);\n"""
                """\t}\n""")
    text = text.replace(fork_anchor, fork_new, 1)
    p.write_text(text)
    print("[done] updater env fixup")

updater_env_fixup()

# 24 修复 j 等越界字形的杂点和逐行 memcpy 越界写
patch("truetype glyph copy clipping",
    "bootable/recovery/minuitwrp/truetype.cpp",
    '''	dest_itr += (offY + base - glyph->top)*dest->stride + (offX + glyph->left);

	// FIXME: if glyph->left is negative and everything else is 0 (e.g. letter 'j' in Roboto-Regular),
	// the result might end up being before the buffer - I'm not sure how to properly handle this.
	if(dest_itr < dest->data)
		dest_itr = dest->data;

	for(y = 0; y < glyph->bitmap.rows; ++y)
	{
		memcpy(dest_itr, src_itr, glyph->bitmap.width);
		src_itr += glyph->bitmap.pitch;
		dest_itr += dest->stride;
	}
	return 0;''',
    '''	int dest_x = offX + glyph->left;
	int dest_y = offY + base - glyph->top;
	for(y = 0; y < glyph->bitmap.rows; ++y)
	{
		int dy = dest_y + y;
		if (dy < 0 || dy >= (int)dest->height)
			continue;
		int src_x = 0;
		int dx = dest_x;
		int copy_width = glyph->bitmap.width;
		if (dx < 0) {
			src_x = -dx;
			copy_width -= src_x;
			dx = 0;
		}
		copy_width = std::min(copy_width, (int)dest->width - dx);
		if (copy_width > 0)
			memcpy(dest->data + dy * dest->stride + dx,
				glyph->bitmap.buffer + y * glyph->bitmap.pitch + src_x, copy_width);
	}
	return 0;''')
patch("truetype remove unused glyph iterators",
    "bootable/recovery/minuitwrp/truetype.cpp",
    '''	unsigned y;
	uint8_t *src_itr = glyph->bitmap.buffer;
	uint8_t *dest_itr = dest->data;''',
    '''	unsigned y;''')
patch("truetype glyph overhang bounds",
    "bootable/recovery/minuitwrp/truetype.cpp",
    '''	int i, x, diff, char_idx, prev_idx = 0;
	int height;''',
    '''	int i, x, diff, char_idx, prev_idx = 0;
	int min_left = 0, max_right = 0;
	int height;''')
patch("truetype measure glyph bounds",
    "bootable/recovery/minuitwrp/truetype.cpp",
    '''			if(max_width != -1 && total_w + diff > max_width)
				break;

			total_w += diff;''',
    '''			if(max_width != -1 && total_w + diff > max_width)
				break;

			int glyph_left = total_w + ent->glyph->left;
			min_left = std::min(min_left, glyph_left);
			max_right = std::max(max_right, glyph_left + (int)ent->glyph->bitmap.width);
			total_w += diff;
			max_right = std::max(max_right, total_w);''')
patch("truetype allocate full glyph bounds",
    "bootable/recovery/minuitwrp/truetype.cpp",
    '''	data = (uint8_t *)malloc(total_w*height);
    memset(data, 0, total_w*height);	x = 0;
	prev_idx = 0;

	surface->version = sizeof(*surface);
	surface->width = total_w;
	surface->height = height;
	surface->stride = total_w;''',
    '''	int left_shift = std::max(0, -min_left);
	int surface_width = max_right + left_shift;
	data = (uint8_t *)malloc(surface_width*height);
    memset(data, 0, surface_width*height);	x = left_shift;
	prev_idx = 0;

	surface->version = sizeof(*surface);
	surface->width = surface_width;
	surface->height = height;
	surface->stride = surface_width;''')

# 14 brotli/lz4 recovery 变体(上游只读,幂等打补丁)
patch("brotli recovery variant",
    "external/brotli/Android.bp",
    """cc_binary {
    name: "brotli",
    host_supported: true,
    cflags: ["-Werror"],""",
    """cc_binary {
    name: "brotli",
    host_supported: true,
    recovery: true,
    static_executable: true,
    cflags: ["-Werror"],""")

# lz4:host 已占用模块名,设备版叫 lz4_recovery,stem 保持装出 lz4
lz4_recovery_bp = '''
// Device variant for recovery ramdisk (twrp_NX819J). Named lz4_recovery
// because the host cc_binary above already owns the "lz4" module name;
// stem keeps the installed binary name as plain "lz4".
cc_binary {
    name: "lz4_recovery",
    srcs: [
        "bench.c",
        "lz4io.c",
        "lz4cli.c",
        "timefn.c",
        "threadpool.c",
        "lorem.c",
    ],
    cflags: [
        "-Wall",
        "-Werror",
        "-O3",
    ],
    recovery: true,
    static_executable: true,
    static_libs: ["liblz4"],
    stl: "none",
    stem: "lz4",
}
'''
patch("lz4 recovery variant",
    "external/lz4/programs/Android.bp",
    "", lz4_recovery_bp, append=True)
# ===== NX819J: lock overlay / TWRP crash / decrypt restore fixes =====
patch("NX819J lock overlay on power key",
    "bootable/recovery/gui/blanktimer.cpp",
    'void blanktimer::toggleBlank(void) {\n'
    '\tif (state == kOn) {\n'
    '\t\tblank();\n'
    '\t\tPageManager::ChangeOverlay("lock");\n'
    '\t} else {\n'
    '\t\tresetTimerAndUnblank();\n'
    '\t}\n'
    '}\n',
    'void blanktimer::toggleBlank(void) {\n'
    '#ifdef TW_NO_SCREEN_TIMEOUT\n'
    '\t// TW_NO_SCREEN_TIMEOUT disables blank()/timeout handling, so implement a\n'
    '\t// real power-key screen off/on toggle here (brightness + lock overlay).\n'
    '\tpthread_mutex_lock(&mutex);\n'
    '\tif (state == kOn) {\n'
    '\t\torig_brightness = getBrightness();\n'
    '\t\tif (orig_brightness.empty())\n'
    '\t\t\torig_brightness = "3000";\n'
    '\t\tstate = kOff;\n'
    '\t\tTWFunc::Set_Brightness("0");\n'
    '\t\tPageManager::ChangeOverlay("lock");\n'
    '\t} else {\n'
    '\t\tstate = kOn;\n'
    '\t\tPageManager::ChangeOverlay("");\n'
    '\t\tTWFunc::Set_Brightness(orig_brightness);\n'
    '\t\tgui_forceRender();\n'
    '\t}\n'
    '\tpthread_mutex_unlock(&mutex);\n'
    '#else\n'
    '\tif (state == kOn) {\n'
    '\t\tblank();\n'
    '\t\tPageManager::ChangeOverlay("lock");\n'
    '\t} else {\n'
    '\t\tresetTimerAndUnblank();\n'
    '\t}\n'
    '#endif\n'
    '}\n')

patch("NX819J ignore input while screen off",
    "bootable/recovery/gui/gui.cpp",
    '\tswitch (ev.type)\n'
    '\t{\n'
    '\tcase EV_ABS:\n',
    '\t// When the screen is off (power key), swallow all input except the\n'
    '\t// power key so hidden pages/overlays cannot be activated.\n'
    '\tif (blankTimer.isScreenOff() && !(ev.type == EV_KEY && ev.code == KEY_POWER))\n'
    '\t\treturn true;\n'
    '\n'
    '\tswitch (ev.type)\n'
    '\t{\n'
    '\tcase EV_ABS:\n')

patch("NX819J include FsCrypt in partition.cpp",
    "bootable/recovery/partition.cpp",
    '\t#include "Decrypt.h"\n#endif',
    '\t#include "Decrypt.h"\n'
    '#ifdef TW_INCLUDE_FBE\n'
    '\t#include "FsCrypt.h"\n'
    '#endif\n'
    '#endif')

patch("NX819J verify CE key before skipping decrypt",
    "bootable/recovery/partition.cpp",
    '\tproperty_get("ro.crypto.fs_crypto_blkdev", crypto_blkdev, "error");\n'
    '\tif (strcmp(crypto_blkdev, "error") != 0) {\n',
    '\tproperty_get("ro.crypto.fs_crypto_blkdev", crypto_blkdev, "error");\n'
    '\t// The ro property survives a TWRP process restart, but the fscrypt CE key\n'
    '\t// installed in the old process does not. Only trust the property when the\n'
    '\t// CE key is actually present in this process; otherwise fall through so\n'
    '\t// Decrypt_Data() re-runs and installs the CE key again.\n'
    '\tbool ce_key_loaded = false;\n'
    '#ifdef TW_INCLUDE_FBE\n'
    '\tfor (int uid : fscrypt_get_unlocked_users()) {\n'
    '\t\tif (uid == 0) {\n'
    '\t\t\tce_key_loaded = true;\n'
    '\t\t\tbreak;\n'
    '\t\t}\n'
    '\t}\n'
    '#else\n'
    '\tce_key_loaded = true;\n'
    '#endif\n'
    '\tif (strcmp(crypto_blkdev, "error") != 0 && ce_key_loaded) {\n')

twrp_crash_handler_code = r'''
#include <ucontext.h>
#include <fcntl.h>
#include <string.h>
#include <unistd.h>
#include <execinfo.h>

static void twrp_crash_handler(int sig, siginfo_t* si, void* uctx) {
    int fd = open("/tmp/twrp_crash.txt", O_WRONLY | O_CREAT | O_APPEND, 0644);
    if (fd >= 0) {
        ucontext_t* uc = (ucontext_t*)uctx;
        char buf[512];
        int len = snprintf(buf, sizeof(buf),
            "CRASH sig=%d code=%d addr=%p pc=%llx lr=%llx sp=%llx r0=%llx r1=%llx r2=%llx x29=%llx\n",
            sig, si ? si->si_code : 0, si ? si->si_addr : NULL,
            (unsigned long long)uc->uc_mcontext.pc,
            (unsigned long long)uc->uc_mcontext.regs[30],
            (unsigned long long)uc->uc_mcontext.sp,
            (unsigned long long)uc->uc_mcontext.regs[0],
            (unsigned long long)uc->uc_mcontext.regs[1],
            (unsigned long long)uc->uc_mcontext.regs[2],
            (unsigned long long)uc->uc_mcontext.regs[29]);
        if (len > 0) write(fd, buf, len);
        void* frames[32];
        int nf = backtrace(frames, 32);
        const char btag[] = "BACKTRACE:";
        write(fd, btag, sizeof(btag) - 1);
        for (int i = 0; i < nf; i++) {
            int bl = snprintf(buf, sizeof(buf), " %p", frames[i]);
            if (bl > 0) write(fd, buf, bl);
        }
        write(fd, "\n", 1);
        int mfd = open("/proc/self/maps", O_RDONLY);
        if (mfd >= 0) {
            char mbuf[512];
            ssize_t n;
            while ((n = read(mfd, mbuf, sizeof(mbuf))) > 0)
                write(fd, mbuf, n);
            close(mfd);
        }
        close(fd);
    }
    _exit(139);
}

static void install_twrp_crash_handler() {
    struct sigaction sa;
    memset(&sa, 0, sizeof(sa));
    sa.sa_sigaction = twrp_crash_handler;
    sa.sa_flags = SA_SIGINFO | SA_RESETHAND;
    sigemptyset(&sa.sa_mask);
    sigaction(SIGSEGV, &sa, NULL);
    sigaction(SIGBUS, &sa, NULL);
    sigaction(SIGABRT, &sa, NULL);
}
'''
patch("NX819J crash handler",
    "bootable/recovery/twrp.cpp",
    "int main(int argc, char **argv) {\n",
    twrp_crash_handler_code + "\nint main(int argc, char **argv) {\n")
patch("NX819J crash handler install",
    "bootable/recovery/twrp.cpp",
    "\tsignal(SIGPIPE, SIG_IGN);\n",
    "\tsignal(SIGPIPE, SIG_IGN);\n\tinstall_twrp_crash_handler();\n")

patch("NX819J blkid null probe guard",
    "bootable/recovery/partition.cpp",
    '\tpr = blkid_new_probe_from_filename(Actual_Block_Device.c_str());\n'
    '\tif (blkid_do_fullprobe(pr)) {\n',
    '\tpr = blkid_new_probe_from_filename(Actual_Block_Device.c_str());\n'
    '\tif (!pr) {\n'
    '\t\tLOGINFO("blkid_new_probe_from_filename failed for %s\\n", Actual_Block_Device.c_str());\n'
    '\t\treturn;\n'
    '\t}\n'
    '\tif (blkid_do_fullprobe(pr)) {\n')

patch("NX819J reuse active metadata dm device",
    "system/vold/MetadataCrypt.cpp",
    '    auto& dm = DeviceMapper::Instance();\n'
    '    if (dm_name == kDmNameUserdata && dm.GetState(dm_name) == DmDeviceState::SUSPENDED) {\n'
    '        // The device was created in advance, populate it now.\n'
    '        if (!dm.LoadTableAndActivate(dm_name, table)) {\n'
    '            LOG(ERROR) << "Failed to populate default-key device " << dm_name;\n'
    '            return false;\n'
    '        }\n'
    '        if (!dm.WaitForDevice(dm_name, 20s, crypto_blkdev)) {\n'
    '            LOG(ERROR) << "Failed to wait for default-key device " << dm_name;\n'
    '            return false;\n'
    '        }\n'
    '    } else if (!dm.CreateDevice(dm_name, table, crypto_blkdev, 5s)) {\n'
    '        LOG(ERROR) << "Could not create default-key device " << dm_name;\n'
    '        return false;\n'
    '    }',
    '    auto& dm = DeviceMapper::Instance();\n'
    '    DmDeviceState dm_state = dm.GetState(dm_name);\n'
    '    if (dm_name == kDmNameUserdata && dm_state == DmDeviceState::SUSPENDED) {\n'
    '        // The device was created in advance, populate it now.\n'
    '        if (!dm.LoadTableAndActivate(dm_name, table)) {\n'
    '            LOG(ERROR) << "Failed to populate default-key device " << dm_name;\n'
    '            return false;\n'
    '        }\n'
    '        if (!dm.WaitForDevice(dm_name, 20s, crypto_blkdev)) {\n'
    '            LOG(ERROR) << "Failed to wait for default-key device " << dm_name;\n'
    '            return false;\n'
    '        }\n'
    '    } else if (dm_name == kDmNameUserdata && dm_state == DmDeviceState::ACTIVE) {\n'
    '        // A previous recovery process already created this device; reuse it.\n'
    '        if (!dm.WaitForDevice(dm_name, 5s, crypto_blkdev)) {\n'
    '            LOG(ERROR) << "Failed to wait for existing default-key device " << dm_name;\n'
    '            return false;\n'
    '        }\n'
    '    } else if (!dm.CreateDevice(dm_name, table, crypto_blkdev, 5s)) {\n'
    '        LOG(ERROR) << "Could not create default-key device " << dm_name;\n'
    '        return false;\n'
    '    }')

PY

# 主题包依赖补丁后的 portrait.xml;built ui.xml 仅用于取 themeversion,无则默认 6
if python3 -c "import PIL" 2>/dev/null; then
	echo "==> [3.5/5] 重建主题包"
	for theme in keqing skyward; do
		THEME_SRC="$DEVICE_DIR/themes/$theme/ui.zip"
		python3 "$DEVICE_DIR/tools/make_${theme}_theme.py" "$PWD" "$THEME_SRC" \
			&& cp -f "$THEME_SRC" "$DEVICE_DIR/recovery/root/twres/themes/$theme.zip"
	done
	DARK_THEME_SRC="$DEVICE_DIR/themes/skyward_dark/ui.zip"
	python3 "$DEVICE_DIR/tools/make_skyward_theme.py" "$PWD" "$DARK_THEME_SRC" \
		&& cp -f "$DARK_THEME_SRC" "$DEVICE_DIR/recovery/root/twres/themes/skyward_dark.zip"
else
	echo "错误:缺少 PIL，无法保证主题与当前补丁一致；请安装 pillow（Python 3.14 需 11.3+，推荐 pillow==12.1.0）" >&2
	exit 1
fi

echo "==> [4/5] 加载构建环境"
set +u
source build/envsetup.sh >/dev/null
export ALLOW_MISSING_DEPENDENCIES=true
set -u

echo "==> [5/5] 编译 vendorbootimage (-j$JOBS, 最多重试 $RETRIES 次)"
# 失败重试即续建;保持 set +u(lunch 引用未定义变量会秒败)
set +u
rc=1
for i in $(seq 1 "$RETRIES"); do
	echo "---- 第 $i 次尝试 ----"
	# lunch 必须在当前 shell 跑:它靠 export TARGET_PRODUCT 等变量给 mka 用,
	# 放子 shell "( lunch )" 里变量随子 shell 结束丢失,mka 拿到空配置,
	# release-config 直接报 failed to run
	if lunch "$LUNCH_COMBO" >/dev/null 2>&1 && mka -j"$JOBS" vendorbootimage; then
		rc=0
		break
	fi
	echo "    失败,3 秒后重试..."
	sleep 3
done
if [ $rc -ne 0 ]; then
	echo "构建连续 $RETRIES 次失败,请检查日志;若日志里有 SIGSEGV/panic 且位置随机,先排查宿主机内存/散热"
	exit 1
fi

echo "==> [5.5/5] 同步 recovery 动态库"
# 增量构建的 relink 依赖可能不会刷新 recovery/root 中的 libminuitwrp。
# 统一用本次构建出的系统库覆盖后再打包，避免热更新正常、重启后回退旧代码。
MINUI_SYSTEM="out/target/product/NX819J/system/lib64/libminuitwrp.so"
MINUI_RECOVERY="out/target/product/NX819J/recovery/root/system/lib64/libminuitwrp.so"
cp -f "$MINUI_SYSTEM" "$MINUI_RECOVERY"
if [ "${TW_SKIP_RELINK_MKA:-0}" != "1" ]; then
	mka -j"$JOBS" vendorbootimage
fi
cmp -s "$MINUI_SYSTEM" "$MINUI_RECOVERY" || { echo "错误:libminuitwrp.so 同步失败" >&2; exit 1; }

# Android 17 vendor HALs need symbols only present in the stock libc++.so
# (e.g. __hash_memory). Replace the TWRP-built system libc++.so with the stock
# copy carried in the ramdisk vendor/lib64.
STOCK_LIBCPP="$DEVICE_DIR/recovery/root/vendor/lib64/libc++.so"
REC_ROOT="out/target/product/NX819J/recovery/root"
if [ -f "$STOCK_LIBCPP" ] && ! cmp -s "$STOCK_LIBCPP" "$REC_ROOT/system/lib64/libc++.so"; then
	cp -f "$STOCK_LIBCPP" "$REC_ROOT/system/lib64/libc++.so"
	chmod 0644 "$REC_ROOT/system/lib64/libc++.so"
	echo "    [done] recovery 系统 libc++.so 已替换为 stock Android 17 版"
fi
# 增量构建时 relink_binaries 不会因 keystore2 更新而重跑,手动同步系统版本
cp -f out/target/product/NX819J/system/bin/keystore2 "$REC_ROOT/system/bin/keystore2"
chmod 0755 "$REC_ROOT/system/bin/keystore2"
# 重新打包 recovery fragment(mka 可能已用旧文件生成过 fragment)
REC_FRAG_DIR="out/target/product/NX819J/obj/PACKAGING/vendor_ramdisk_fragments_intermediates"
rm -f "$REC_FRAG_DIR"/recovery.cpio.zst
out/host/linux-x86/bin/mkbootfs "$REC_ROOT" | out/host/linux-x86/bin/lz4 -l -12 --favor-decSpeed > "$REC_FRAG_DIR/recovery.cpio.lz4"
echo "    [done] recovery fragment 已重新打包"

echo "==> [5.8/5] 组装 vendor_boot.img (stock 4K/16K ramdisk + DTB + TWRP recovery fragment)"
# Pick the newest recovery fragment (stale recovery.cpio.zst from older builds may exist).
RECOVERY_FRAGMENT=$(find out/target/product/NX819J/obj/PACKAGING -path '*vendor_ramdisk_fragments*' -name 'recovery.cpio*' -printf '%T@ %p\n' 2>/dev/null | sort -n | tail -1 | cut -d' ' -f2-)
if [ -z "$RECOVERY_FRAGMENT" ]; then
	echo "错误: 未找到 TWRP recovery ramdisk fragment" >&2
	exit 1
fi
echo "    recovery fragment: $RECOVERY_FRAGMENT"
FINGERPRINT=$(cat out/target/product/NX819J/build_fingerprint.txt 2>/dev/null || echo "REDMAGIC/twrp_NX819J/NX819J:16/BP2A/eng")
python3 "$DEVICE_DIR/tools/repack_vendor_boot.py" \
	--mkbootimg system/tools/mkbootimg/mkbootimg.py \
	--avbtool external/avb/avbtool.py \
	--prebuilt-dir "$DEVICE_DIR/prebuilt/vendor_boot" \
	--recovery "$RECOVERY_FRAGMENT" \
	--fingerprint "$FINGERPRINT" \
	--output "out/target/product/NX819J/vendor_boot.img"

IMG="out/target/product/NX819J/vendor_boot.img"
STAMP=$(date +%Y%m%d-%H%M%S)
DATED="out/target/product/NX819J/TWRP-3.7.1-17-NX819J-$STAMP.img"
DATED_ZIP="out/target/product/NX819J/TWRP-3.7.1-17-NX819J-$STAMP-recovery.zip"
cp "$IMG" "$DATED"

echo "==> [5.9/5] 生成卡刷包 (TWRP Install 直接刷入当前槽位 vendor_boot)"
HELPER="out/target/product/NX819J/recovery/root/system/bin/nx819j-vendorboot-update"
if [ ! -f "$HELPER" ]; then
	echo "错误: 未找到 vendor_boot 更新器: $HELPER" >&2
	exit 1
fi
python3 "$DEVICE_DIR/tools/make_recovery_zip.py" \
	--vendor-boot "$IMG" \
	--helper "$HELPER" \
	--version "TWRP-3.7.1-17-NX819J" \
	--fingerprint "$FINGERPRINT" \
	--tree-root . \
	--output "$DATED_ZIP"
cp -f "$DATED_ZIP" out/target/product/NX819J/TWRP-3.7.1-17-NX819J-recovery.zip

echo ""
echo "==> 构建完成"
echo "    镜像: $IMG"
echo "    备份: $DATED"
echo "    卡刷包: $DATED_ZIP"
