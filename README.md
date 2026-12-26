# TWRP 设备树：REDMAGIC 12 Pro+（NX819J，art 平台）

适用设备：

- 红魔 12 Pro+ / REDMAGIC 12 Pro+（NX819J）

平台：高通骁龙 SM8975（`ro.board.platform=art`），Android 17（API 37），A/B 动态分区。
本机**没有 recovery 分区**，Recovery 位于 `vendor_boot`（boot header v4）的
`RECOVERY` 类型 vendor ramdisk fragment 中。

本设备树由红魔 11 Pro（NX809J，sm8850/canoe）设备树适配而来，复用同一套 TWRP
补丁与主题，硬件相关配置、vendor 预编译文件、vendor_boot 组装方式均按 NX819J
Android 17 原厂固件重新提取/修改。

## 构建

### 本地构建

把本仓库放到 TWRP 源码树的 `device/nubia/NX819J`，把 `build_twrp.sh` 复制到源码树
根目录运行。脚本会幂等地打完全部补丁（与 NX809J 相同），执行
`mka vendorbootimage` 编译 TWRP recovery ramdisk fragment，最后调用
`tools/repack_vendor_boot.py` 将 stock vendor_boot 组件与本机 recovery fragment
组装成完整 `vendor_boot.img`：

```shell
# 本机已验证的构建命令（clang 20 在本树有优化器崩溃，必须用 clang-r536225）
JOBS=10 LLVM_PREBUILTS_VERSION=clang-r536225 LLVM_RELEASE_VERSION=19 \
    TW_SKIP_RELINK_MKA=1 ./build_twrp.sh
./build_twrp.sh          # 增量构建（默认 -j10，JOBS=16 可改并行度）
./build_twrp.sh --sync   # 先 repo sync + 拉设备树最新代码再构建
./build_twrp.sh --clean  # 清 out 全量构建
```

`TW_SKIP_RELINK_MKA=1` 可跳过 5.5 步之前的第二次 `mka vendorbootimage`
（脚本仍会在同步 `libminuitwrp.so` 后重新打包 fragment 与 `vendor_boot.img`），
构建时间约 3～4 分钟。

产物：

- `out/target/product/NX819J/vendor_boot.img`，并备份为
  `TWRP-3.7.1-17-NX819J-<日期>.img`（fastboot / dd 线刷用）
- `TWRP-3.7.1-17-NX819J-<日期>-recovery.zip`（TWRP 里直接卡刷用；同时保留一份
  `TWRP-3.7.1-17-NX819J-recovery.zip` 指向最新一次构建）

卡刷包由 `tools/make_recovery_zip.py` 生成：从刚构建的 `vendor_boot.img` 提取
recovery fragment，连同静态更新器 `vendorboot_update/`（编译为
`nx819j-vendorboot-update`，随 recovery 一起打包）和 `recovery.meta`（SHA-256、
版本、AVB fingerprint）一起压缩；可用时自动用 AOSP testkey 经 signapk 做整包签名，
以兼容 TWRP 的「Zip 签名校验」开关。

### vendor_boot 组装方式

`prebuilt/vendor_boot/` 保存了从本机 stock `vendor_boot`（当前槽位 `_b`）原样提取的
组件，`tools/repack_vendor_boot.py` 会校验其 SHA-256 后重新打包：

| 组件 | 用途 |
| --- | --- |
| `platform-4k.lz4` | stock 4K 内核模块 + `first_stage_ramdisk/fstab.qcom`（主 vendor ramdisk） |
| `ramdisk-16k.lz4` | stock 16K 页内核模块 fragment（`board_id`/name 为 `16K`） |
| `dtb/00_dtb.dtb` | stock vendor_boot DTB |
| `bootconfig` | stock bootconfig |
| TWRP recovery fragment | 由 `mka vendorbootimage` 生成的 `recovery.cpio.lz4` |

最终镜像保持 stock 的 header v4 布局、cmdline、地址、平台/16K fragment 完全不变，
仅替换 `RECOVERY` fragment。由于没有厂商签名私钥，末尾追加的是与 twrp-16 构建系统
对 recovery.img 默认行为一致的**无签名 AVB hash footer（Algorithm: NONE）**。

### GitHub Actions（CI）

推送即触发构建。产物命名规则：

- 镜像 / Release 标题：`TWRP-3.7.1-16-REDMAGIC-NX819J-g<设备树提交短哈希7位>`
- 线刷镜像：`...-vendor_boot.img`；卡刷包：`...-recovery.zip`（卡刷包在 TWRP 中安装）
- Tag：`<日期>-g<短哈希>-<run_id>`
- 每个产物附带 `.sha256`；构建任务只有只读权限，独立 Release 任务核验摘要后才发布

