# NX819J 移植工作记录（工作文档）

最后更新：2026-12-26（WLAN 列表自动加载、刻晴 WLAN 页面、隐藏滚动条、USB OTG 存储；已推送分支 `nx819j`）

目标：把 NX809J（红魔 11 Pro+，sm8850/canoe，Android 16）的 TWRP 设备树移植到
NX819J（红魔 12 Pro+，SM8975/`ro.board.platform=art`，Android 17/API 37，A/B 动态分区，
无 recovery 分区）。Recovery 位于 stock `vendor_boot`（boot header v4）的
`RECOVERY` vendor ramdisk fragment，产物是完整 `vendor_boot.img`。

---

## 0. 当前状态摘要（2026-12-20，testH15）

### 最新产物

- 镜像：`/media/ruoqing/External/TWRP/outputs/TWRP-3.7.1-17-NX819J-20261220-173251.img`
  - sha256：`baf00ad515ca6171e583a86cb0f1d7027ac370acfbbd1f1d6ef3464a8b2b438d`
  - 大小：100,663,296 字节（96 MiB）；TWRP 内部版本 `3.7.1_17`
- recovery fragment：74,065,393 字节，lz4 legacy，
  sha256 `c08c8d593631b1aa9070d92263bd30f1074bfc448985c412c16f6d4f8e8e034c`
- 本地构建命令（已验证）：
  ```shell
  cd /home/ruoqing/twrp_build
  JOBS=10 LLVM_PREBUILTS_VERSION=clang-r536225 LLVM_RELEASE_VERSION=19 \
      TW_SKIP_RELINK_MKA=1 ./build_twrp.sh
  ```
- 刷入方式：`adb push` 到 `/tmp/vb.img` 后 `dd` 写入
  `/dev/block/bootdevice/by-name/vendor_boot_b`（当前槽位 `_b`，bootloader 已解锁），
  回读 sha256 与镜像一致。

### 已完成并实机验证

- [x] 开机进入 TWRP，FBE/data 解密正常，`/sdcard` 为真实目录，ADB/MTP 可用
- [x] 触摸自动恢复（`twrp_touch_resume` 复位触摸 IC）、按键振动 80ms
- [x] 息屏/锁屏：保留 TWRP 超时锁屏（60s），电源键手动息屏/亮屏，亮屏后滑动解锁
- [x] Wi-Fi：动态加载 `qca_cld3_fig_v2.ko`，开机自动出现 `wlan0` 并启动
      `wpa_supplicant_recovery`，扫描正常；配置保存到 `/persist/twrp` 正常
- [x] 电量：`TW_USE_LEGACY_BATTERY_SERVICES` 直接读 sysfs，状态栏电量恢复
- [x] Skyward「关于本机」：存储 `1 TB`、处理器 `第六代骁龙8超级至尊版`、
      RAM `16.0 GB`、分辨率 `1216 × 2688`、OS `RedMagicOS 12.0.21`、
      Android `17`、安全补丁 `2026-11-01`、Recovery 版本 `3.7.1_17-...` 均动态读取
      （启动日志实测 `Skyward device info: OS='RedMagicOS 12.0.21' Android='17' patch='2026-11-01'`）
- [x] CPU 温度：运行时扫描 `/sys/class/thermal` 选择 `cpu-0-0`（当前 `thermal_zone50`，
      约 45°C）；不再固定使用 NX809J 的 `thermal_zone28`（本机为 bcl-lvl1=0）
- [x] 启动图：`/persist/TWRP/active_theme` 写入正常，splash 按主题选择
      （skyward → `splash_skyward.xml`）
- [x] 根因修复：移除写满 `/persist`（24MB）的 `twrp_persistlog` 调试服务
      （释放 20MB，解决 WiFi 配置保存失败与 active_theme 0 字节问题）
- [x] 稳定性修复：blkid NULL 防护、CE 密钥校验、复用 ACTIVE userdata dm 设备

### 待办 / 发布前清理

- [ ] `twrp_crash_handler`（`/tmp/twrp_crash.txt` + BACKTRACE）目前保留用于监控
      testH10 出现过的一次启动 SIGABRT；确认不复现后移除
- [ ] 按需验收：备份/还原完整流程、OTG、sideload、OTA 增量刷入、WiFi 实际传输
- [ ] 恢复原厂：`fastboot flash vendor_boot_b /media/ruoqing/External/TWRP/backups/vendor_boot_b.img`
- [x] 设备树修改整理并推送到新分支 `nx819j-android17`

---


## 1. 目录与文件位置

| 路径 | 说明 |
| --- | --- |
| `/media/ruoqing/External/TWRP/NX809J/` | **设备树仓库**（从 `ruoqing501/NX809J` 克隆后改为 NX819J；整理后推送分支 `nx819j-android17`） |
| `/home/ruoqing/twrp_build/` | TWRP 源码树 + 构建环境（约 115 GB 已用，`out/` 5 GB） |
| `/home/ruoqing/twrp_build/device/nubia/NX819J/` | 设备树的 rsync 副本（不含 `.git`），构建时用的是这份 |
| `/home/ruoqing/twrp_build/build_twrp.sh` | `NX819J/build_twrp.sh` 的副本 |
| `/home/ruoqing/twrp_build/build.log` | 本次构建日志 |
| `/media/ruoqing/External/TWRP/work/` | 从 NX819J stock 固件提取的中间产物（`stock/root/`、依赖闭包 txt、`extra.tar`、`fw.tar` 等） |
| `/media/ruoqing/External/TWRP/NX809J/prebuilt/vendor_boot/` | stock vendor_boot 的原始组件（`platform-4k.lz4`、`ramdisk-16k.lz4`、`dtb/`、`bootconfig`），供 repack 脚本校验后复用 |

改完设备树后记得同步到构建目录：

```shell
rsync -a --delete --exclude='.git' /media/ruoqing/External/TWRP/NX809J/ \
  /home/ruoqing/twrp_build/device/nubia/NX819J/
cp /media/ruoqing/External/TWRP/NX809J/build_twrp.sh /home/ruoqing/twrp_build/build_twrp.sh
```

## 2. 早期移植进度记录（截至 2026-12-19 23:30；最新状态见 §0 / §9）

- [x] 设备树改名/适配：`twrp_NX819J.mk`、`libinit/libinit_NX819J.cpp`、`BoardConfig.mk`、`Android*.mk`、`device.mk`、`system.prop`
- [x] 从 NX819J stock 重新提取 vendor 文件、firmware、VINTF manifest、init rc、`recovery.fstab`、`twrp.flags`、touch 固件
- [x] `tools/repack_vendor_boot.py`：用 stock 组件 + 新 recovery fragment 组装 vendor_boot.img（已用 stock fragment 验证可逐字节还原 stock 镜像）
- [x] OTA 公钥换为 NX819J 官方 releasekey（`recovery/root/twres/ota_payload_pubkey.pem`）
- [x] 主题生成脚本适配（路径 `sm88XX`→`NX819J`，移除已不存在的 NX809J/NX741J ROM 下载页）
- [x] `README.md`、`docs/ota_incremental_flash.md`、`.github/workflows/build.yml` 更新为 NX819J / vendor_boot 流程
- [x] 新增 `patches/twrp-pins.xml`，并在 `build_twrp.sh --sync` 第 [1/5] 步和 CI 中复制到 `.repo/local_manifests/`
- [x] TWRP 源码树同步完成（395 个项目），修补了两处 `build_twrp.sh` 补丁锚点后补丁阶段全部通过
- [x] 修复 ckati 报错：`external/magisk-prebuilt` 回退到 a1bc475（见 §3.3）
- [x] **首次完整编译成功**（2026-12-20 01:06，环境：`JOBS=10 LLVM_PREBUILTS_VERSION=clang-r536225 LLVM_RELEASE_VERSION=19`）
- [x] 产出并检查 `out/target/product/NX819J/vendor_boot.img` 及备份 `TWRP-3.7.1-16-NX819J-20261220-010653.img`
      - 大小 100663296 字节（96 MiB 整），sha256 `876fb4f29bf343372e8372764ac7d69fcce4893f6bf84099a53eaa7123dc72e2`
      - recovery fragment 65,605,221 字节（zstd），AVB footer Algorithm: NONE，Original image size 91,217,920
      - 已复制到 `/media/ruoqing/External/TWRP/outputs/`
