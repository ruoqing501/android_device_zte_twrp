#!/bin/bash
# NX809J TWRP 本地完整构建脚本(含全部补丁,单文件自给自足)
#
# 用法:
#   ./build_twrp.sh              # 增量构建(默认 -j10,失败自动重试)
#   ./build_twrp.sh --sync       # 先 repo sync + 拉设备树最新代码再构建
#   ./build_twrp.sh --clean      # 清 out 全量构建
#   JOBS=16 ./build_twrp.sh      # 指定并行度
#
# 产物: out/target/product/sm88XX/recovery.img
#       并复制为 out/target/product/sm88XX/TWRP-3.7.1-16-sm88XX-<日期>.img

set -euo pipefail
cd "$(dirname "$0")"

JOBS="${JOBS:-10}"
LUNCH_COMBO="twrp_sm88XX-bp2a-eng"   # 统一使用 bp2a(对应 BUILD_ID BP2A.250605.031.A2)
DEVICE_DIR="device/zte/sm88XX"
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
	repo sync -j"$JOBS" --no-tags
	git -C "$DEVICE_DIR" pull --rebase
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

# wpa_supplicant 源码不在 manifest 里,缺了就克隆
if [ ! -d external/wpa_supplicant_8 ]; then
	echo "    克隆 wpa_supplicant 源码..."
	git clone --depth=1 --branch android-16.0.0_r1 \
		https://android.googlesource.com/platform/external/wpa_supplicant_8 \
		external/wpa_supplicant_8
fi

# p7zip(7zr 解压,安装页直接刷 7z 包)
if [ ! -d external/p7zip ]; then
	echo "    克隆 p7zip 源码..."
	git clone --depth=1 https://github.com/p7zip-project/p7zip external/p7zip
fi
cp -f "$DEVICE_DIR/patches/p7zip_Android.bp" external/p7zip/Android.bp

# zstd 直接用 manifest 里 external/zstd 的官方 CLI 模块(BoardConfig 里
# TW_INCLUDE_ZSTD := true 把它 relink 进 ramdisk),无需额外克隆

python3 - <<'PY'
from pathlib import Path

def patch(name, path, old, new, append=False):
    """幂等替换补丁:new 已存在则跳过;append=True 时把 new 追加到文件尾。"""
    p = Path(path)
    text = p.read_text()
    if new in text:
        print(f"[skip] {name}")
        return
    if append:
        p.write_text(text + new)
        print(f"[done] {name}")
        return
    assert old in text, f"{name}: 锚点未找到,源码可能已变更,需要更新补丁"
    p.write_text(text.replace(old, new))
    print(f"[done] {name}")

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

# 5 开机解密:Decrypt_DE 重试 3x2ms -> 500x20ms(等 keymint/gatekeeper HAL 就绪)
patch("Decrypt_DE boot retry",
    "bootable/recovery/partition.cpp",
    "\tint retry_count = 3;\n"
    "\twhile (!android::keystore::Decrypt_DE() && --retry_count)\n"
    "\t\tusleep(2000);\n",
    "\t// keymint/gatekeeper/secretkeeper HALs may still be starting when TWRP\n"
    "\t// gets here (the keymint TEE channel alone can take seconds). 3x2ms is\n"
    "\t// not nearly enough; wait up to ~10s so the decrypt page reliably shows.\n"
    "\tint retry_count = 500;\n"
    "\twhile (!android::keystore::Decrypt_DE() && --retry_count)\n"
    "\t\tusleep(20000);\n")

# 6 WLAN 页:日志框下边缘 row16a -> row14a(不再盖住第一排按钮)
patch("wlan page logbox",
    "bootable/recovery/gui/theme/common/portrait.xml",
    '<borderedlogbox toprow="%row3_y%" bottomrow="%row16a_y%"',
    '<borderedlogbox toprow="%row3_y%" bottomrow="%row14a_y%"')