## 刷入

**必须已解锁 bootloader**，锁状态无法刷入未签名镜像。

### 方式一：TWRP 里直接卡刷（推荐）

把 `TWRP-3.7.1-17-NX819J-<日期>-recovery.zip`（可选同时放同名 `.sha256`）复制到手机
存储，在 TWRP 的「安装 (Install)」页选择该 zip 刷入即可，无需电脑：

1. 安装页选中卡刷包并滑动确认；
2. 更新器会校验设备和 `recovery.cpio.lz4` 的 SHA-256，解析当前槽位
   `vendor_boot`，只替换其中的 `recovery` 片段（platform/16K ramdisk、DTB、
   bootconfig、头部布局保持不变），并重建无签名 AVB hash footer；
3. 写入前自动备份当前 `vendor_boot` 到
   `/sdcard/TWRP/Backups/vendor_boot/vendor_boot<槽位>-<SHA256>.img`（需要先在 TWRP
   中解锁/挂载 Data 分区，且内部存储至少留出 112 MiB）；
4. 写入只针对**当前启动槽位**（`ro.boot.slot_suffix`），写入后回读逐字节校验，
   失败会自动写回原镜像；
5. 提示完成后重启到 Recovery 即可使用新版 TWRP。

卡刷包里的 `update-binary` 为标准 shell 脚本，AERA 风格的静态更新器
`nx819j-vendorboot-update` 也随 recovery 一起提供（可在 TWRP 终端手动执行
`--verify` / `--dry-run`）。升级失败时可用备份恢复：

```shell
fastboot flash vendor_boot_a /path/to/vendor_boot_a-<旧SHA256>.img
fastboot flash vendor_boot_b /path/to/vendor_boot_b-<旧SHA256>.img
```

### 方式二：fastboot 线刷

先备份当前槽位的 `vendor_boot`：

```shell
fastboot flash vendor_boot_a vendor_boot.img   # 若当前在 a 槽
fastboot flash vendor_boot_b vendor_boot.img   # 若当前在 b 槽
```

确认当前槽位：`adb shell getprop ro.boot.slot_suffix`。
刷机后若卡开机，可刷回备份的 stock `vendor_boot` 镜像（或用 ZTE Toolbox 修复）。

## 适配要点（相对 NX809J）

- 平台：`PRODUCT_PLATFORM/TARGET_BOARD_PLATFORM := art`，`QCOM_BOARD_PLATFORMS += art`，
  GPU `qcom-adreno850`；boot header v4，`vendor_boot` 分区大小 100663296。
- 屏幕 1216x2688、120Hz、`panel0-backlight` 最大亮度 16383；CPU 温度节点使用
  `thermal_zone28`（`cpu-0-0`）。
- 触控仍为 Synaptics TCM（`zte_tpd.ko`），`syna_firmware.img` 等固件从 NX819J
  `/vendor/firmware` 提取（Android 17 版本）。
- 解码相关 vendor HAL/库（gatekeeper、onekeymint V5、secretkeeper、qseecomd、
  health、vibrator 及全部 `DT_NEEDED` 闭包）、TA 镜像（`firmware_mnt/image`）、
  VINTF manifest 均从 NX819J 原厂 Android 17 系统提取；因 TWRP twrp-16.0 基于
  Android 16（SDK 36），vendor compatibility matrix 的 `system-sdk` 降为 36，
  设备 manifest target-level/sepolicy 保持 202404/202504。
- `recovery.fstab`/`twrp.flags`：移除不存在的 `/recovery` 分区，metadata 使用
  ext4，vendor/system_dlkm 等使用 `avb=vbmeta`（与 stock fstab.qcom 一致）。
- OTA payload 验签公钥更新为 NX819J `releasekey.x509.pem` 对应公钥。
- 扩展页 ROM 下载移除了 NX809J/NX741J 机型预设，仅保留手动输入 HTTPS 直链；
  分区提取/OTA 增量刷入功能保留。

## 实机验证状态（testH15，2026-12-20）

已解锁 bootloader 并用 dd 刷入 `vendor_boot_b` 实机验证（回读 sha256 一致）：

- [x] 开机进入 TWRP、FBE 解密 data（`/sdcard` 显示真实目录）、ADB/MTP
- [x] 触摸：`twrp_touch_resume` 在 TWRP UI 启动后自动执行 `power_ctl 0→1` 复位触摸 IC，
      无需手动操作；带锁屏密码时在解密/图案页触摸同样可用；按键振动正常