- [x] 刷机实测：最初在 locked bootloader 下失败（绿色 verified boot 的 vbmeta_b hash
      descriptor 覆盖 vendor_boot，修改后校验失败，已用原厂备份恢复）；解锁 bootloader
      后从 testH4 起均可正常刷入并进入 TWRP，详细结果见 §6～§9。
- [x] 设备树改动整理并推送到 GitHub 新分支 `nx819j-android17`（2026-12-20）

## 3. 关键决策与踩过的坑

### 3.1 twrp-16.0 分支在 2026-08-23 之后发生了变化（必须 pin）

TWRP-Test 的 `twrp-16.0` fork 在 2026-08-23 提交 `9f11eef7ee "recovery: Rename minuitwrp
to twrpminui"`，随后又删除了 classic UI（`dbcad759`，10-29）。而本设备树的
`build_twrp.sh` 里大量补丁锚点针对的是 **classic UI**（`minuitwrp/events.cpp`、
`gui/action.cpp`、`installapp` 页面等）。

处理：`patches/twrp-pins.xml` 把所有 TWRP-Test fork 固定到该重命名之前/同一时期的提交：

- `bootable/recovery` → `3f10cca4`（2026-08-21，classic UI）
- `external/magisk-prebuilt` → `a1bc475`（见 §3.3）
- 其余 30+ 个 `twrp-16.0` fork 固定在 2026-08-21～23 之间的对应提交

`build_twrp.sh --sync` 和 CI workflow 都会把该 xml 拷入 `.repo/local_manifests/`，
用 `<remove-project>` + 固定 `revision` 覆盖原 manifest。

已把源码树里分歧的 8 个项目手动 checkout 到 pin 的提交（其余与 pin 一致）。

### 3.2 补丁锚点修正

- `romdlstop wlancheck register` / `themectl register` 两处锚点依赖旧分支的
  `reinjecttwrp` 等 registration，当前 pinned 源码中对应的是 `reflashtwrp`，已改锚点。
- `make_skyward_theme.py` 引用了 stock 主题里不存在的 `romdl_nx809j`/`romdl_nx741j`
  页面，已从生成脚本移除。

### 3.3 magisk-prebuilt 版本必须匹配 bootable/recovery

pinned `bootable/recovery`（3f10cca4，08-21）的 `prebuilt/Android.mk` 要求
`external/magisk-prebuilt/Android.mk` 存在；而 `external/magisk-prebuilt` 在
`0fc7153`（08-23，"sync Magisk v30.7 components"）把 `Android.mk` 改成了
`Android.bp`。因此 pin 到 `a1bc475a67dcd34a73d23eeb1c46f84f8a1236a5`。
（第一次构建 ckati 就死在这里："Magisk prebuilt tools not found!"）

### 3.4 同步时 `platform/system/apex` 被 googlesource 429 限流

repo sync 一直重试该小项目。已手动 `git clone` 到 `/home/ruoqing/twrp_build/system/apex`
（当前 HEAD `9921a73`，googlesource `platform/system/apex`）。注意它不在 repo 项目管理中，
之后 `--sync` 可能会重新拉取/覆盖，如遇同样 429 可再手动处理。

### 3.5 vendor_boot 组装方式（无签名）

`tools/repack_vendor_boot.py` 保持 stock header v4 布局、cmdline、地址、
`platform-4k.lz4` 与 `16K` fragment 完全不变，只替换 `RECOVERY` fragment，
末尾追加无签名 AVB hash footer（`Algorithm: NONE`，与 twrp-16 对 recovery.img 的默认
行为一致）。`prebuilt/vendor_boot/` 的各组件在打包前会校验 SHA-256。
用 stock recovery fragment 测试过，输出与 stock `vendor_boot_b` 逐字节一致。

### 3.6 clang-r547379 在本编译崩溃 → 改用 clang-r536225

首次编译到 94%（23426/24903）时失败：默认 clang `clang-r547379`（clang 20.0.0）
在 `loop-unroll-full` 优化 pass 里崩溃（segfault/堆损坏 `free(): invalid pointer`；
偶发不崩但卡死）。实测可复现于 `external/lz4/programs/bench.c`、`lorem.c`、
`lz4cli.c`（host 版 lz4）、`external/mksh/src/edit.c`（recovery）、
`system/core/mkbootfs/mkbootfs.cpp`（挂起）。`-O0` 可绕过单个文件，但会不断冒新文件。
用源码树里自带的 `clang-r536225`（clang 19.0.1，`prebuilts/clang/host/linux-x86/`
下已有）重放这几条失败命令均一次通过。

处理：利用 Soong 原生环境变量覆盖（`build/soong/cc/config/global.go` 的
`LLVM_PREBUILTS_VERSION` 和 `LLVM_RELEASE_VERSION`；必须同时设后者为 `19`，
否则 soong 仍会去找 `lib/clang/20/lib/linux/libclang_rt.builtins-*.a` 而报
"ninja: ... needed by ... failed"），不改设备树：

```shell
cd /home/ruoqing/twrp_build
JOBS=10 LLVM_PREBUILTS_VERSION=clang-r536225 LLVM_RELEASE_VERSION=19 \
  ./build_twrp.sh > build.log 2>&1
```

切换编译器后 ninja 会重编全部对象（约 2.5 万步）。另外 r536225 是 clang 19，其
compiler-rt builtins（`sme-abi-init.c`）引用 `__getauxval`，而本树 bionic（2025-11
的 TWRP fork）只导出 `getauxval`，链接 `init_first_stage` 等静态程序会报
`undefined symbol: __getauxval`。已在 `build_twrp.sh` 补丁段加入
"bionic __getauxval alias"（`bionic/libc/bionic/getauxval.cpp` 增加别名）和
"bionic __getauxval map entry"（`bionic/libc/libc.map.txt` 导出）两个幂等补丁。

CI（GitHub Actions）上若默认 r547379 能过就不用改；若同样崩溃，给 CI 构建步骤加
同样的环境变量即可（bionic 补丁无害，留着即可）。
（23:58 之前的失败尝试只编到 94%，已是增量可覆盖。）

### 3.7 recovery ramdisk 必须用 zstd 压缩（lz4 超出 vendor_boot 分区）

编译到 99%（13932/13934）时最后的 `vendor_boot.img` 打包失败：
`error: vendor_boot.img too large (117108736 > 100663296)`。
实测真机 `/dev/block/by-name/vendor_boot_{a,b}` = 100663296 字节（96 MiB），
BoardConfig 的分区大小是对的。TWRP recovery root 有 ~172 MB，
lz4 `-l -12` 压完 100,988,733 字节；加上 stock `platform-4k.lz4`(9.49 MB)、
`ramdisk-16k.lz4`(10.33 MB)、DTB(5.78 MB) 固定开销 25,611,712 字节，
最终可用余量要求 recovery fragment ≤ 74,986,048 字节。
gzip -9 只有 93.4 MB 仍不够；xz 能到 57 MB，但原厂内核
（6.18.21-android17-4k）`CONFIG_RD_XZ` 未开，`CONFIG_RD_ZSTD=y` 已开。

处理：改用 zstd（`--ultra -22 --zstd=wlog=24 -T0`，实测 65,681,446 字节，
留给最终镜像 ~9 MB 余量；wlog=24 → 16 MiB 窗口，内核解压内存可控）。
改动：
- `BoardConfig.mk`：`BOARD_RAMDISK_USE_LZ4` → `BOARD_RAMDISK_USE_ZSTD := true`
- `build_twrp.sh` 补丁 "ramdisk zstd compression support"：给
  `build/make/core/Makefile` 的 `COMPRESSION_COMMAND` 增加 zstd 分支（调用
  `$(HOST_OUT_EXECUTABLES)/zstd`，`RAMDISK_EXT := .zst`）
- `tools/repack_vendor_boot.py`：`check_recovery_fragment` 接受 zstd 魔数
  `28 b5 2f fd`（兼容 lz4 legacy）
- 主题 zip 里与 `/twres` 重复的字体/图片（约 20+ MB）是另一条可压缩空间，
  若以后还想回 lz4 可以去掉重复资源 + 让 TWRP 图片资源回退 /twres。

### 3.8 其它注意

