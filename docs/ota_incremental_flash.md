# TWRP 卡刷官方 OTA 增量包

本文档介绍本设备树实现的"在 TWRP 中刷入官方 A/B 增量 OTA 包"功能,
包括使用方法、工作原理、安全机制与故障排查。

适用机型:REDMAGIC 11 Pro+ (NX809J) / ZTE Z80 Ultra (NX741J)
验证过的包:`GEN_CN_NX809SV1.0.0B14MR2 → B14MR4`(zte 官方 `.up`)

---

## 1. 使用方法

### 1.1 前提条件

- 设备当前系统版本必须等于增量包的**源版本**(包名里 `...B14MR2_TO_...` 的
  前半部分)。版本不对会在基线校验阶段被拒绝,不会写入任何数据。
- 内部存储(`/sdcard`)剩余空间 ≥ 最大单个分区大小。
  NX809J 上 system 分区约 9.2 GB,建议预留 **10 GB** 以上。
- 电量充足;刷写过程约写十几 GB 数据,**中途勿断电勿重启**。

### 1.2 操作步骤

1. 把增量包(`.up` / `.zip`)放入内部存储 `Download/` 目录，并取得发布方提供的
   **完整包 SHA-256**。已内置从 NX809J 官方系统 `releasekey.x509.pem` 提取的
   payload 公钥；其他机型若使用不同签名密钥，可把对应 PEM 公钥保存为
   `/persist/twrp/ota_payload_pubkey.pem` 覆盖默认公钥；支持同一文件放置多个公钥。
2. 进入 TWRP:**高级 → 扩展 → OTA 增量刷入 → 包 SHA-256**，输入完整包摘要。
   若包带受信 payload 签名且已安装公钥，可留空。两者都没有时会拒绝处理；
   `--skip-verify` 只跳过设备基线校验，不能绕过此身份验证。
3. 选中包后点 **开始刷入**,日志实时滚动。刷入前会先校验原始包摘要或 payload
   签名，再自动做基线校验:
   - 逐个验证 manifest 里所有源分区的 sha256 与设备当前槽位实际内容是否一致;
   - 不一致的分区会逐个列出(只列前 16 位哈希),什么都不写;
   - "跳过验证"列表勾选的分区不参与校验(分区提取同款的全部 58 个分区
     都可勾选,默认全部不勾)。
   想只校验不刷入,可在终端用 `otaflash.sh -d <包>`。
4. **刷入完成后切换到新槽位** 勾选框:勾上则刷完自动把活动槽位切到刚刷好的
   槽位,重启即进入新系统(和官方更新一致)。仅首次使用默认勾选,之后的选择
   会持久化保存,重启 TWRP 也保持;刷入开始时日志会明确打印本次是否切槽。

> **注意**:与官方更新一样,目标槽位的 recovery 会被官方镜像覆盖(两个槽都
> 没有官方源、构造不出新镜像时除外——此时目标槽保留旧 recovery),
> **TWRP 和 root(Magisk/KernelSU)在重启进新系统后都会丢失**,需要重新
> 刷入 TWRP、重新修补 boot/init_boot。不想切槽可以取消该勾选,刷完留在
> 当前系统,新系统躺在另一个槽位里随时可切。

### 1.3 跳过验证

入口:"OTA 增量刷入"页的 **跳过验证** 按钮,里面是一份分区勾选列表,
包含与"分区提取"页相同的全部 58 个分区,默认全部不勾(= 与官方完全一致,
全部校验、全部刷入)。