- [x] 电源键/锁屏：60s 超时息屏、电源键手动熄屏/亮屏，亮屏保留锁屏并滑动解锁
- [x] Wi-Fi：按设备实际模块动态加载 `qca_cld3_*.ko`（本机 `fig_v2`），
      `wlan0`/`wpa_supplicant_recovery` 开机就绪，扫描/连接/配置保存正常
- [x] 电量：`TW_USE_LEGACY_BATTERY_SERVICES` 直接读 sysfs，状态栏电量恢复
- [x] Skyward「关于本机」：动态读取存储（1 TB）、处理器（第六代骁龙8超级至尊版）、
      RAM/分辨率、OS 版本（RedMagicOS 12.0.21）、Android 版本（17）、Recovery 版本
      （启动日志实测 `Skyward device info: OS='RedMagicOS 12.0.21' Android='17' patch='2026-11-01'`）
- [x] CPU 温度：运行时扫描 `/sys/class/thermal` 选择 `cpu-0-0`（thermal_zone50，约 45°C），
      不再固定使用 NX809J 的 thermal_zone28
- [x] 主题中心 / 启动图跟随 `/persist/TWRP/active_theme`；已移除会写满 `/persist`
      的 `twrp_persistlog` 调试服务（这是 WiFi 配置保存失败、启动图丢失的根因）
- [x] 触摸/锁屏/解密稳定性修复：blkid NULL 防护、CE 密钥校验、复用 ACTIVE dm 设备

最新测试镜像（本地输出目录，验证通过后保留）：

- `/media/ruoqing/External/TWRP/outputs/TWRP-3.7.1-17-NX819J-20261220-173251.img`
  sha256 `baf00ad515ca6171e583a86cb0f1d7027ac370acfbbd1f1d6ef3464a8b2b438d`

仍需按需实测/注意：

- 备份/还原全流程、OTG/大文件传输、sideload、OTA 增量刷入可继续实机验收。
- 崩溃处理器（`twrp_crash_handler`，写 `/tmp/twrp_crash.txt` 与 BACKTRACE）暂留用于
  监控一次偶发启动 SIGABRT，正式发布前移除。
- 刷入前仍需先备份原厂 `vendor_boot`；未解锁 bootloader 无法刷入未签名镜像。

## 补丁清单（build_twrp.sh 幂等应用，沿用 NX809J）

| # | 补丁 | 说明 |
|---|------|------|
| 1 | wpa_supplicant recovery 编译目标 | wpa_cli/wpa_supplicant 的 recovery 变体 |
| 2/3 | 触屏修复 | 放行 BTN_TOUCH 事件；高分屏坐标缩放 |
| 4 | 震动 | ZTE 马达 sysfs 路径 |
| 5 | Decrypt_DE 重试 | 3x2ms → 500x20ms，等 keymint/gatekeeper HAL 就绪 |
| 6 | WLAN 页布局 | 日志框下缘收紧，不盖按钮 |
| 7 | 默认时区 | Asia/Shanghai（Olson 名称） |
| 8 | 扩展页注入 | extension/ota_* 页面 |
| 9 | romdl 动作 | 下载进度实时输出 + 进度条 + 可取消 |
| 10 | 压缩包直刷 | 安装页按 magic 识别 zstd/7z 自动解压 |
| 11 | 动作线程忙碌变量 | WLAN 页按钮忙碌时隐藏，防重复点击 |
| 12 | Wi-Fi 记住密码 | 连接后持久化到 `/persist/twrp` |
| 13 | 刷机脚本环境修正 | update-binary 去 CRLF、补 shebang、注入 PATH/LD_LIBRARY_PATH |
| 14 | lz4/brotli recovery 变体 | external bp 补丁 |
| 15 | otarip/otaripstop 动作 | GUI 调 otaripper，可取消 |
| 18 | 设置开关右侧布局 | 列表支持 `icon placement="right"` |
| 19 | Skyward 功能搜索 | 顶部搜索框、双行结果列表、中英文关键词过滤 |
| 20 | 搜索结果副标题 | 列表支持可选 `subtitle`/`subfont` |
| 21 | Skyward 滑块填充 | `slidervalue` 支持可选 `foreground` 资源 |
| 22 | 关于本机系统信息 | 显示系统属性中的 OS 版本和 Android 版本 |
| 23 | 下载与 OTA 安全 | CA/主机名验证、临时文件、包外摘要或 payload 验签、写回读校验 |
| 24 | TrueType 字形边界 | 按实际字形边界分配文本位图并逐行裁剪 |
| 25 | 触摸控制器启动复位 | `twrp_touch_resume.sh` 等 `main2` 后写 `power_ctl 0→1` |
| 26 | 锁屏/息屏输入保护 | 保留 TWRP 超时锁屏；黑屏期间仅放行 `KEY_POWER` |
| 27 | 启动/解密加固 | blkid NULL 防护、CE 密钥校验、复用 ACTIVE userdata dm 设备 |
| 28 | Wi-Fi 修复 | 动态加载 `qca_cld3_*.ko`、提前创建 `/tmp/recovery`、配置保存到 `/persist/twrp` |
| 29 | Skyward 动态硬件信息 | 存储/处理器/RAM/分辨率/OS 版本/Android 版本/Recovery 版本动态读取 |
| 30 | 电量显示 | `TW_USE_LEGACY_BATTERY_SERVICES` 直接读 `/sys/class/power_supply/battery` |
| 31 | 版本号 | TWRP 主版本改为 `3.7.1_17`；移除写满 `/persist` 的 `twrp_persistlog` |
| 32 | 崩溃诊断（临时） | 输出 `/tmp/twrp_crash.txt`（含寄存器与 BACKTRACE） |
| 33 | Skyward WLAN 页面 | 开关卡片、已连接高亮卡片、附近网络列表（信号/频段/锁/详情）、添加网络、密码/详情页；重写 Wi-Fi GUI 后端与 `GUIWlanList`；刻晴主题使用同套页面（深紫/青色主题）；WLAN 刷新先发布启用状态、控件可见时自动加载扫描结果 |
| 34 | ROM 下载页 | Skyward 风格地址卡片、下载并安装入口、说明；`romdl.sh` 文件名清理 |
| 35 | USB OTG 外置存储 | `PartitionManager::Refresh_USB_Storage()` 扫描 `/sys/block` 中 xHCI USB 磁盘及其分区，动态注册为 `USB OTG` 存储（支持启动前/后插入与拔出），备份选择存储可识别 U 盘 |
| 36 | 隐藏列表滚动条 | 所有 Skyward/刻晴主题列表与日志框将 fastscroll 设为透明、`w=1`（保留触摸滚动） |