# 7 默认时区:Olson 名称 Asia/Shanghai(UTC+8,无夏令时)。
#    不用 POSIX 形式的 "CST-8":显示结果一样,但 TWRP 会把它写进
#    persist.sys.timezone,而 Android 只认 Olson 名称,非法值有副作用。
#    兼容三种现状:原厂默认值 / 旧补丁 CST-8 / 已是 Asia/Shanghai。
def timezone_shanghai():
    p = Path("bootable/recovery/data.cpp")
    text = p.read_text()
    if '"Asia/Shanghai"' in text:
        print("[skip] default timezone Asia/Shanghai")
        return
    replaced = False
    for old, new in [
        ('TW_TIME_ZONE_VAR, "CST6CDT,M3.2.0,M11.1.0"', 'TW_TIME_ZONE_VAR, "Asia/Shanghai"'),
        ('TW_TIME_ZONE_VAR, "CST-8"', 'TW_TIME_ZONE_VAR, "Asia/Shanghai"'),
        ('TW_TIME_ZONE_GUISEL, "CST6;CDT,M3.2.0,M11.1.0"', 'TW_TIME_ZONE_GUISEL, "Asia/Shanghai;"'),
        ('TW_TIME_ZONE_GUISEL, "CST-8;"', 'TW_TIME_ZONE_GUISEL, "Asia/Shanghai;"'),
    ]:
        if old in text:
            text = text.replace(old, new)
            replaced = True
    assert replaced, "timezone_shanghai: 锚点未找到,源码可能已变更"
    p.write_text(text)
    print("[done] default timezone Asia/Shanghai")

timezone_shanghai()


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
	std::string command = "romdl.sh \\"" + arg + "\\" 2>&1";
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

romdl_impl()

# 9b 停止下载(romdlstop)+ Wi-Fi 状态检查(wlancheck)动作
patch("romdlstop wlancheck decl",
    "bootable/recovery/gui/objects.hpp",
    "\tint romdl(std::string arg);",
    "\tint romdl(std::string arg);\n\tint romdlstop(std::string arg);\n\tint wlancheck(std::string arg);")
patch("romdlstop wlancheck register",
    "bootable/recovery/gui/action.cpp",
    "\t\tADD_ACTION(romdl);",
    "\t\tADD_ACTION(romdl);\n\t\tADD_ACTION(romdlstop);\n\t\tADD_ACTION(wlancheck);")
patch("romdl cancel flag reset",
    "bootable/recovery/gui/action.cpp",
    '\toperation_start("ROM Download");',
    '\toperation_start("ROM Download");\n\tDataManager::SetValue("tw_romdl_cancel", 0);')
# 跳过判断用循环内 break 这一特征行:9d 的 ROMDL_FILE 解析块插在
# break 和 gui_print 之间后,整段 new 不再是源码子串,不能直接交给 patch()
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

# 9c 取消下载走独立 cancel 线程:原生代码只有 cancelbackup 返回
#    THREAD_CANCEL,romdlstop 会被排进正在下载的主动作线程,
#    触发 "Another threaded action is already running"(线程错误)
#    注意跳过判断不带右括号:后面 otaripstop 补丁会把该行扩成
#    "cancelbackup || romdlstop || otaripstop",也算已打过。
if 'func == "cancelbackup" || func == "romdlstop"' in Path("bootable/recovery/gui/action.cpp").read_text():
    print("[skip] romdlstop cancel thread")
else:
    patch("romdlstop cancel thread",
        "bootable/recovery/gui/action.cpp",
        '\tif (needsThread) {\n\t\tif (func == "cancelbackup")\n\t\t\treturn THREAD_CANCEL;',
        '\tif (needsThread) {\n\t\tif (func == "cancelbackup" || func == "romdlstop")\n\t\t\treturn THREAD_CANCEL;')

# 9d 下载完成后可一键刷机:romdl.sh 成功时输出 ROMDL_FILE:<路径> 标记,
#    romdl 动作解析它存进 tw_romdl_file;action_complete 页据此把右下
#    "重启"按钮换成"安装",点安装把该包入队并跳到 flash_confirm 刷机。
#    每次下载/提取开始时清空,失败或停止不会留下残留的安装按钮。
patch("romdl file var clear on start",
    "bootable/recovery/gui/action.cpp",
    '\toperation_start("ROM Download");\n\tDataManager::SetValue("tw_romdl_cancel", 0);',
    '\toperation_start("ROM Download");\n\tDataManager::SetValue("tw_romdl_cancel", 0);\n\tDataManager::SetValue("tw_romdl_file", "");')
patch("romdl file var clear on otarip",
    "bootable/recovery/gui/action.cpp",
    '\toperation_start("OTA Extract");\n\tDataManager::SetValue("tw_otarip_cancel", 0);',
    '\toperation_start("OTA Extract");\n\tDataManager::SetValue("tw_otarip_cancel", 0);\n\tDataManager::SetValue("tw_romdl_file", "");')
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