- 设备树仓库在 exFAT 移动硬盘上（`/media/ruoqing/External`），权限位均为 755；
  提交前留意 `git status` 里大量 `recovery/root` 文件的 mode 变化。
- 系统盘剩 ~72 GB（`/` 已用 115 GB / 196 GB），构建 `out/` 会继续增长，注意空间。
- 之前的会话没有单独写工作文档，本文件是 2026-12-19 23:30 补写的。

## 4. 重新构建 / 排错

```shell
cd /home/ruoqing/twrp_build
JOBS=10 LLVM_PREBUILTS_VERSION=clang-r536225 LLVM_RELEASE_VERSION=19 \
  ./build_twrp.sh > build.log 2>&1      # 增量；--clean 全量；--sync 先同步
tail -f build.log
```

- 产物：`out/target/product/NX819J/vendor_boot.img`，并复制为
  `out/target/product/NX819J/TWRP-3.7.1-16-NX819J-<日期-时间>.img`
- 首次编译若在 `--sync` 后重新拉源码，务必确认 `.repo/local_manifests/twrp-pins.xml`
  存在，且 `git -C bootable/recovery log -1` 是 `3f10cca4`。

## 5. 下一步

1. 等当前编译结束，处理编译/链接错误（重点关注：recovery binary 链接是否缺少
   vendor/ndk 库、init rc、VINTF、主题打包）。
2. 检查生成的 `vendor_boot.img`（header、fragment、AVB footer），并确认与 stock 差异仅
   `RECOVERY` fragment。
3. 用户刷入真机验证（`fastboot flash vendor_boot ...` 或对应槽位），反馈 logcat/dmesg。
4. 验证通过后提交设备树并推送，触发 GitHub Actions 出包。


---

## 6. 2026-12-20 03:56 更新：testH4 实机验证通过（进入主界面 + 解密 data）

> 说明：§3.7 里关于 zstd 的方案已回退为 LZ4（stock bootloader 拒绝 zstd recovery fragment），
> 最终做法见本节。此前 testA~testG 的失败原因也在本节给出结论。

### 最终产物

- 镜像：`/media/ruoqing/External/TWRP/outputs/TWRP-3.7.1-16-NX819J-20261220-035603.img`
  （即 `/home/ruoqing/twrp_build/out/target/product/NX819J/vendor_boot.img`，已 dd 刷入 `vendor_boot_b`）
- SHA-256：`241e29a9622d0c86ea9fc6269628ffc4796f34d94227210c229331516be45df6`
- recovery fragment：74,097,256 字节（预算 74,986,048，余量 888,792）
- `.sha256` 同目录。

### testH4 实机结果

- 正常进入 TWRP 主界面（recovery.log：`Switching packages (TWRP)` → `Set page: 'main2'`）。
- 元数据加密解密成功：
  `Successfully decrypted metadata encrypted data partition with new block device: '/dev/block/mapper/userdata'`
- 用户 0 FBE 解密成功：`User 0 Decrypted Successfully!` / `Data successfully decrypted`，
  `Backup folder set to '/data/media/0/TWRP/BACKUPS/912627210365'`，MTP storage 已添加。
- 系统稳定运行（>100s 未自动重启；testG 的 ~17s 重启循环消失）。
- 设备当时停在 TWRP 主界面，`init.svc.prepdecrypt.vendor=stopped`、`vendor.qseecomd`/`vendor.keymint`/
  `vendor.gatekeeper_default`/`keystore2` 均为 `running`。

### 根因与修复（按发现顺序）

1. **~17s 自动重启（testG）**：内核 `request_firmware` 失败循环（`ipa_fws.mdt`/`haptic_ram.bin`）等。
   - `init.recovery.qcom.rc` `on init` 增加
     `write /sys/module/firmware_class/parameters/path /firmware/image`
     （modem 分区挂载在 `/firmware`）。
   - `build_twrp.sh` 增加 AERA 同款 sepolicy 补丁：`access_vectors` 加 `firmware_load`，
     `kernel.te` 加 `allow kernel self:system firmware_load;`。
   - 修复后 IPA 初始化成功，固件加载报错循环消失。

2. **keystore2 崩溃：`unexpected hal_version Some(500)`**：
   - stock Android 17 的 qti-keymint-hal 上报 KeyMint v5（hal_version=500），本树 Android 16
     keystore2 只认到 v4。
   - `build_twrp.sh` 补丁 `system/security/keystore2/src/globals.rs`：
     `Some(400) | Some(300) | Some(200)` → `Some(500) | Some(400) | Some(300) | Some(200)`。
   - 增量构建时 `bootable/recovery/prebuilt/Android.mk` 的 `relink_binaries` 不会因为
     `out/system/bin/keystore2` 更新而重跑，导致 recovery/root 里残留旧 keystore2；已在
     `build_twrp.sh` [5.5/5] 步骤手动 `cp` 同步 `system/bin/keystore2`，并无条件重新
     `mkbootfs + lz4` 打包 recovery fragment。

3. **KeyMint/Gatekeeper/keystore2 启动时序与属性**：
   - KeyMint 必须在 stock 属性（版本/补丁/SDK/codename 等）就绪后启动，否则用 TWRP 占位值初始化。
   - `onekeymint` rc 中 `vendor.keymint` 改为 `disabled`（去掉 `on init start`），
     `gatekeeper_default` 不再在 early-init 启动；`keystore2.rc` 去掉 `on late-init` 并加 `disabled`。
   - `prepdecrypt.sh` 在改完属性后依次 `setprop ctl.start vendor.keymint`、
     `vendor.gatekeeper_default`，等 keymint 运行后再 `ctl.start keystore2`，最后才
     `crypto.ready=1`。
   - `prepdecrypt.sh` 同步从 stock system/vendor `build.prop` 读取并 resetprop：
     release / 安全补丁 / vendor 安全补丁（原有逻辑）+ 新增
     `ro.build.version.sdk`、`ro.build.version.codename`、`ro.product.first_api_level`、
     `ro.board.first_api_level`、`ro.board.api_level`、`ro.vendor.api_level`。
     实测 KeyMint env：`os_version=170000, os_patchlevel=202611, vendor_patchlevel=20261101`。
   - 去掉无用的 hlosminkdaemon/`vendor.minkdaemon` 和 `vendor.keymint-strongbox` 动作
     （OneKeyMint 不需要 Mink daemon 就能注册 HAL；之前是误判）。

4. **`start prepdecrypt.vendor` 开机偶尔“静默不启动”**：
   - 原因：TWRP 在启动中会临时挂载 stock vendor 覆盖 `/vendor`，此时
     `/vendor/bin/prepdecrypt.sh` 不存在（ENOENT）；`do_start()` 里
     `ErrorIgnoreEnoent` 在 INFO 日志级别会吞掉 ENOENT 错误，所以看起来“命令没执行”。
   - 修复：把 prepdecrypt 脚本同时放到 **`/system/bin/prepdecrypt.sh`**，
     `prepdecrypt.rc` 指向 `/system/bin/prepdecrypt.sh`；另外 `twrp_persistlog.sh` 增加
     `ro.crypto.state=encrypted` 后 2s 的 `ctl.start prepdecrypt.vendor` 兜底。

5. **元数据密钥解密失败：KeyMint `DeviceBegin failed: -33 (INVALID_KEY_BLOB)`**：
   - KeyMint v5 keyblob 的 KEK 派生需要从 RPMB 读取 secure deletion slot；
     qseecomd 原来在 `on init`（约 2.95s）启动，早于本设备 `on fs` 里创建的
     `/dev/block/bootdevice` 符号链接，`librpmb` 启动时输出
     `Error finding /dev/block/bootdevice (error no: 2)`，后续读 RPMB 报
     `rpmb read operation on invalid RPMB device!!`，TA 拿不到 slot secret → 返回 -33。
   - 修复：`qseecomd.rc` 去掉 `on init start vendor.qseecomd`；
     `init.recovery.qcom.rc` 的 `on fs` 在创建 bootdevice 符号链接后执行
     `wait /dev/ufs-bsg0 2` + `start vendor.qseecomd`。
   - 修复后 RPMB CMD 258/259 全部 `status:0`，metadata key 解密成功。