## 实现要点

- **FBE 解密**要求 persist 挂在 `/mnt/vendor/persist`（`on fs` 里完成），并同时
  挂一份到 `/persist`。
- **init_wlan.sh 直接挂分区，不用 `twrp mount` CLI**，避免 ORS 阶段管道丢失死锁。
- **DHCP 等 `wpa_state=COMPLETED` 后才启动**。
- **fstab 不使用不存在的 vbmeta_vendor**：NX819J 没有 vbmeta_vendor 分区，统一用
  `avb=vbmeta`。
- **恢复分区不存在**：所有备份/刷写入口基于 `vendor_boot`，不再包含 `/recovery`。
- **USB OTG 存储**：`twrp.flags` 不再写死 `/dev/block/sdg1`；由
  `partitions.hpp` / `partitionmanager.cpp` 中的 `Refresh_USB_Storage()` 在打开存储/挂载
  列表时扫描 `/sys/block` 里位于 `xhci-hcd` 路径下的 USB 磁盘，按分区动态创建
  `/usb-otg`（多分区为 `/usb-otg-N`）存储项并挂载（`auto` 检测 vfat/exfat，`utf8`）。
  主机模式由内核 UCSI/PMIC-GLINK 角色切换提供，`init.recovery.qcom.rc` 仍保留默认
  peripheral 以尽早提供 adb。
- **Skyward/刻晴主题无滚动条**：`<fastscroll>` 统一替换为透明且 `w="1"`，
  `linew/rectw/recth=0`；手指滑动仍可滚动列表。
- **下载器启用完整 TLS 验证**，默认拒绝 HTTP（调试可用
  `NXDL_ALLOW_INSECURE_HTTP=1`）。
- **WLAN 页面为 Skyward 风格**（`wlan` / `wlan_password` / `wlan_add_name` /
  `wlan_add_security` / `wlan_network`），由 `patches/gui_wlanlist.cpp` 与
  `patches/gui_wlan_actions.inc` 提供；AERA-Recovery 的 WPE WebKit 浏览器和移动数据
  因依赖 LVGL 插件宿主及一加 `/dev/mdmfeature` 接口未移植，浏览器的实用替代为
  ROM 下载页（`nxdl`）。
- **Disable AVB2.0**（高级页，上游 TWRP 自带）：置位 vbmeta_a/vbmeta_b 镜像第 123
  字节 flags 的 verity 位，等效 `fastboot --disable-verity`。
- p7zip 编译：`patches/p7zip_Android.bp` 加 `-Wno-non-virtual-dtor` 绕过 `-Werror`。
