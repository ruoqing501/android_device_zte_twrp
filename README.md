# TWRP 设备树：ZTE sm88XX（canoe 平台）

适用设备：

- 红魔 11 Pro / REDMAGIC 11 Pro（NX809J）
- 努比亚 Z80 Ultra / nubia Z80 Ultra（NX741J）

平台：高通骁龙 8 Elite Gen5（sm8850 / canoe），Android 16（API 36），A/B 动态分区。

## 构建

### 本地构建

把本仓库放到 TWRP 源码树的 `device/zte/sm88XX`，把 `build_twrp.sh` 复制到源码树根目录运行。脚本会幂等地打完全部补丁（见下文"补丁清单"），然后编译并在偶发失败时自动重试。`--sync` 和 CI 使用固定 manifest 提交，wpa_supplicant、p7zip 也固定到明确提交；如需更新构建基线，应审查后更新这些提交值：

```shell
./build_twrp.sh          # 增量构建（默认 -j10，JOBS=16 可改并行度）
./build_twrp.sh --sync   # 先 repo sync + 拉设备树最新代码再构建
./build_twrp.sh --clean  # 清 out 全量构建
```

产物：`out/target/product/sm88XX/recovery.img`，并备份为
`TWRP-3.7.1-16-sm88XX-<日期>.img`。

### GitHub Actions（CI）

推送即触发构建。产物命名规则：

- 镜像 / Release 标题：`TWRP-3.7.1-16-ZTE-g<设备树提交短哈希7位>.img`
- Tag：`<日期>-g<短哈希>-<run_id>`
- Release 说明：上一个 release 到本次提交之间的全部 commit message
- 每个镜像附带 `.sha256`；构建任务只有只读权限，独立 Release 任务核验摘要后才发布

## 刷入

```shell
fastboot flash recovery_a recovery.img
fastboot flash recovery_b recovery.img
```

在测试机上只刷当前活动槽位即可。刷入第三方/GSI ROM 时如需关闭校验：

```shell
fastboot --disable-verity flash vbmeta_a vbmeta.img
fastboot --disable-verity flash vbmeta_b vbmeta.img
fastboot --disable-verity --disable-verification flash vbmeta_system_a vbmeta_system.img
fastboot --disable-verity --disable-verification flash vbmeta_system_b vbmeta_system.img
```

刷机后若卡开机，打开 ZTE Toolbox 选 `19`。

## 功能状态

### 已验证可用

- 显示与触屏（已修复 `synaptics_tcm_touch` 高分屏坐标映射；120Hz；全局关闭 SPR，避免面板输出与截图色差）
- FBE 解密：无锁屏密码自动解密 `/data`；PIN/图案全链路验证通过
  （Gatekeeper + KeyMint + Secretkeeper）
- ADB、MTP、USB OTG、fastbootd
- 刷机、ADB sideload 模式
- 震动反馈（AWINIC，走 `zte_vibrator` 的 `duration_aw`/`activate_aw`）
- Wi-Fi（扫描、WPA2-PSK、DHCP/DNS/联网），记住密码自动重连（见下文）
- 扩展页：ROM 下载、官方 OTA 包分区提取（见下文）
- 安装页直接刷 `.zst` / `.7z` 压缩包（按 magic 识别自动解压，支持
  `rom.7z.zst` 链式）