- **跳过验证**:勾选的分区不做基线(源哈希)校验,但**仍然写入**。
  适用于你知道该分区已被修改(如自定义 splash)但仍想用包里的新版本覆盖。
  注意:如果该分区在包里是 bsdiff 增量(依赖旧内容),需要正确的源才能构造
  新镜像——此时会先在**活动槽**、再在**目标槽**里寻找内容与官方源版本哈希
  一致的副本充当增量源(典型场景:活动槽 recovery 是 TWRP,而另一槽还是
  官方 recovery)。两个槽都没有官方源时(比如两槽版本不同、另一槽是更旧的
  官方 recovery),该分区**构造不出正确镜像,会被跳过不写入**(目标槽保留
  旧内容),其余分区照常完成:
  - 跳过的只有 recovery 等不参与正常引导的分区:刷入视为完成(有警告),
    勾了"刷后切槽"仍会切槽,重启进新系统不受影响;
  - 跳过包含 boot/vbmeta 等引导关键分区:整体按失败处理,不切槽,
    目标槽不可引导,请勿手动切过去。

  **recovery 与 vendor_boot 联动**:recovery 的 AVB 验证链挂在 vendor_boot
  上,旧 recovery 配新 vendor_boot 会在进 recovery 时卡 AVB 验证。所以
  recovery 因无官方源被跳过(或你手动跳过刷入它)时,vendor_boot 会自动
  一并保留旧版。注意这意味着目标槽的厂商内核模块/DTB 不更新,只适合小版本
  增量;跨内核大版本升级请先恢复官方分区再刷。若续刷时目标槽 vendor_boot
  已是新版而 recovery 保留旧版,会打印 AVB 警告。

> 命令行仍支持 `--skip-flash`(照常校验但不写入)和 `--skip`(两者兼有),
> 界面上不再提供。

> **vbmeta 提示**:若你用过 `--disable-verity` 刷过 vbmeta,其基线哈希已不
> 匹配官方源版本,校验会失败。此时应把 vbmeta 勾入"跳过验证"(关闭校验状态
> 下旧 vbmeta 不影响开机),或先恢复官方 vbmeta 再刷。

### 1.4 命令行用法(recovery 终端 / adb shell)

```bash
# 包装脚本:自动识别 .up/.zip(解出 payload.bin)、payload.bin 或 HTTPS URL
otaflash.sh [-d] [--expected-sha256 "完整包SHA256"] \
            [--trusted-key /persist/twrp/ota_payload_pubkey.pem] \
            [--skip-verify "a,b"] [--skip-flash "a,b"] \
            [--target-slot inactive] <包路径或URL>

# 直接使用核心工具(摘要对应 payload.bin 本身，不是外层 ZIP)
ota_apply --payload <payload.bin> [--expected-sha256 "payload的SHA256"] \
          [--trusted-key /persist/twrp/ota_payload_pubkey.pem] \
          [--staging DIR] [--parts a,b] \
          [--skip a,b] [--skip-verify a,b] [--skip-flash a,b] \
          [--target-slot a|b|active|inactive] [--dry-run] [--no-flash]
```

参数说明:

- `--expected-sha256`:包装脚本校验原始 OTA 包，核心工具校验完整 payload.bin。
  摘要必须来自可信发布渠道，不能从同一个待验证包内读取。
- `--trusted-key`:指定 payload 受信 PEM 公钥；未指定时优先查找
  `/persist/twrp/ota_payload_pubkey.pem`，随后使用内置的
  `/twres/ota_payload_pubkey.pem`（来自 NX809J 官方 ZTE releasekey）。
  签名验证覆盖 manifest 和实际数据区；若存在元数据签名也会一并验证。
- 摘要和公钥至少需要一种验证通过；配置公钥后，签名无效时直接拒绝，不能回退为
  “仅包内哈希正确”。未配置公钥时必须提供包外摘要。
- `--dry-run`:先做身份与基线校验并打印每个分区 源→目标 的解析结果,不应用。
- `--no-flash`:应用到暂存文件并校验新分区哈希,但不写块设备(测试用)。
  配合环境变量 `OTA_APPLY_KEEP_STAGE=1` 可保留暂存镜像用于比对。
- `--parts`:只处理指定分区(逗号分隔)。
- `--skip`:跳过指定分区(不校验也不写入),等价于同时出现在下面两个列表。
- `--skip-verify`:跳过基线校验但仍写入。
- `--skip-flash`:照常校验但不写入。
- `--target-slot`:目标槽位,默认 `inactive`(非活动槽,与官方一致);
  `active` 为旧版的原地模式。
- `--active-slot`:显式指定活动槽(源槽)a/b,跳过自动判定与交叉校验;
  仅在确认自动判定有误时使用(会先打印与自动判定不一致的警告)。
- `--staging`:暂存目录,默认 `/sdcard/ota_apply_stage`。

命令行刷入不会自动切槽;需要时用 TWRP 重启菜单或 fastboot 切槽。