6. **Android 17 vendor HAL 的 libc++ 兼容**：
   - 仍保留 build 阶段用 stock Android 17 `libc++.so`
     （`recovery/root/vendor/lib64/libc++.so`）替换 recovery/root `system/lib64/libc++.so`
    （修复 `_ZNSt3__113__hash_memoryEPKvm` 缺失）。

7. **其它已生效的改动**：VINTF `manifest_art.xml` + manifest fragments、`ro.boot.product.vendor.sku=art`、
   去掉 `/odm/*` 循环符号链接、主题 zip 去重 + TWRP C++ 回退 `/twres/images` 与 zip 根目录语言 XML、
   LZ4 legacy fragment 压缩。

### 仍保留的调试项 / 待办

- `twrp_persistlog` 调试服务仍在（把 dmesg/logcat/recovery.log 写到 `/persist/twrplogs/`，
  每 0.5s sync）；发布前应移除该服务和脚本，并清理设备上的 `/persist/twrplogs/`。
- `out/target/product/NX819J/recovery/root/vendor/etc/init/hlosminkdaemon.rc` 因增量构建
  的 `cp -rf` 不会删旧文件，可能仍残留在 out（repo 已删除；无害，不再被启动）。
- 需要用户实测确认的功能：触摸/显示交互、备份/还原读写（/data 已解密）、WiFi、
  MTP 实际传输、指纹/音频/振动等。
- 若需恢复 stock：`fastboot flash vendor_boot_b /media/ruoqing/External/TWRP/backups/vendor_boot_b.img`。
- 验证通过后：提交设备树、推送触发 CI、清理调试日志服务。

---

## 7. 2026-12-20 04:17 更新：testH5（修复“触屏振动刚才可以现在不行”）

### 现象与根因

- testH4 进入主界面后约 60 秒，用户反馈触摸/振动像“失效”：实际是 TWRP 默认
  `tw_screen_timeout_secs=60` 触发息屏流程——`blankTimer` 把背光从 3000 先降到 5 再降到 0，
  并切换到 `lock` 锁屏 overlay（滑动解锁）。锁屏 overlay 会吞掉主界面按钮事件，
  同时背光为 0 时触摸看起来完全无响应。
- 之前加的 `TW_NO_SCREEN_BLANK := true` 只跳过 `gr_fb_blank()`，并不会禁用 `blankTimer`
  的变暗/灭背光/锁屏逻辑；必须用 `TW_NO_SCREEN_TIMEOUT := true` 才会在 `data.cpp`
  把 `tw_screen_timeout_secs` 置 0，recovery 日志出现
  `Skipping screen timeout: TW_NO_SCREEN_TIMEOUT is set`。
- 振动本身正常：`minuitwrp/events.cpp` 写的是补丁后的
  `/sys/class/leds/zte_vibrator/duration_aw` + `activate_aw`，按键默认 80ms；
  只是锁屏 overlay 状态下没有按钮触摸事件。

### 修改

- `BoardConfig.mk` 在 `TW_NO_SCREEN_BLANK := true` 后新增：
  `TW_NO_SCREEN_TIMEOUT := true`（屏幕常亮，不再变暗/灭屏/弹锁屏）。

### 最终产物（testH5）

- `/media/ruoqing/External/TWRP/outputs/TWRP-3.7.1-16-NX819J-20261220-040914.img`
  （sha256 `4e6e19b1eb23c691f37ffbbad223ae008fc82ac8408034b05702bde68ae88a58`）
- recovery fragment：74,095,699 字节（< 74,986,048 上限），lz4 legacy，
  sha256 `9be6ffb1a668399edb3996f92dddd05d40af91c49f145e986730804d8a85a030`。
- 镜像同样在 `/home/ruoqing/twrp_build/out/target/product/NX819J/` 下。

### testH5 实机结果

- 已用 dd 刷入 `vendor_boot_b` 并正常进入 TWRP 主界面，data 正常解密挂载；
  开机 7 分钟以上背光始终保持 3000，无 `Set_Brightness ... 0`，日志确认
  `Skipping screen timeout: TW_NO_SCREEN_TIMEOUT is set`，屏幕常亮。
- 用 evdev 注入合成触摸验证：
  - 点击主题 `main2` 的 Install 按钮（按 1080x1920 主题坐标缩放后屏幕中心约 284,765）
    成功切到 `install` 页面；
  - 按返回键（约 270,2598）成功回到 `main2`；
  - 按键时内核 `haptic_hv` 日志出现
    `ram_select_waveform ... duration = 80`、`aw8693x_play_go`，确认触摸与按键振动
    均正常工作。
- 注意：主题坐标按 `1080x1920 -> 1216x2688` 缩放（width 1.125926x, height 1.4x）。


---

## 8. 2026-12-20 05:11 更新：testH6 / testH7 / testH8（触摸失效、解密失败、电源键修复）

### 8.1 新的根因（testH5 之后暴露）

1. **电源键导致“锁屏假死”**：testH5 用 `TW_NO_SCREEN_TIMEOUT` 关掉了超时，但主题电源键
   仍调用 `blankTimer::toggleBlank()`。此时 `blank()` 被 `#ifndef TW_NO_SCREEN_TIMEOUT`
   编译成空操作，`state` 保持 `kOn`，却仍执行 `PageManager::ChangeOverlay("lock")`——背光
   保持 3000、屏幕看似正常，但 `lock` overlay 吞掉所有触摸；再次按电源键也进不了
   亮屏分支。表现为“触摸和振动有效一段时间后突然无效”。
   - testH7 曾把 `toggleBlank()` 改成空操作，修复了误锁屏，但导致电源键无法熄屏。

2. **TWRP 启动崩溃循环 → CE 密钥丢失 → `/sdcard` 文件名全为加密乱码**：
   - `TWPartition::Check_FS_Type()` (`partition.cpp:2197`) 在
     `blkid_new_probe_from_filename()` 返回 NULL 时仍调用 `blkid_do_fullprobe(pr)`，
     对 `/storage` 的挂载设备 `/data/media/0`（目录而非块设备）触发 SIGSEGV（fault 0x40，
     PC 在 libblkid，LR 在 `Check_FS_Type`）。
   - TWRP 进程每次重启都会重新走 `Setup_Data_Partition()`，而 `ro.crypto.fs_crypto_blkdev`
     仍为旧值，TWRP 误以为已经解密而跳过 `Decrypt_Data()`；新进程的
     `fscrypt_get_unlocked_users()` 映射为空，CE 密钥没有重新安装，导致 `/data/media/0`
     的目录名显示为无密钥 fscrypt 密文（base64 风格）。
   - 同时 `MetadataCrypt::create_crypto_blk_dev()` 在重走解密时会尝试再次
     `CreateDevice("userdata")`，但前一个进程创建的 `/dev/block/mapper/userdata` 仍为
     ACTIVE 状态，创建失败。

3. **触摸控制器启动后未向 evdev 派发报告**：
   - testH7 启动时 `syna_tcm_get_event_data` / `syna_tcm_v1_read_message` 能读到 IC 报告
     （kprobe 捕获 report code 0x11），但 `syna_dev_process_touch_report` /
     `syna_dev_report_input_events` / `syna_tcm_parse_touch_report` 从未被调用，evdev 无事件。
   - 手动写 `/sys/devices/platform/synaptics_tcm.0/sysfs/power_ctl`：
     `echo 0` → 等 0.3s → `echo 1`（触摸 IC 断电再上电）后，上述派发函数立即恢复调用，
     物理触摸、滑动和点击均正常，`haptic_hv` 输出 80ms 振动。

### 8.2 修改内容（build_twrp.sh 与设备树）

- **电源键真正的息屏/亮屏**（`build_twrp.sh` 的
  `NX819J lock overlay on power key` → `bootable/recovery/gui/blanktimer.cpp`）：
  - `TW_NO_SCREEN_TIMEOUT` 下自行实现 `toggleBlank()`：
    - 亮 → 灭：保存当前亮度（空则回退 `"3000"`），`state = kOff`，写亮度 0，
      压入 `lock` overlay；
    - 灭 → 亮：`state = kOn`，弹出 overlay（`ChangeOverlay("")`），恢复亮度并
      `gui_forceRender()`。