# 10 安装页直接刷压缩包:按 magic 自动识别 zstd/7z 并解压(支持
#    .7z.zst 链式;旧版 7z/zstd 补丁块会被先移除,幂等)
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
    block = Path("device/zte/sm88XX/patches/nxdl_extension_page.xml").read_text().strip()
    text = theme.read_text()
    if block in text:
        print("[skip] nxdl extension page")
        return
    # 插入点:旧 extension 页的位置(stock 主题必有)
    start = text.index('<page name="extension">')
    start = text.rindex('\n', 0, start) + 1
    # 删除本补丁会插入的所有页面(新旧版本都清理,防止重复插入)
    for name in ("extension", "extension_menu", "romdl", "nxdl_url", "ota_menu", "ota_extract", "ota_url", "ota_parts"):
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

# 15 扩展页"官方 OTA 提取":otarip/otaripstop 动作。
#    otarip 调用 otaextract.sh(统一入口:payload OTA 包转 otaripper,
#    无 payload.bin 的线刷包用 7zr 直接抽取 Firmware/*.img;支持本地
#    路径和 http(s) 直链,分区列表从 tw_ota_parts 读,留空提取全部),
#    输出实时打到 action_page 控制台;otaripstop 走 cancel 线程
#    pkill 掉(同 romdlstop 模式)。
patch("otarip decl",
    "bootable/recovery/gui/objects.hpp",
    "\tint romdlstop(std::string arg);\n\tint wlancheck(std::string arg);",
    "\tint romdlstop(std::string arg);\n\tint wlancheck(std::string arg);\n\tint otarip(std::string arg);\n\tint otaripstop(std::string arg);")
patch("otarip register",
    "bootable/recovery/gui/action.cpp",
    "\t\tADD_ACTION(romdlstop);\n\t\tADD_ACTION(wlancheck);",
    "\t\tADD_ACTION(romdlstop);\n\t\tADD_ACTION(wlancheck);\n\t\tADD_ACTION(otarip);\n\t\tADD_ACTION(otaripstop);")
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
	if (arg.empty()) {
		gui_print("未选择 OTA 包或地址\\n");
		operation_end(1);
		return 0;
	}
	std::string parts;
	DataManager::GetValue("tw_ota_parts", parts);
	std::string command = "otaextract.sh -n";
	if (!parts.empty())
		command += " -p \\"" + parts + "\\"";
	command += " -o /sdcard/Download \\"" + arg + "\\" 2>&1";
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

# 已打过旧版 otarip 的树做迁移:命令从 otaripper 直调改为 otaextract.sh
# 统一入口,停止时连带 pkill 提取进程(新树插入的已是新版,自动 skip)
patch("otarip via otaextract.sh",
    "bootable/recovery/gui/action.cpp",
    '\tstd::string command = "/system/bin/otaripper -n";',
    '\tstd::string command = "otaextract.sh -n";')
patch("otaripstop kill otaextract",
    "bootable/recovery/gui/action.cpp",
    '\tTWFunc::Exec_Cmd("pkill otaripper");',
    '\tTWFunc::Exec_Cmd("pkill otaripper; pkill -f otaextract.sh; pkill 7zr");')

# 11 ActionThread 忙碌状态暴露给主题变量,WLAN 页按钮忙碌时隐藏,
#    避免重复点击的动作被丢弃并刷 "Another threaded action" 错误日志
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

def wlan_button_guard():
    theme = Path("bootable/recovery/gui/theme/common/portrait.xml")
    text = theme.read_text()
    if "tw_action_thread_running" in text:
        print("[skip] wlan button busy guard")
        return
    start = text.index('<page name="wlan">')
    end = text.index('</page>', start)
    page = text[start:end]
    old = '<condition var1="tw_disable_network" var2="0"/>'
    new = old + '\n\t\t\t\t<condition var1="tw_action_thread_running" var2="0"/>'
    assert old in page, "wlan_button_guard: 锚点未找到,主题可能已变更"
    text = text[:start] + page.replace(old, new) + text[end:]
    theme.write_text(text)
    print("[done] wlan button busy guard")

wlan_button_guard()