退出码(`ota_apply`):`0` 全部完成;`3` 部分完成,跳过写入的都是 recovery
等不参与正常引导的分区(`otaflash.sh` 打印警告后视为成功,GUI 照常切槽);
`4` 部分完成但含引导关键分区未写入,目标槽不可引导(`otaflash.sh` 转为失败,
GUI 不切槽);`1` 失败,`2` 用法错误。

---

## 2. 工作原理

### 2.1 包的格式

中兴 `.up` 包就是标准 Android A/B OTA zip:

```
META-INF/com/android/metadata   # 文本元数据:ota-type=AB、pre/post-build 指纹
payload.bin                     # ChromeOS 更新负载格式(magic "CrAU")
payload_properties.txt          # payload 整体哈希
```

`payload.bin` 结构:

```
[0..3]   "CrAU" magic
[4..11]  u64 格式版本(=2)
[12..19] u64 manifest 长度
[20..23] u32 元数据签名长度(v2)
[24..]   DeltaArchiveManifest(protobuf),随后是签名,之后是数据区
```

manifest 里每个分区(`PartitionUpdate`)包含:
- `old_partition_info`:源镜像 size + sha256(**基线校验依据**)
- `new_partition_info`:新镜像 size + sha256(**写入前校验依据**)
- `operations`:操作序列
- `hash_tree_extent` / `hash_tree_data_extent` / `hash_tree_salt` /
  `hash_tree_algorithm`:逻辑分区(动态分区)的 dm-verity 哈希树描述

### 2.2 与官方更新流程的异同

官方流程(虚拟 A/B):系统更新 App → `update_engine` → 以**当前活动槽**
为源做 COW 快照,把增量应用到**非活动槽** → 重启切槽。

本实现(TWRP 内)与官方保持一致的核心语义:

- **源 = 当前活动槽**,**目标 = 非活动槽**,刷完切活动槽位;
- 操作执行语义与 AOSP `ota_extractor`
  (`system/update_engine/aosp/ota_extractor.cc`)完全一致。

差别只在防覆盖手段:官方靠 COW 快照避免原地读写互相覆盖;recovery 里
没有快照,改用**暂存文件**解决(见 2.3),同时白得一次"写入前完整校验"。
另外官方由 update_engine 自动切槽,本实现由 GUI 在刷入成功后调
bootctrl 切槽(可勾选关闭)。

### 2.3 应用流程(ota_apply)

```
1. 确定槽位:活动槽由 ro.boot.slot_suffix 属性读取(回落 /proc/bootconfig、
   /proc/cmdline),并与 bootctrl HAL 报告的活动槽交叉校验——两者不一致
   (如切槽后未重启 recovery)直接拒绝刷入,可用 --active-slot 显式指定;
   目标默认为另一槽
2. 解析 payload 头与 manifest(protobuf-lite),检查版本、长度和分区信息
3. 验证包外 SHA-256 或受信 payload 签名;签名覆盖 manifest 与数据区,
   元数据签名存在时也验证。此步骤在创建任何 dm 映射前完成
4. super 内两个槽位的逻辑分区都经 libfs_mgr/liblp 创建 dm 映射
   (幂等,已存在则跳过)
5. 分区解析:源取活动槽 by-name/mapper,目标取非活动槽
6. 基线校验:对每个分区计算**活动槽**源设备前 old_size 字节的 sha256,
   与 manifest 逐一比对。支持续刷:**目标槽**新哈希已匹配的分区标记
   "已是新版本"并跳过;源哈希不匹配判定基线不符
   ("跳过验证"列表的分区除外——这些分区改为在活动槽、目标槽中寻找
   与官方源版本哈希一致的副本充当增量源,都找不到才退回活动槽内容)
7. 逐分区应用(目标槽):
   a. 目标为逻辑分区且新镜像更大时,先用 liblp 改 super 元数据扩容
      (空间不足则清理残留 -cow 分区后重试),重建 dm 设备
   b. 新建暂存文件(/sdcard/ota_apply_stage/<分区>.img),ftruncate 到 new_size
   c. 按序执行 operations(见 2.4),源数据读自活动槽源设备
   d. 若 manifest 带 hash_tree_extent:用 libverity_tree 按
      hash_tree_salt/algorithm 对数据区重建 dm-verity 哈希树,
      写入 hash_tree_extent(本包无 FEC;遇到 FEC 报错拒绝)
   e. 对暂存文件计算 sha256,与 new_partition_info.hash 比对,
      不符则删除暂存并中止(不写块设备);"跳过验证"勾选的分区例外:
      改为跳过该分区写入并继续,最后统一汇报(退出码 3/4)
   f. 校验通过才把暂存文件流式写入**目标槽**对应块设备,检查 fsync/close,
      再读回目标分区核对 SHA-256,全部成功后才删暂存
8. (GUI)全部成功后按勾选调 bootctrl 把活动槽位切到目标槽并回读确认;
   切槽失败会将整个操作标为失败
```