- **息屏时屏蔽触摸输入**（新增 `NX819J ignore input while screen off` →
  `bootable/recovery/gui/gui.cpp`）：`blankTimer.isScreenOff()` 时只放行
  `EV_KEY / KEY_POWER`，其余输入直接吞掉，防止黑屏下误触底层页面。
- **触摸 IC 启动自动断电重启**：
  - 新增 `recovery/root/system/bin/twrp_touch_resume.sh`：等待
    `/sys/devices/platform/synaptics_tcm.0/sysfs/power_ctl` 出现、等待
    `/tmp/recovery.log` 出现 `Set page: 'main2'` 后再等 0.5s，写 `0` → sleep 0.3 →
    `1` 完成触摸控制器复位。
  - `init.recovery.qcom.rc` 新增 oneshot 服务 `twrp_touch_resume`，在 `on boot` 启动。
- **修复 TWRP 重启崩溃**（`NX819J blkid null probe guard`）：
  `TWPartition::Check_FS_Type()` 在 `blkid_new_probe_from_filename()` 返回 NULL 时
  记录日志并直接返回。
- **修复重启后跳过解密**（`NX819J verify CE key before skipping decrypt`）：
  `Setup_Data_Partition()` 读取 `ro.crypto.fs_crypto_blkdev` 后，额外检查当前进程
  `fscrypt_get_unlocked_users()` 是否已包含 uid 0；没有则强制重新走 `Decrypt_Data()`。
  并在 `partition.cpp` 的 `TW_INCLUDE_CRYPTO` 块补 `#include "FsCrypt.h"`。
- **复用已存在的 userdata dm 设备**（`NX819J reuse active metadata dm device`，
  `system/vold/MetadataCrypt.cpp`）：`dm_state == ACTIVE` 时不再重新
  `CreateDevice`，直接 `WaitForDevice` 复用已有 `/dev/block/mapper/userdata`。
- 调试用崩溃处理器（`NX819J crash handler`）与 `twrp_persistlog` 仍保留，发布前移除。
- 构建脚本 5.5 步支持 `TW_SKIP_RELINK_MKA=1` 跳过冗余第二次 `mka`（产物 repack 不变，
  构建约 3 分钟）。

### 8.3 testH6 / testH7 中间结果

- **testH6**（`TWRP-3.7.1-16-NX819J-20261220-044515.img`，sha256
  `f6eedae7f9bb485b725a894ac40cd2068c1d839aea76bda5c3982914ebf94524`）：
  因上述重解密补丁使崩溃路径每次重启必现，暴露了 blkid NULL 崩溃循环；崩溃处理器
  捕获到 PC=libblkid / LR=`TWPartition::Check_FS_Type()`，据此定位根因。
- **testH7**（`TWRP-3.7.1-16-NX819J-20261220-045017.img`，sha256
  `718b261c24ceb3e4dd10859c396f83a90b1da1746f60ada20188a5ce8523ec1a`）：
  - 启动仅 1 次 TWRP，无 `/tmp/twrp_crash.txt`；
  - `/sdcard` 列表为真实目录（Alarms/Android/DCIM/...），data 解密正常；
  - 手动 `power_ctl 0→1` 后物理触摸和 80ms 振动恢复，按键可切页
    （settings/advanced/install）。

### 8.4 最终产物（testH8）

- `/media/ruoqing/External/TWRP/outputs/TWRP-3.7.1-16-NX819J-20261220-051134.img`
  （sha256 `263ceaca122209e74a4bd9a488cb91bc671c0eff68ae5e8c5688f13e5545f8cb`）
- recovery fragment：74,069,727 字节（< 74,986,048 上限），lz4 legacy，
  sha256 `268076cc3d3ced2366dcc57c3404b53c0009c37f2242e4a77eb66843b7be011c`。
- 已通过 adb push + dd 刷入 `vendor_boot_b`，回读 sha256 与镜像一致。

### 8.5 testH8 实机验证结果

- 启动无崩溃（无 `/tmp/twrp_crash.txt`），data 正常解密，`/sdcard` 为真实文件名；
  init 日志显示 `twrp_touch_resume` 服务运行约 15.6s 后以 status 0 退出（等到 main2
  后自动执行 `power_ctl 0→1`）。
- **触摸无需任何手动操作即可用**：脚本执行后物理点击可正常切换 TWRP 页面
  （install/main/settings/settings_language 等）；重启后自动恢复。
- **振动正常**：dmesg 中 `haptic_hv` 出现
  `ram_select_waveform ... duration = 63` 与 `aw8693x_play_go`。
- **电源键息屏/亮屏正常**：注入 `KEY_POWER`（pmic_pwrkey event1）后背光从 3000 → 0，
  再按一次恢复 0 → 3000；息屏状态下注入触摸事件不会切页、背光保持 0；亮屏后合成的
  Install 点击可正常从 main2 切到 install 页面，说明 overlay 已正确弹出且触摸工作正常。
- 屏幕常亮逻辑保留：日志有 `Skipping screen timeout: TW_NO_SCREEN_TIMEOUT is set`，
  长时间无操作不会自动变暗或弹出锁屏。


---

## 9. 2026-12-20 05:47 更新：testH9 / testH10 / testH11（锁屏、WiFi、关于本机、电量、启动图）

### 9.1 锁屏恢复

- 去掉 `TW_NO_SCREEN_TIMEOUT := true`，重新启用 TWRP 自带息屏/锁屏流程：
  60s 超时后先降到亮度 5，再亮度 0 并压入 `lock` overlay；按电源键亮屏后保留锁屏，
  滑动滑块解锁（`overlay` 动作弹出锁屏），电源键也可手动息屏/亮屏。
- 保留 `gui.cpp` 中 `blankTimer.isScreenOff()` 时只放行 `KEY_POWER` 的输入过滤，
  黑屏期间触摸不会误触底层页面。
- 实测（H11）：电源键注入后亮度 `3000 → 0`，再按一次 `0 → 3000`；滑动解锁日志出现
  `I:Set overlay: ''`，底层页面恢复交互；超时流程此前在 H10 日志中已见
  `Set_Brightness 5 → 0 → 3000` + `Set overlay: ''`。

### 9.2 WiFi 修复（功能失效 + 配置保存报错）

1. **WiFi 功能失效根因**：`init_wlan.sh` 加载的是 NX809J 的
   `qca_cld3_peach_v2.ko`，而 NX819J/art 实际模块是 `qca_cld3_fig_v2.ko`；
   insmod 失败后 `cnss-daemon` 校准完成后 QMI WLFW 断开，`wlan0` 永不出现。
   - 修复：改为动态加载 `"$MODDIR"/qca_cld3_*.ko`。
   - 同时把 `mkdir -p /tmp/recovery` 提前到模块加载之前（否则新增的 insmod 错误日志
     重定向因目录不存在会让整个 insmod 被跳过）。
   - H11 启动后 `wlan0` 自动出现、`wpa_supplicant_recovery` 正常运行，`wpa_cli scan`
     可扫到周围热点。

2. **WiFi 配置保存报错 / 启动图丢失 / 主题切换失败共同根因**：
   `/persist` 分区只有 24MB，调试服务 `twrp_persistlog` 持续写入
   `/persist/twrplogs/{dmesg,logcat,reclog}.txt` 占用 20MB，剩余仅 652K，
   任何写 `/persist` 的操作（保存 wpa_supplicant.conf、写入 active_theme）都会
   create 出 0 字节文件后 ENOSPC 失败。
   - 修复：移除 `twrp_persistlog` 服务与脚本（从 init.recovery.qcom.rc 和
     recovery/root 删除），清理 `/persist/twrplogs`。
   - 修复后 `/persist` 使用约 16%（可用 ~20MB），写入 `/persist/twrp/...` 成功；
     重新选择 skyward 主题时 `/persist/TWRP/active_theme` 正确写入 `skyward.zip`。

### 9.3 Skyward「关于本机」动态信息

- `tw_device_storage`：读取 `/sys/block/sda/size * 512`，按常见容量归档
  （本机 1,016,933,554,176 字节 → `1 TB`），失败回退 `statvfs("/data")`；
  主题中 512GB 两处硬编码改为 `%tw_device_storage%`。
- `tw_device_processor`：按 `/sys/devices/soc0/soc_id`（707）或
  `ro.board.platform=art` 识别为 `第六代骁龙8超级至尊版`
  （Snapdragon 8 Elite Extreme Gen 6 / SM8975），其他平台回退
  `ro.soc.model` / `ro.board.platform`。