# 12 Wi-Fi 记住密码:wlanconnect 后把 wpa_supplicant.conf 持久化到
#    /persist/twrp/(/persist 不参与 FBE 加密,不依赖 /data 解密;
#    init.recovery.qcom.rc 在 on fs 已把 /persist 挂为 rw,无需再 mount;
#    不要用 `twrp mount` CLI——decrypt 页阶段 ORS 管道重建会丢命令死锁)。
#    init_wlan.sh 开机时拷回,wpa_supplicant 自动重连)。
#    保存前校验配置里确有 network= 块,防止空模板覆盖已保存的配置。
#    兼容三种现状:未打过补丁 / 旧 /sdcard 版 / 旧 /data/media/0 版。
def wifi_save_persist():
    p = Path("bootable/recovery/gui/action.cpp")
    text = p.read_text()
    new_cmd = ('run_command_get_output("mkdir -p /persist/twrp; '
               'grep -q ^network= /tmp/recovery/wpa_supplicant.conf && '
               'cp /tmp/recovery/wpa_supplicant.conf /persist/twrp/wpa_supplicant.conf");')
    if new_cmd in text:
        print("[skip] wifi save config on connect")
        return
    anchor = """    gui_forceRender();
    return 0;
}

int GUIAction::wlangetstatus(std::string arg __unused) {"""
    # 先清掉旧版补丁(/sdcard 或 /data/media/0 变体),回到原始锚点
    import re
    text2 = re.sub(
        r"    // Persist the configured network\(s\).*?"
        r"run_command_get_output\([^\n]*wpa_supplicant\.conf[^\n]*\);\n"
        r"\n",
        "",
        text,
        flags=re.S,
    )
    # 旧版补丁是两行 run_command_get_output,上面的正则只吃掉一行,再兜底逐行删
    lines = [l for l in text2.split("\n")
             if "save_config" not in l and "/sdcard/TWRP" not in l and "/data/media/0/TWRP" not in l]
    text2 = "\n".join(lines)
    assert anchor in text2, "wifi_save_persist: 锚点未找到,源码可能已变更"
    new_block = ("    // Persist the configured network(s) so Wi-Fi reconnects automatically\n"
                 "    // on the next boot. Stored on /persist (not FBE-encrypted, available\n"
                 "    // without decrypting /data); init_wlan.sh copies it back at boot.\n"
                 "    // Only overwrite the persisted copy when the config actually has a\n"
                 "    // network block, so an empty template can never clobber it.\n"
                 "    " + new_cmd.replace("run_command_get_output",
                     "run_command_get_output(std::string(WPACLI) + \" -i\" + IFACE + \" -p\" + CTRL_DIR + \" save_config\");\n    run_command_get_output", 1) + "\n"
                 "\n" + anchor)
    p.write_text(text2.replace(anchor, new_block))
    print("[done] wifi save config on connect")

wifi_save_persist()

# 13 刷机脚本环境自动修正:有的刷机包 update-binary 没配环境。
#    a) 解出 /tmp/updater 后预处理:去 CRLF(否则 #! 行解释器带 \r 直接
#       ENOENT)、非 ELF 且缺 shebang 的脚本补 #!/sbin/sh;
#    b) fork 子进程 execve 前注入 PATH / LD_LIBRARY_PATH(所有后代进程继承,
#       覆盖脚本里 run_program 调外部命令的场景);
#    c) execve 返回 ENOEXEC(还是碰到没 shebang 的纯脚本)时兜底用 /sbin/sh 跑。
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

# 14 brotli/lz4 recovery 变体:让刷机脚本能用 .br 和 .lz4。
#    external 仓库是上游只读代码,本地改动不提交,由这里幂等打补丁。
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

# lz4:programs/Android.bp 里 host 已占用 "lz4" 模块名,设备版叫
# lz4_recovery,stem 保持装出来的二进制仍叫 lz4
lz4_recovery_bp = '''
// Device variant for recovery ramdisk (twrp_sm88XX). Named lz4_recovery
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
PY

echo "==> [4/5] 加载构建环境"
set +u
source build/envsetup.sh >/dev/null
export ALLOW_MISSING_DEPENDENCIES=true
set -u

echo "==> [5/5] 编译 recoveryimage (-j$JOBS, 最多重试 $RETRIES 次)"
# soong 偶发 panic/SIGSEGV 时 ninja 已落盘的部分可复用,重试即续建
# 注意保持 set +u:lunch/mka 内部会引用未定义变量(如 BUILD_VAR_CACHE_READY),
# -u 会让 lunch 直接失败且输出被重定向吃掉,表现为"秒败"
set +u
rc=1
for i in $(seq 1 "$RETRIES"); do
	echo "---- 第 $i 次尝试 ----"
	# lunch 必须在当前 shell 跑:它靠 export TARGET_PRODUCT 等变量给 mka 用,
	# 放子 shell "( lunch )" 里变量随子 shell 结束丢失,mka 拿到空配置,
	# release-config 直接报 failed to run
	if lunch "$LUNCH_COMBO" >/dev/null 2>&1 && mka -j"$JOBS" recoveryimage; then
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

IMG="out/target/product/sm88XX/recovery.img"
DATED="out/target/product/sm88XX/TWRP-3.7.1-16-sm88XX-$(date +%Y%m%d-%H%M%S).img"
cp "$IMG" "$DATED"

echo ""
echo "==> 构建完成"
echo "    镜像: $IMG"
echo "    备份: $DATED"