为什么是"先暂存、校验、后写入"而不是边读边写:增量包的操作是
**基于源分区内容**的(bsdiff 的源、SOURCE_COPY 的源都在本分区上),
原地读写会互相覆盖;update_engine 靠 COW 快照解决,我们在 recovery 里
用暂存文件解决,同时还白得一次"写入前完整校验"。

### 2.4 支持的操作类型

| 操作 | 实现 |
|---|---|
| `SOURCE_COPY` | 源分区 extents → 目标 extents 流式拷贝 |
| `REPLACE` | payload 数据区原始字节直写 |
| `REPLACE_XZ` | xz-embedded 流式解码(`xz_crc32_init` 必须先调) |
| `ZERO` / `DISCARD` | 暂存文件是稀疏文件,未写区域天然为 0 |
| `BROTLI_BSDIFF` | 数据是 **BSDF2 格式 bsdiff 补丁**(内部流自带 brotli 压缩),直接交 `libbspatch`;**不要**整体 brotli 解压 |
| `LZ4DIFF_BSDIFF` | EROFS 压缩分区的 lz4 差分:按块解压源→解压域 bsdiff→按 `dst_info` 逐块重压缩写回(含 postfix_bspatch 修正 lz4 版本差异);语义移植自 `system/update_engine/lz4diff/lz4patch.cc` |

遇到其他类型(`PUFFDIFF`、`LZ4DIFF_PUFFDIFF`、`ZUCCHINI` 等)会报错中止,不写任何数据。

### 2.5 已验证的语义要点(踩过的坑)

1. `BROTLI_BSDIFF` 的数据魔数是 `BSDF2`(不是 `BSDIFF40`,也不是裸
   brotli 流),`libbspatch` 的 patch_reader 两种格式都认。
2. 操作序列**不覆盖**整个新分区:逻辑分区末尾的 verity 哈希树区
   (`hash_tree_extent`)没有任何操作指向它,必须现场重建。
   AOSP 官方 ota_extractor 同样是"零基座 + 操作 + WriteVerity"。
3. 新内核(本机 6.x)槽位后缀在 `/proc/bootconfig`,`/proc/cmdline`
   里没有;优先读系统属性最稳妥。
4. 每个操作带 `src_sha256_hash`/`data_sha256_hash`,可用于逐操作调试。

---

## 3. 安全机制

- **可信来源验证**:HTTPS 验证 CA 和主机名；刷入前要求包外 SHA-256 或受信
  payload 签名，包内 manifest 的哈希不能替代身份验证。
- **槽位双源交叉校验**:内核传参与 bootctrl HAL 报告的活动槽不一致时
  拒绝刷入——槽位判反会把增量直接写进当前系统,这是最危险的一类错误。
- **基线不符,零写入**:全部源分区哈希匹配才进入应用阶段
  ("跳过验证"勾选的分区除外,但仍有写入前新镜像哈希兜底)。
- **写入前后校验**:每个分区的新镜像先在暂存文件里整体生成并通过
  sha256 校验,才触碰块设备;写入后检查 fsync/close 并读回目标分区再次校验。
- **当前系统不动**:写入全部发生在非活动槽位,失败、断电、中止都不会
  影响正在使用的系统;切槽前随时可以当什么都没发生。
- **失败即中止**:任何一步失败立即退出,已写入的目标槽分区是完整校验过
  的镜像;不手动切槽就不会引导到刷了一半的系统。唯一例外是"跳过验证"
  勾选的分区构造不出正确镜像时(两个槽都没有官方源):该分区不写入、
  目标槽保留旧内容,含引导关键分区时整体仍以失败结束并阻止切槽。
- **跳过刷入的分区完全不碰块设备**,但仍参与基线校验。

## 4. 故障排查

### 4.1 "分区 X 源哈希不匹配,基线不符"

该分区**当前槽位**的内容与增量包要求的源版本不一致。常见原因:

- 系统版本不对(不是包的源版本)→ 换对应增量包,或先刷源版本全量包;
- 分区被改过(root 的 boot/init_boot、刷入的 recovery、自定义 splash 等)
  → 恢复成官方源版本镜像;或勾"跳过验证":能构造出正确镜像(另一槽仍是
  官方旧版,或包里是全量 REPLACE)就照常写入,构造不出则该分区跳过不写入
  (见 1.3,引导关键分区被跳过会整体失败)。

"分区提取"功能可以从官方全量包里抽出任意分区镜像用于恢复。

### 4.2 "暂存空间不足"

`/sdcard` 可用空间要 ≥ 最大单个分区(system ≈ 9.2 GB)。清理文件后重试,
或 `ota_apply --staging` 换到有空间的位置。

### 4.3 刷写中途失败/断电

当前系统不受影响,直接重跑即可(断点续刷):基线校验时,目标槽已经是
新版本的分区会自动识别并跳过,只有没刷完的分区需要源哈希匹配。

注意:某个目标槽分区如果写了一半被中断,它既不是旧版本也不是新版本,
续刷时新哈希校验会失败——这种分区需要先恢复(从全量包提取镜像 dd 到
目标槽),再重刷。

### 4.4 切槽后无法开机

进 TWRP(还留在原槽位时)或 fastboot 把活动槽位切回原槽即可回到旧系统,
数据无损。若两个槽都被刷过,用 fastboot 把 boot/init_boot/vendor_boot/
vbmeta 刷成对应版本官方镜像恢复。

---

## 5. 开发与测试

### 5.1 代码位置

| 文件 | 作用 |
|---|---|
| `otaapply/ota_apply.cpp` | 核心工具(单文件) |
| `otaapply/update_metadata.proto` | payload manifest 的 protobuf 定义(取自 AOSP update_engine) |
| `otaapply/Android.bp` | 构建定义,`recovery: true` 直装 ramdisk |
| `recovery/root/system/bin/otaflash.sh` | 包装脚本(zip 解 payload / URL 下载 / 参数透传) |
| `patches/nxdl_extension_page.xml` | TWRP 界面(ota_flash / ota_flash_skipv 页) |
| `build_twrp.sh` §16/17 | GUI action 补丁(含成功后切槽)+ 依赖库可见性补丁 |
| `.github/workflows/build.yml` | CI 同步的相同补丁 |

### 5.2 依赖(全部 recovery_available)

`libprotobuf-cpp-lite`、`libbspatch`、`libbrotli`、`libbz`、`libxz`、
`libverity_tree`(静态);`libcrypto`、`libfs_mgr`、`liblp`、`libbase`、
`liblog`(共享)。其中 libbspatch/libxz/libbrotli/libbz 有 visibility
限制,由 build_twrp.sh 补丁放开。切槽复用 TWRP 自带的
`PartitionManager.Set_Active_Slot`(bootctrl),ota_apply 本身无新增依赖。

### 5.3 真机无风险测试

开机 root 状态下即可完整验证(不写块设备):

```bash
adb push ota_apply payload.bin /data/local/tmp/
adb shell
su
PAYLOAD_SHA256=$(sha256sum /data/local/tmp/payload.bin | awk '{print $1}')
/data/local/tmp/ota_apply --payload /data/local/tmp/payload.bin \
    --expected-sha256 "$PAYLOAD_SHA256" \
    --staging /data/local/tmp/stage --no-flash
```

每个分区都会输出"应用并校验通过(--no-flash,未写块设备)"。
`OTA_APPLY_KEEP_STAGE=1` 保留暂存镜像用于逐块比对。
`--target-slot active` 可回到旧版原地模式对比行为。

### 5.4 已知限制

- 不支持含 `PUFFDIFF` / `LZ4DIFF_PUFFDIFF` / `ZUCCHINI` 操作的包(遇到会明确报错)。
- `LZ4DIFF_BSDIFF` 需要把源/目标分区的解压后内容整体放进内存(大分区可能
  需要数 GB 内存,本机内存足够)。
- 不支持 FEC(`fec_extent` 非空时报错;当前中兴包只有 hash tree)。
- 全量包(无 `old_partition_info`)理论上可刷但未验证。
- 暂存方案需要内部存储空间 ≥ 最大分区;想刷大包需先腾空间。