- `tw_device_ram`：读取 `/proc/meminfo` MemTotal（~15.95GB → `16.0 GB`）。
- `tw_device_resolution`：读取 `/sys/class/drm/card0-DSI-1/modes` 首行
  （`1216x2688x60cmd` → `1216 × 2688`）。
- `tw_device_os_version`：在 `Process_Fstab` 挂载 `/vendor` 后（UI 启动前）调用
  `DataManager::Update_Skyward_OS_Version()` 解析 `/vendor/build.prop` 的
  `ro.build.display.id=RedMagicOS12.0.21`，格式化为 `RedMagicOS 12.0.21`；
  因变量在 `mConst`，通过 `DataManager` 成员方法直接更新。
- `tw_device_android`：动态读取 `ro.build.version.release`（当前 17；16 设备显示 16）。
- `tw_device_security_patch`：动态读取 `ro.vendor.build.security_patch`（当前 2026-11-01）。
- Skyward「全部参数与信息」页在「Recovery 版本」标签下补充 `%tw_version%` 数值；
  `TW_MAIN_VERSION_STR` 由 `3.7.1_16` 改为 `3.7.1_17`（日志/关于页均显示 3.7.1_17）。

### 9.4 电量显示

- 增加 `TW_USE_LEGACY_BATTERY_SERVICES := true`：recovery 中 health HAL 日志报
  `healthd : battery none`，`GetBatteryInfo()` 无法给出正常容量；
  改为直接读 `/sys/class/power_supply/battery/capacity`（当前 6%）与 `status`
  （`Charging`），`tw_battery` / `tw_battery_level` / `tw_battery_charging` 正常刷新，
  Skyward 状态栏电量图标/百分比恢复。

### 9.5 启动图

- `/persist/TWRP/active_theme` 因满盘写入为空，splash 选择器回退到
  `/twres/splash.xml`（官方 TWRP 启动图）；满盘修复后重新选择 skyward 主题，
  `active_theme=skyward.zip` 已保存，下次启动将选择 `/twres/splash_skyward.xml`。
- 另修复主题中心字符串键 `{@wlan=WLAN}` → `{@wlan_btn=WLAN}`（消除
  `E:String resource 'wlan' not found`），并将 `wlancheck` 改为在调用线程运行
  （消除 `E:Another threaded action is already running -- not running ... 'wlancheck'`）。

### 9.6 testH10 启动时一次性 SIGABRT（监控中）

- testH10 首次启动时第一进程在默认密码解密成功后出现 SIGABRT（PC 位于 libc `abort`），
  init 立即重启了 recovery，第二进程正常；testH11 未复现。
- 已把崩溃处理器扩展为输出 `BACKTRACE:`（调用 bionic `backtrace()`）和 `x29`，
  若再出现会记录调用栈以便定位；该调试处理器仍保留，发布前移除。

### 9.7 最终产物（testH11）

- `/media/ruoqing/External/TWRP/outputs/TWRP-3.7.1-17-NX819J-20261220-054447.img`
  （sha256 `3b0746583613b50edafb70f9413282a0d3afd2f98b4d5cd2ab7e269601e49b31`）
- recovery fragment：74,063,064 字节，lz4 legacy，
  sha256 `e2afa6d66f300e4cca21254ab23de40888512586f382fbb73ec99c2c28e3624d`。
- 已 dd 刷入 `vendor_boot_b` 并回读 sha256 一致；启动后无崩溃、
  `/persist` 16% 使用、WiFi 自动就绪、锁屏/滑动解锁正常、skyward 主题可用。


---

## 10. 2026-12-20 更新：testH12 / testH13 / testH14（OS/Android 版本动态更新、CPU 温度）

### 10.1 OS 版本未更新的两层根因

1. **InfoManager 的 const 保护**：`DataManager::mConst` 在 `SetDefaultValues()` 开始即
   调用 `SetConst()` 标记为 const，`InfoManager::SetValue()` 对已存在的 const 键直接忽略
   （`else if (!is_const) pos->second = value;`），所以之前
   `Update_Skyward_OS_Version()` 里的 `mConst.SetValue("tw_device_os_version", ...)` 从未生效，
   界面一直显示初始的 `ro.bootimage.build.id`（`CQ2A.260729.002-CP2A.260605.016`）。
   - 修复：在 `InfoManager` 新增 `SetConstValue()`（无条件覆盖 const map 值），
     `Update_Skyward_OS_Version()` 用 `SetConstValue` 更新 `tw_device_os_version`、
     `tw_device_android`、`tw_device_security_patch`。

2. **调用时机 `/vendor` 未挂载**：testH12 日志显示 helper 调用时
   `Skyward: cannot open /vendor/build.prop`；`Process_Fstab` 中模块加载阶段临时挂载 `/vendor`
   后已卸载，直到后续才再次挂载。
   - 修复：改用 `TWFunc::Partition_Property_Get(..., "/vendor", "build.prop")` 读取
     `ro.build.display.id`、`ro.vendor.build.version.release`、
     `ro.vendor.build.security_patch`（内部会按需挂载/恢复 `/vendor`）。
   - `RedMagicOS12.0.21` 空格插入索引修正为 10（`RedMagicOS` 长度为 10），
     输出 `RedMagicOS 12.0.21`。

3. **Android 版本**：早期 `ro.build.version.release` 仍是 TWRP 构建的 `99.87.36`；
   改为优先取 `/vendor/build.prop` 的 `ro.vendor.build.version.release`（当前 `17`），
   回退 `ro.bootimage.build.version.release`，最后才回退 `ro.build.version.release`。

### 10.2 CPU 温度恒为 0

- `BoardConfig.mk` 中 `TW_CUSTOM_CPU_TEMP_PATH := /sys/class/thermal/thermal_zone28/temp`
  来自 NX809J；NX819J 上 `thermal_zone28` 是 `pmih010x-bcl-lvl1`（值为 0），
  真正的 CPU 节点 `cpu-0-0` 在 `thermal_zone50`（实测约 45°C）。
- 修复：`data.cpp` 新增 `skyward_cpu_temp_file()`，运行时扫描
  `/sys/class/thermal/thermal_zone*/type`，优先选择 `type == "cpu-0-0"`，否则第一个
  `cpu-*`，最后回退 `TW_CUSTOM_CPU_TEMP_PATH`；`SetDefaultValues()` 与 `tw_cpu_temp`
  读取处均改用它。

### 10.3 testH14 实机验证

- 已 dd 刷入 `vendor_boot_b`（sha256 一致），启动无崩溃；日志：
  `I:Skyward device info: OS='RedMagicOS 12.0.21' Android='17' patch='2026-11-01'`
- CPU 温度节点读取正常（`/sys/class/thermal/thermal_zone50/temp` = 45400 → 45°C）
- Wi-Fi `wlan0` 正常启动，`/persist` 使用正常。


---

## 11. 2026-12-20 更新：testH15（带锁屏密码时解密页触摸失效）

### 现象与根因

- 设置 Android 锁屏密码后进入 TWRP，停在 `decrypt` / `decrypt_pattern` 解密页，
  触摸在最初约 90 秒内失效，等一会后才恢复。
- 根因：`recovery/root/system/bin/twrp_touch_resume.sh` 等待 `/tmp/recovery.log`
  出现 `Set page: 'main2'` 才执行触摸 IC 复位；带锁屏密码时 TWRP 必须先解锁才能进入
  `main2`，而脚本的等待循环上限 900×0.1s ≈ 90 秒，超时后才执行 `power_ctl 0→1`。
- 修复：脚本改为等待 `Starting the UI` 后 1 秒即执行 `power_ctl 0→1`，不再依赖
  `main2`；无密码和带密码场景都在解密页交互前完成触摸控制器复位。

### testH15 实机验证

- 已 dd 刷入 `vendor_boot_b`（sha256 一致）。
- 启动后 `init.svc.twrp_touch_resume` 很快变为 `stopped`；带锁屏密码进入图案解密页，
  物理输入图案后日志依次出现 `Set page: 'decrypt_pattern'` →
  `Set page: 'trydecrypt'` → `Set page: 'main2'`，触摸在解密页即正常工作。