- 刷机脚本环境自动修正（补丁#13，见下文）
- 默认简体中文、Asia/Shanghai 时区
- 主题中心：默认主题、刻晴主题，以及按
  [Skyward](https://github.com/kirklin/skyward) 原版布局、图标与 HyperOS 组件制作的 Skyward 主题；
  Skyward 设置页可直接切换浅色/深色模式，保留全部 TWRP 功能页，启动画面会跟随当前主题切换

### 未完全验证

- 完整 ZIP sideload 安装流程（模式本身能进，差一个无害测试包做全流程验证）

## 扩展页结构

高级 → 扩展：

- 未连接 Wi-Fi：只显示提示和"去连接 Wi-Fi"按钮
- 已连接 Wi-Fi：自动进入功能菜单，三个入口：
  - **ROM 下载**：HTTPS 直链下载刷机包到 `内部存储/Download`，内置
    HyperOS（NX809J）/ HyperOS（NX741J）两个预设，可取消（不完整文件
    自动清理）；下载完到安装页刷入
  - **分区提取**：从官方 OTA 包提取 boot/init_boot 等分区镜像到
    `内部存储/Download/extracted_*`，支持本地包和 HTTPS 直链流式解包，
    可指定分区（逗号分隔，留空全部），可取消；提取后到安装页选
    Install Image 刷入，或进 fastbootd 刷
  - **OTA 增量刷入**：写入前必须通过包外 SHA-256 或受信厂商公钥验签。
    在“OTA 增量刷入 → 包 SHA-256”输入发布方提供的完整包摘要。已内置从 NX809J
    官方系统 `releasekey.x509.pem` 提取的 payload 公钥；若其他机型使用不同签名密钥，
    可将对应 PEM 公钥安装到 `/persist/twrp/ota_payload_pubkey.pem` 覆盖默认公钥。
    没有可信校验时拒绝处理，包内 manifest 自声明的哈希不能替代这两项验证

两个下载/提取功能都基于编译进 recovery 的原生工具：`nxdl`（自研 HTTPS 下载器，
使用 recovery 中的 OpenSSL）和 [otaripper](https://github.com/syedinsaf/otaripper)
v3.3.0（官方预编译 android-arm64，sha256 已校验）。命令行同样可用，
例如：

```shell
otaripper /sdcard/Download/ota.zip -p boot,init_boot
otaripper "https://example.com/ota.zip" -p boot   # 走 Wi-Fi 流式解包
```

## Wi-Fi 自动重连

- 连接成功后把 `wpa_supplicant.conf` 持久化到 `/persist/twrp/`：
  `/persist` 不参与 FBE 加密，进 recovery 即可读写，设不设锁屏密码
  行为一致，双清/刷 ROM 也不受影响
- 保存前校验配置里确有 `network=` 块，防止空模板覆盖已保存的配置
- `init_wlan.sh` 开机恢复配置并启动 `wpa_supplicant_recovery` 自动重连；
  旧版 `/data/media/0/TWRP/wpa_supplicant.conf` 会由后台看守自动迁移
- 配置以明文保存，但持久化文件为 root 所有的 `0600`，运行时副本为
  `wifi:wifi` 的 `0600`（supplicant 启动后切换 UID 再读取）；SSID 使用十六进制
  编码，密码特殊字符会转义，写入采用临时文件原子替换

## 内置命令行工具

完整版 `xz`（压缩+解压，静态链 liblzma）、`lz4`、`brotli`、`zstd`、
`7za`/`7zr`（p7zip）、`otaripper`、`nxdl`，以及 `unxz`/`unzstd`/
`unlz4`/`lz4cat`/`zstdcat`/`unbrotli` 封装——刷机脚本里直接调用这些
格式都能工作。

## 补丁清单（build_twrp.sh 幂等应用）

| # | 补丁 | 说明 |
|---|------|------|
| 1 | wpa_supplicant recovery 编译目标 | wpa_cli/wpa_supplicant 的 recovery 变体 |
| 2/3 | 触屏修复 | 放行 BTN_TOUCH 事件；高分屏坐标缩放 |
| 4 | 震动 | ZTE 马达 sysfs 路径 |
| 5 | Decrypt_DE 重试 | 3x2ms → 500x20ms，等 keymint/gatekeeper HAL 就绪 |
| 6 | WLAN 页布局 | 日志框下缘收紧，不盖按钮 |
| 7 | 默认时区 | Asia/Shanghai（Olson 名称，Android 兼容） |
| 8 | 扩展页注入 | extension/extension_menu/romdl/ota_* 页面 |
| 9 | romdl 动作 | 下载进度实时输出 + 进度条 + 可取消（独立 cancel 线程） |
| 10 | 压缩包直刷 | 安装页按 magic 识别 zstd/7z 自动解压 |
| 11 | 动作线程忙碌变量 | WLAN 页按钮忙碌时隐藏，防重复点击刷错 |
| 12 | Wi-Fi 记住密码 | 连接后持久化到 /persist/twrp |
| 13 | 刷机脚本环境修正 | update-binary 去 CRLF、补 shebang、注入 PATH/LD_LIBRARY_PATH、ENOEXEC 兜底 /sbin/sh |
| 14 | lz4/brotli recovery 变体 | external bp 补丁，不改动上游仓库 |
| 15 | otarip/otaripstop 动作 | GUI 调 otaripper，可取消 |
| 18 | 设置开关右侧布局 | 列表支持 `icon placement="right"`，不影响默认列表 |
| 19 | Skyward 功能搜索 | 顶部搜索框、双行结果列表，中英文关键词过滤并进入真实功能页 |
| 20 | 搜索结果副标题 | 列表支持可选 `subtitle`/`subfont`，仅搜索页显示功能所在位置 |
| 21 | Skyward 滑块填充 | `slidervalue` 支持可选 `foreground` 资源，按当前值绘制蓝色轨道 |
| 22 | 关于本机系统信息 | 显示系统属性中的 OS 版本和 Android 版本 |
| 23 | 下载与 OTA 安全 | CA/主机名验证、临时文件、包外摘要或 payload 验签、写后读回校验 |
| 24 | TrueType 字形边界 | 按实际字形边界分配文本位图并逐行裁剪，修复 j 键杂点和越界写 |

## 实现要点（坑与对策）

- **新系统触屏兼容**：新版 vendor_dlkm 自带
  `modules.load.recovery`，其中包含 `zte_tpd.ko`，recovery init 会在开机
  约 0.5 秒时提前加载触摸驱动。此时 SPI 控制器与面板尚未就绪，
  `synaptics_tcm.0` 平台设备在 `dev->platform_data == NULL` 时 probe，
  报 `syna_dev_probe: Fail to find hardware configuration` 后永久失败；
  随后 SPI probe 虽会补上 platform_data，但平台设备不会重试。新增
  `twrp_touch_reload.sh` 服务：在 TWRP UI 启动时检测到触摸未就绪（旧版
  Android 16 系统由 TWRP 晚加载驱动，直接跳过），先用当前系统
  `/vendor/firmware/syna_firmware.img` 覆盖 ramdisk 固件（避免回刷旧版
  Android 16 固件），再 `rmmod`/`insmod` 重载 `zte_tpd.ko` 即可恢复触摸。
- **FBE 解密**要求 persist 挂在 `/mnt/vendor/persist`（`on fs` 里完成），
  否则 qseecomd 的 GPFS 文件服务失败，Gatekeeper 返回空 auth token。
  persist 同时挂一份到 `/persist`，TWRP 看到已挂载就不会再 ro 重挂
  （已 rw 挂载的设备上重挂会 EBUSY，报 "Failed to mount '/persist'"）。
- **init_wlan.sh 直接挂分区，不用 `twrp mount` CLI**：ORS 命令走 GUI 主
  循环，decrypt 页阶段 ORS 管道重建会丢命令，脚本会死锁。
- **DHCP 等 `wpa_state=COMPLETED` 后才启动**：自带 dhcpcd 是 toybox 封装，
  不能等 carrier；封装忽略 dhcpcd 风格参数，`dhcpcd -b -q wlan0` 能正确
  解析出接口名。
- **fstab 摘掉了 vendor/vendor_dlkm 的 `avb=vbmeta_vendor`**：本机没有
  vbmeta_vendor 分区，first-stage init 每次开机白等 10 秒超时
  （"Wait for partitions returned after 10004ms"）。
- **下载器启用完整 TLS 验证**：使用 recovery 内的系统 CA，验证证书链和
  主机名；调试时可用 `NXDL_CA_PATH` 指定其他 CA 文件或目录。默认拒绝 HTTP，
  仅调试时可用 `NXDL_ALLOW_INSECURE_HTTP=1` 显式放行。下载先写入 `.part`，
  长度、写入或落盘失败均清理，完整成功后才替换目标文件。
- **Disable AVB2.0**（高级页，上游 TWRP 自带）：把 vbmeta_a/vbmeta_b 镜像
  第 123 字节 flags 的 verity 位置位，等效 `fastboot --disable-verity`；
  设置页可勾选"刷机后自动执行"。
- p7zip 编译：`patches/p7zip_Android.bp` 加 `-Wno-non-virtual-dtor`，
  绕开上游 7-Zip `CBaseHandle_WFMO` 非虚析构触发 `-Werror`。