- 镜像：`/media/ruoqing/External/TWRP/outputs/TWRP-3.7.1-17-NX819J-20261220-173251.img`
  sha256 `baf00ad515ca6171e583a86cb0f1d7027ac370acfbbd1f1d6ef3464a8b2b438d`；
  recovery fragment 74,065,393 字节，sha256 `c08c8d593631b1aa9070d92263bd30f1074bfc448985c412c16f6d4f8e8e034c`。

---

## 12. 2026-12-24 更新：TWRP 卡刷包（静态 vendor_boot 更新器）

### 12.1 实现

- 新增静态更新器 `vendorboot_update/main.c` + `Android.bp`（Soong 模块
  `nx819j-vendorboot-update`，`recovery: true`、`static_executable: true`，
  aarch64 静态 ELF，随 recovery ramdisk 打包）：校验设备与 `recovery.meta`
  （recovery fragment SHA-256、AVB fingerprint），备份当前槽位 `vendor_boot`
  到 `/sdcard/TWRP/Backups/vendor_boot/vendor_boot<槽位>-<SHA256>.img`，只替换
  其中 `recovery` 片段并重建无签名 AVB hash footer，写入后回读逐字节校验，
  失败自动写回原镜像。支持 `--verify` / `--dry-run`。
- 新增卡刷包脚本 `tools/recovery_zip/update-binary`（shell）、`updater-script`
  与生成脚本 `tools/make_recovery_zip.py`：从刚构建的 `vendor_boot.img` 提取
  recovery fragment，连同静态更新器、`recovery.meta` 打包，自动用 AOSP testkey
  经 signapk 做整包签名（兼容 TWRP 的「Zip 签名校验」）。
- 已接入 `device.mk`、`BoardConfig.mk`、`build_twrp.sh`（新增 `[5.9/5]` 生成
  `TWRP-3.7.1-17-NX819J-<时间>-recovery.zip` 并保留 `...-recovery.zip` 副本）、
  GitHub Actions 工作流（产物、校验与 Release 均包含卡刷包）与 `README.md`。

### 12.2 本地构建验证（2026-12-24 07:34）

- `vendor_boot.img`：100,663,296 字节，sha256
  `00b6fca9eb2869310273687738ac0a098ca5d4f27981a5ca352496835a6a883a`；
  recovery fragment 74,233,605 字节，sha256
  `af5f6f1c4c51276a313802f3c230984e2c42b4b0da58d26e2f870b144898c87c`；
  `avbtool verify_image` 通过（footer + NONE vbmeta）。
- 卡刷包 `TWRP-3.7.1-17-NX819J-20261224-073424-recovery.zip`：74,531,581 字节，
  sha256 `234587404e7168a01e32a6809759e850ce558cd7aa20609a81f828035d60fbc5`，
  SignApk 整包签名；包内含 `recovery.cpio.lz4`、`recovery.meta`、
  `nx819j-vendorboot-update`（与 ramdisk 内一致）、`update-binary`、`updater-script`、
  `otacert`。ramdisk fragment 内已确认包含 `system/bin/nx819j-vendorboot-update`。
- 待实机验证：在 TWRP「安装」页刷入卡刷包，确认备份、替换当前槽位与回读校验流程。

---

## 14. 2026-12-25 更新：Skyward 风格 WLAN 页面 + ROM 下载页

### 14.1 需求取舍

- 移植 `kirklin/skyward` 的 WLAN 页面 UI：WLAN 开关卡片、已连接网络高亮卡片、
  「选择附近的网络 + 刷新」与列表（信号 fan、SSID、频段标签、锁图标、圆钮详情、
  「已保存」副标题）、「添加网络」行、「已保存的网络」分组、输入密码页、
  添加网络（名称/安全性）页、网络详情页。
- AERA-Recovery 的浏览器与移动数据未移植：浏览器是 AERA LVGL 界面/插件宿主上的
  WPE WebKit 插件（约 210 MB 展开运行时 + Turnip/Mesa GPU 驱动），无法在 classic
  minuitwrp 中运行；移动数据守护进程 `aera-cellular-provider` 依赖一加的
  `/dev/mdmfeature` 与 `oplusreserve1` 特性记录分区，NX819J 无此接口且 AERA 的
  NX819J 设备树已将 `AERA_ENABLE_MOBILE_DATA := 0`，其 art 上游记录也仅到
  「modem 启动成功、数据服务发现失败」。作为浏览器的实用替代，重做了基于现有
  `nxdl`（HTTPS + CA 校验）的 ROM 下载页面。

### 14.2 实现

- `patches/gui_wlanlist.cpp`：重写 `GUIWlanList`，按 Skyward 样式绘制每行（信号 fan
  0–3 级、SSID、频段标签 5G/6G/2.4G/5G/2.4G/6G、已保存/超出范围副标题、锁图标、
  圆形详情按钮），支持任意行内动作（`<action role="select|details">`）与圆钮
  独立命中；行高/偏移按主题缩放系数换算。
- `patches/gui_wlan_actions.inc`：重写 Wi-Fi GUI 后端（`wlanrefresh`、`wlantoggle`、
  `wlanscan`、`wlanconnect`、`wlandisconnect`、`wlanforget`、`wlaninfoselected`、
  `wlanjoineddetails`、`wlanstart/stop` 等）：直接调用 `wpa_cli_recovery` 与
  `ifconfig`/`pidof`/`dhcpcd`，通过 DataManager 变量驱动 UI；扫描按 SSID 合并取最强
  信号、解析频段/加密并标记 `/persist/twrp/wpa_supplicant.conf` 已保存网络；
  连接前校验密码长度，连接成功后原子写入 persist 配置；断开/忘记网络清理运行时
  网络并清 IP；结果缓存 8 秒，返回页面不重复扫描；`wlaninfoselected` /
  `wlanjoineddetails` 在调用线程执行避免与扫描线程竞态。
- `build_twrp.sh`：新增 `skyward_wlan_ui()` 幂等更新 `wlanlist.cpp`、`objects.hpp`、
  `action.cpp`（替换原 Wi-Fi 演示实现，保留 `SetWlanLogBox` 符号）。
- `tools/make_skyward_theme.py`：生成 WLAN 专用图标（fan 普通/高亮、锁、圆钮、频段
  标签、高亮卡片、半宽按钮）与样式，生成/替换 `wlan`、`wlan_password`、
  `wlan_add_name`、`wlan_add_security`、`wlan_network` 页面，并重做 `romdl`、
  `nxdl_url` 页面（HTTPS 地址卡片、开始下载并安装、说明卡片、状态行）。
- `recovery/root/system/bin/romdl.sh`：URL 去掉 query/fragment、过滤控制字符、
  非法文件名回退 `rom.zip`、增加「开始下载...」提示。

### 14.3 构建与实机验证

- 构建（2026-12-25 23:37）：`vendor_boot.img` 100,663,296 字节，sha256
  `08ae87a2923f73d02149f19c554faf13abca3d185bc3534685ff1cc415ccd5f9`；
  recovery fragment 74,394,682 字节，sha256
  `b12abed8dc653e522222e226d60a362c0796e30bbbaa4f5d36393b75db41787d`；
  卡刷包 `TWRP-3.7.1-17-NX819J-20261225-233754-recovery.zip` sha256
  `6ce5e915cad8a16cad945ddce4cdd73ad049005bc1b94c2778f3869d934677d1`。
- 实机：刷入 `vendor_boot_b`（回读 sha256 一致）并重启到 TWRP。WLAN 页面无 XML
  加载错误，截图确认：WLAN 开关卡片、蓝色已连接卡片（CMCC-0599-5G，含信号 fan、
  白色锁、圆钮与「已连接」）、附近网络列表（各行带信号图标/锁/频段标签/圆钮）、
  右侧滚动条正常；密码页（`ZTE_BBF179_5G` / WPA3-Personal，键盘、掩码输入）与
  网络详情页（日志出现 `Set page: 'wlan_network'`）均可打开。用户已在现场交互测试。
- 待补测：新网络连接（输入正确密码）、断开/忘记、手动添加网络、下载页完整流程。
- 注意：设备 `/sdcard/TWRP/theme/ui.zip` 若是旧版自定义主题副本会覆盖内置
  `/twres/themes/skyward.zip`（theme center 选择主题时复制）；验证时已同步更新。


---

## 15. 2026-12-26 更新：WLAN 自动加载、刻晴 WLAN 页面、无滚动条、USB OTG 存储

### 15.1 用户反馈与修复

- **刻晴主题 WiFi 框看不见字**：刻晴主题此前只改配色，仍使用原版 TWRP `wlan` 页面
  （`borderedlogbox` 日志框）与老式 `select_wlan` 列表；重写后的 Wi-Fi 后端不再向
  `GUIBorderedLogBox` 写日志，导致框内空白。现由 `tools/make_keqing_theme.py` 复用
  `make_skyward_theme.py` 的页面生成器，把 Skyward 的 `wlan` / `wlan_password` /
  `wlan_add_name` / `wlan_add_security` / `wlan_network` 页面整套接入刻晴主题，并生成
  刻晴深紫/青色配色的卡片、WLAN 信号/锁/圆钮/频段标签/开关/按钮资源：
  - 新增 `skyward_card_1008x{125,280,375,820,960}` 卡片（`#120C24` + `#5C4A8F` 描边）、
    青色已连接卡片、主/次/危险半宽按钮、fan/lock/round/tag 图标、chevron、开关。
  - `wlan` 页面标题、正文、详情标签分别使用 `NotoSansCJKsc-Regular.ttf` 的
    `font_title/font_value/font_label`；新样式 `text_wlan_title/body/label/accent/
    on_accent/on_accent_sub/detail_value/list` 均在 `portrait.xml` 中定义，旧页面
    `wlan`/`wlan_password` 被替换，`gui_wlanlist.cpp` 复用同一套资源。
- **Skyward 主题 WLAN 列表需点刷新才出现**：`wlanrefresh` 原先先扫描并写入
  `tw_wlan_list_update`，之后才 `wlan_apply_status()` 设置 `tw_wlan_enabled=1`；此时
  `GUIWlanList` 条件仍为假，`NotifyVarChange` 提前返回丢弃了列表更新。修复：
  - `patches/gui_wlan_actions.inc` 中 `wlanrefresh`/`wlanscan` 先 `wlan_apply_status`
    发布状态，再按需要扫描填充列表。
  - `patches/gui_wlanlist.cpp` 为 `GUIWlanList` 增加 `mConditionActive`：条件从假变真
    时立即加载 `GetWlanList()`，收到 `tw_wlan_list_update` 时刷新；`Update()` 也在
    条件激活时兜底重载一次。`build_twrp.sh` 同步更新 `objects.hpp` 类定义。
- **不要滚动条**：`tools/make_skyward_theme.py` 与 `tools/make_keqing_theme.py` 在生成
  完主题后，把 `portrait.xml` 中全部 `<fastscroll .../>` 统一替换为
  `<fastscroll linecolor="#00000000" rectcolor="#00000000" w="1" linew="0" rectw="0"
  recth="0"/>`（视觉无滚动条、`w=1` 基本不占快滑触摸区，列表仍可手势滚动）；刻晴
  `ui.xml` 的 `fastscroll_*` 变量同步改为 `1/0/0/0`。Skyward / Skyward Dark / 刻晴
  三个主题均生效。
- **备份功能不显示外置 U 盘**：原 `twrp.flags` 写死
  `/usb_otg vfat /dev/block/sdg1 /dev/block/sdg`，挂载点不是 TWRP 翻译的 `/usb-otg`，
  且没有热插拔发现逻辑。修复：
  - `recovery/root/system/etc/twrp.flags` 删除静态 USB 条目。
  - 新增 `patches/usb_otg_scanner.inc`，通过 `build_twrp.sh` 的 `usb_otg_scanner()`
    注入 `partitions.hpp` 与 `partitionmanager.cpp`：
    - 声明/实现 `TWPartitionManager::Refresh_USB_Storage()`，在
      `Get_Partition_List("storage"|"mount")` 开头调用；
    - 读取 `/sys/block/sd*` 的 `realpath`，仅接受路径含 `xhci-hcd` 或 `/usb` 的 USB
      磁盘（排除 UFS `ufshc` 与 MMC），枚举 `/sys/block/<disk>/<disk>*` 分区并验证
      `/dev/block/<part>` 为块设备（无分区表时回退整盘 `/dev/block/<disk>`）；
    - 为每个新设备创建 `TWPartition`，挂载点 `/usb-otg`（多分区/多盘依次
      `/usb-otg-N`），行 `auto nosuid,nodev,utf8 defaults`（`auto` 检测
      vfat/exfat/ntfs，含 utf8 挂载选项），设置 `Removable/Is_Storage`、
      `Display_Name/Storage_Name = "USB OTG"`/`"USB OTG N"`，`Update_Size(false)` 读取
      容量后调用 `Add_Partition()`；已存在的按 `Original_Path`/`Primary`/`Actual`
      去重；扫描不到的设备卸载并从 `Partitions` 移除。
  - `partitionmanager.cpp` 的 uevent/Coldboot 通配符匹配改用 `fnmatch`
    （`Handle_Uevent` 直接匹配 `Sysfs_Entry`；`Coldboot_Scan` 对 realpath 去掉 `/sys`
    前缀后匹配完整模式），避免 `/devices/platform/soc/*.ssusb/...` 前缀把 UFS 磁盘
    误当成 USB 设备。当前 `twrp.flags` 不再使用 sysfs 项，扫描器独立兜底 hotplug；
    主机模式由内核 UCSI/PMIC-GLINK 自动切换（recovery 首阶段已加载
    `ucsi_qti_glink`/`qti_pmic_glink`/`qti_battery_charger` 等，init 启动 ADSP 固件），
    `init.recovery.qcom.rc` 保留默认 `mode peripheral` 以尽早提供 adb。

### 15.2 构建与验证

- 宿主机外置盘重枚举（`/dev/sdb` → `/dev/sdc`），原 `/media/ruoqing/AndroidKernel`
  挂载点因 I/O 错误不可访问；本次在 `/media/ruoqing/AndroidKernel1/TWRP/twrp_build`
  完成构建。为绕过旧路径的 `.ninja_deps` 记录，将 20 条旧绝对路径分别映射到
  `/media/ruoqing/AndroidKernel1/TWRP/twrp_build/` 与
  `/home/ruoqing/twrp_build1/`（后者为指向新树的软链），并将其余 `fnmatch`/WLAN 补丁
  正常应用。
- 构建（2026-12-26 23:26）：
  - `vendor_boot.img`：100,663,296 字节，sha256
    `9097c6424337909d5c04637d8fa17eedd23e2127760a27fd5c4ea91c5fd45898`
  - recovery fragment：74,482,901 字节，lz4 legacy，sha256
    `789345f8d53be06f92358e726229ca2cc41d7f39059ec2aa33f50519490c2053`
  - 卡刷包：`TWRP-3.7.1-17-NX819J-20261226-232608-recovery.zip`（74,780,878 字节，
    sha256 `3eec14e26233c18f02ad3f0665cfe8af77521dc58649cc15e0fbec99f2cf99a0`，
    SignApk testkey 整包签名）
  - recovery root 内 `twrp.flags`、三个主题 zip 与设备树源文件逐字节一致
    （keqing `5052edce...`、skyward `ee678376...`、skyward_dark `070b87ff...`）；
    `recovery` ELF 含 `USB OTG storage added/removed` 与新的 `tw_wlan_*` 依赖；
    `partitionmanager.cpp`、`action.cpp`、`wlanlist.cpp` 编译通过（仅原有未用变量警告）。
  - 主题生成脚本自检：`ui.xml`/`portrait.xml` XML 解析通过；keqing 新 WLAN 页面的
    样式与图片资源无缺失，`skyward_card_*` 资源均已生成；所有主题 fastscroll 均为
    透明零宽。
- 待实机验证（当前 adb 未连接设备）：Skyward WLAN 打开即显示附近网络列表；刻晴主题
  WLAN 页面文字/按钮；滚动条消失；插入 OTG U 盘后「备份 → 选择存储」/挂载页显示
  `USB OTG (容量)` 并可完成一次备份（若内核 UCSI 在 recovery 下未切 host 模式，需在
  设备上读取 `/sys/bus/platform/devices/a600000.ssusb/mode`、`/sys/class/typec/port0`
  与 dmesg 进一步处理）。
