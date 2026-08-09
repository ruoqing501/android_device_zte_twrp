// ota_apply - 在 Recovery 中原地应用 A/B 增量 OTA payload.bin
//
// 流程:
//   1. 解析 payload 头与 manifest(protobuf-lite)
//   2. 按需为 super 内的逻辑分区创建 dm 映射(libfs_mgr/liblp)
//   3. 校验阶段:按 manifest 中的源分区 sha256 定位每个分区对应的
//      块设备(by-name 带槽位/mapper/裸名),全部匹配才继续——
//      基线不符此时直接退出,不写入任何数据
//   4. 应用阶段:逐分区把新镜像流式生成到暂存文件,校验新分区
//      sha256 通过后才写入块设备,写完即删暂存文件
//      (暂存方案保证源分区在被写之前已全部读完,规避原地读写冲突)
//
// 支持的操作:REPLACE / REPLACE_XZ / ZERO / DISCARD / SOURCE_COPY /
//             BROTLI_BSDIFF。遇到其他类型直接报错退出。

#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <linux/fs.h>
#include <openssl/sha.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/stat.h>
#include <sys/statvfs.h>
#include <unistd.h>

#include <algorithm>
#include <memory>
#include <set>
#include <string>
#include <utility>
#include <vector>

#include <android-base/properties.h>
#include <liblp/builder.h>
#include <openssl/evp.h>
#include <verity/hash_tree_builder.h>
#include <fs_mgr_dm_linear.h>
#include <liblp/liblp.h>
#include <xz.h>

#include "bsdiff/bspatch.h"
#include "update_metadata.pb.h"

using chromeos_update_engine::DeltaArchiveManifest;
using chromeos_update_engine::Extent;
using chromeos_update_engine::InstallOperation;
using chromeos_update_engine::InstallOperation_Type;
using google::protobuf::RepeatedPtrField;

#define LOG(...)            \
  do {                      \
    printf(__VA_ARGS__);    \
    printf("\n");           \
    fflush(stdout);         \
  } while (0)
#define ERR(...)                                 \
  do {                                           \
    fprintf(stderr, "ota_apply: " __VA_ARGS__);  \
    fprintf(stderr, "\n");                       \
    fflush(stderr);                              \
  } while (0)

static const size_t kChunk = 4 * 1024 * 1024;

static std::string Hex(const uint8_t* data, size_t len) {
  static const char kHex[] = "0123456789abcdef";
  std::string out(len * 2, '0');
  for (size_t i = 0; i < len; i++) {
    out[i * 2] = kHex[data[i] >> 4];
    out[i * 2 + 1] = kHex[data[i] & 0xf];
  }
  return out;
}

// 对 fd 开头 len 字节计算 sha256
static bool HashFdPrefix(int fd, uint64_t len, uint8_t out[SHA256_DIGEST_LENGTH]) {
  SHA256_CTX ctx;
  SHA256_Init(&ctx);
  std::vector<uint8_t> buf(kChunk);
  uint64_t done = 0;
  while (done < len) {
    size_t want = std::min<uint64_t>(kChunk, len - done);
    ssize_t r = pread(fd, buf.data(), want, done);
    if (r <= 0) return false;
    SHA256_Update(&ctx, buf.data(), r);
    done += r;
  }
  SHA256_Final(out, &ctx);
  return true;
}

// 顺序 extent 读取器:把多个 extent 视作一条连续字节流
class ExtentReader {
 public:
  ExtentReader(int fd, const RepeatedPtrField<Extent>& exts, uint32_t bs)
      : fd_(fd), total_(0) {
    for (const auto& e : exts) {
      extents_.emplace_back(e.start_block() * (uint64_t)bs, e.num_blocks() * (uint64_t)bs);
      total_ += e.num_blocks() * (uint64_t)bs;
    }
  }
  uint64_t Total() const { return total_; }
  // 读满 len 字节(流内偏移自动推进);len 不得超过剩余总量
  bool Read(uint8_t* buf, uint64_t len) {
    uint64_t got = 0;
    while (got < len) {
      if (idx_ >= extents_.size()) return false;
      uint64_t avail = extents_[idx_].second - in_ext_;
      uint64_t want = std::min(avail, len - got);
      uint64_t base = extents_[idx_].first + in_ext_;
      uint64_t d = 0;
      while (d < want) {
        ssize_t r = pread(fd_, buf + got + d, want - d, base + d);
        if (r <= 0) return false;
        d += r;
      }
      in_ext_ += want;
      got += want;
      if (in_ext_ == extents_[idx_].second) {
        idx_++;
        in_ext_ = 0;
      }
    }
    return true;
  }

 private:
  int fd_;
  std::vector<std::pair<uint64_t, uint64_t>> extents_;  // (字节偏移, 字节数)
  uint64_t total_;
  size_t idx_ = 0;
  uint64_t in_ext_ = 0;  // 当前 extent 内已读字节数
};

// 顺序 extent 写入器
class ExtentWriter {
 public:
  ExtentWriter(int fd, const RepeatedPtrField<Extent>& exts, uint32_t bs)
      : fd_(fd), total_(0) {
    for (const auto& e : exts) {
      extents_.emplace_back(e.start_block() * (uint64_t)bs, e.num_blocks() * (uint64_t)bs);
      total_ += e.num_blocks() * (uint64_t)bs;
    }
  }
  uint64_t Total() const { return total_; }
  uint64_t Written() const { return written_; }
  bool Write(const uint8_t* buf, uint64_t len) {
    uint64_t put = 0;
    while (put < len) {
      if (idx_ >= extents_.size()) return false;
      uint64_t avail = extents_[idx_].second - in_ext_;
      uint64_t want = std::min(avail, len - put);
      uint64_t base = extents_[idx_].first + in_ext_;
      uint64_t d = 0;
      while (d < want) {
        ssize_t w = pwrite(fd_, buf + put + d, want - d, base + d);
        if (w <= 0) return false;
        d += w;
      }
      in_ext_ += want;
      put += want;
      if (in_ext_ == extents_[idx_].second) {
        idx_++;
        in_ext_ = 0;
      }
    }
    written_ += len;
    return true;
  }

 private:
  int fd_;
  std::vector<std::pair<uint64_t, uint64_t>> extents_;
  uint64_t total_;
  size_t idx_ = 0;
  uint64_t in_ext_ = 0;
  uint64_t written_ = 0;
};

static bool ReadPayloadBlob(int payload_fd, uint64_t data_base,
                            uint64_t offset, uint64_t len, uint8_t* out) {
  uint64_t d = 0;
  while (d < len) {
    ssize_t r = pread(payload_fd, out + d, len - d, data_base + offset + d);
    if (r <= 0) return false;
    d += r;
  }
  return true;
}

// REPLACE / REPLACE_XZ / ZERO / DISCARD / SOURCE_COPY / BROTLI_BSDIFF
static bool ApplyOp(const InstallOperation& op, int payload_fd, uint64_t data_base,
                    int src_fd, int out_fd, uint32_t bs, const std::string& part) {
  ExtentWriter writer(out_fd, op.dst_extents(), bs);
  std::vector<uint8_t> buf(kChunk);

  switch (op.type()) {
    case chromeos_update_engine::InstallOperation_Type_REPLACE: {
      if (op.data_length() != writer.Total()) {
        ERR("分区 %s REPLACE 长度不符: %zu != %" PRIu64, part.c_str(),
            (size_t)op.data_length(), writer.Total());
        return false;
      }
      uint64_t d = 0;
      while (d < op.data_length()) {
        size_t want = std::min<uint64_t>(kChunk, op.data_length() - d);
        if (!ReadPayloadBlob(payload_fd, data_base, op.data_offset() + d, want, buf.data()))
          return false;
        if (!writer.Write(buf.data(), want)) return false;
        d += want;
      }
      return true;
    }
    case chromeos_update_engine::InstallOperation_Type_REPLACE_XZ: {
      std::unique_ptr<xz_dec, decltype(&xz_dec_end)> s(
          xz_dec_init(XZ_DYNALLOC, 1U << 26), &xz_dec_end);
      if (!s) return false;
      std::vector<uint8_t> in(kChunk), out(kChunk);
      uint64_t d = 0;
      bool ended = false;
      while (!ended) {
        if (d >= op.data_length()) break;
        size_t want = std::min<uint64_t>(kChunk, op.data_length() - d);
        if (!ReadPayloadBlob(payload_fd, data_base, op.data_offset() + d, want, in.data()))
          return false;
        d += want;
        xz_buf req{};
        req.in = in.data();
        req.in_size = want;
        req.in_pos = 0;
        for (;;) {
          req.out = out.data();
          req.out_size = out.size();
          req.out_pos = 0;
          xz_ret ret = xz_dec_run(s.get(), &req);
          if (ret != XZ_OK && ret != XZ_STREAM_END) {
            ERR("分区 %s xz 解码失败: %d", part.c_str(), (int)ret);
            return false;
          }
          if (req.out_pos && !writer.Write(out.data(), req.out_pos)) return false;
          if (ret == XZ_STREAM_END) { ended = true; break; }
          if (req.in_pos == req.in_size) break;  // 输入耗尽,读下一块
        }
      }
      if (writer.Written() != writer.Total()) {
        ERR("分区 %s xz 解码长度不符: %" PRIu64 " != %" PRIu64, part.c_str(),
            writer.Written(), writer.Total());
        return false;
      }
      return true;
    }
    case chromeos_update_engine::InstallOperation_Type_ZERO:
    case chromeos_update_engine::InstallOperation_Type_DISCARD:
      // 暂存文件是新建的稀疏文件,未写区域天然为 0
      return true;
    case chromeos_update_engine::InstallOperation_Type_SOURCE_COPY: {
      ExtentReader reader(src_fd, op.src_extents(), bs);
      if (reader.Total() != writer.Total()) {
        ERR("分区 %s SOURCE_COPY 长度不符", part.c_str());
        return false;
      }
      uint64_t d = 0;
      while (d < reader.Total()) {
        size_t want = std::min<uint64_t>(kChunk, reader.Total() - d);
        if (!reader.Read(buf.data(), want)) return false;
        if (!writer.Write(buf.data(), want)) return false;
        d += want;
      }
      return true;
    }
    case chromeos_update_engine::InstallOperation_Type_BROTLI_BSDIFF: {
      // 源数据读进内存
      ExtentReader reader(src_fd, op.src_extents(), bs);
      std::vector<uint8_t> old_data(reader.Total());
      if (!reader.Read(old_data.data(), old_data.size())) return false;
      // BROTLI_BSDIFF 的数据是 BSDF2 格式 bsdiff 补丁(内部流已带 brotli 压缩,
      // 由 libbspatch 自行解压),直接交给 bspatch,不要再整体 brotli 解压
      std::vector<uint8_t> patch(op.data_length());
      if (!ReadPayloadBlob(payload_fd, data_base, op.data_offset(), op.data_length(),
                           patch.data()))
        return false;
      // bsdiff 应用,输出经 sink 写入 dst extents
      int rc = bsdiff::bspatch(old_data.data(), old_data.size(), patch.data(), patch.size(),
                               [&writer](const uint8_t* data, size_t size) -> size_t {
                                 return writer.Write(data, size) ? size : 0;
                               });
      if (rc != 0 || writer.Written() != writer.Total()) {
        ERR("分区 %s bsdiff 应用失败: rc=%d 写入 %" PRIu64 "/%" PRIu64, part.c_str(), rc,
            writer.Written(), writer.Total());
        return false;
      }
      return true;
    }
    default:
      ERR("分区 %s 含不支持的操作类型 %d,中止", part.c_str(), (int)op.type());
      return false;
  }
}

// 为带 verity 元数据的分区生成 dm-verity hash tree 并写入 hash_tree_extent。
// 与 update_engine ota_extractor 的 WriteVerity 等价(本包无 FEC,遇到 FEC 报错)。
static bool WriteVerityTree(int fd, const chromeos_update_engine::PartitionUpdate& p,
                            uint32_t bs) {
  if (!p.has_hash_tree_extent() || p.hash_tree_extent().num_blocks() == 0) return true;
  if (p.has_fec_extent() && p.fec_extent().num_blocks() != 0) {
    ERR("分区 %s 含 FEC 元数据,暂不支持", p.partition_name().c_str());
    return false;
  }
  const EVP_MD* md = EVP_get_digestbyname(p.hash_tree_algorithm().c_str());
  if (!md) {
    ERR("分区 %s 未知 hash 算法 %s", p.partition_name().c_str(),
        p.hash_tree_algorithm().c_str());
    return false;
  }
  uint64_t data_off = p.hash_tree_data_extent().start_block() * (uint64_t)bs;
  uint64_t data_size = p.hash_tree_data_extent().num_blocks() * (uint64_t)bs;
  uint64_t tree_off = p.hash_tree_extent().start_block() * (uint64_t)bs;

  HashTreeBuilder builder(bs, md);
  std::vector<unsigned char> salt(p.hash_tree_salt().begin(), p.hash_tree_salt().end());
  if (!builder.Initialize(data_size, salt)) return false;

  std::vector<uint8_t> buf(kChunk);
  uint64_t d = 0;
  while (d < data_size) {
    size_t want = std::min<uint64_t>(kChunk, data_size - d);
    if (pread(fd, buf.data(), want, data_off + d) != (ssize_t)want) return false;
    if (!builder.Update(buf.data(), want)) return false;
    d += want;
  }
  if (!builder.BuildHashTree()) return false;
  if (!builder.WriteHashTreeToFd(fd, tree_off)) return false;
  LOG("ota_apply: %s verity hash tree 已写入", p.partition_name().c_str());
  return true;
}

// 读当前活动槽位后缀("a"/"b",读不到返回 "")
// 优先系统属性,其次 /proc/bootconfig 和 /proc/cmdline(新内核槽位在 bootconfig)
static std::string ActiveSlotSuffix() {
  std::string s = android::base::GetProperty("ro.boot.slot_suffix", "");
  if (s.empty()) {
    for (const char* f : {"/proc/bootconfig", "/proc/cmdline"}) {
      int fd = open(f, O_RDONLY);
      if (fd < 0) continue;
      char buf[8192];
      ssize_t n = read(fd, buf, sizeof(buf) - 1);
      close(fd);
      if (n <= 0) continue;
      buf[n] = 0;
      const char* p = strstr(buf, "androidboot.slot_suffix");
      if (!p) continue;
      p += strlen("androidboot.slot_suffix");
      while (*p == ' ' || *p == '=' || *p == '"' || *p == '_') p++;
      if (*p == 'a' || *p == 'b') {
        s = std::string(1, *p);
        break;
      }
    }
  }
  if (!s.empty() && s[0] == '_') s = s.substr(1);
  return (s == "a" || s == "b") ? s : "";
}

// 为 manifest 分区名收集候选块设备路径,活动槽位优先
static std::vector<std::string> Candidates(const std::string& name) {
  static const char* kPrefixes[] = {"/dev/block/bootdevice/by-name/", "/dev/block/by-name/",
                                    "/dev/block/mapper/"};
  static const std::string kActive = ActiveSlotSuffix();
  std::vector<std::string> out;
  std::set<std::string> seen;
  auto add = [&](const std::string& p) {
    if (!seen.count(p) && access(p.c_str(), F_OK) == 0) {
      seen.insert(p);
      out.push_back(p);
    }
  };
  // 先活动槽,再另一槽,最后无后缀
  std::vector<std::string> suffixes;
  if (!kActive.empty()) {
    suffixes.push_back("_" + kActive);
    suffixes.push_back(kActive == "a" ? "_b" : "_a");
  } else {
    suffixes = {"_a", "_b"};
  }
  for (const auto& suf : suffixes)
    for (const char* pre : kPrefixes) add(std::string(pre) + name + suf);
  for (const char* pre : kPrefixes) add(std::string(pre) + name);
  return out;
}

// 为 super 内的逻辑分区创建 dm 映射(幂等)
static void MapLogicalPartitions(const std::set<std::string>& names) {
  std::string super = "/dev/block/bootdevice/by-name/super";
  if (access(super.c_str(), F_OK) != 0) return;
  std::set<std::string> wanted;
  for (const auto& n : names) {
    wanted.insert(n + "_a");
    wanted.insert(n + "_b");
    wanted.insert(n);
  }
  for (uint32_t slot = 0; slot < 2; slot++) {
    std::unique_ptr<android::fs_mgr::LpMetadata> md =
        android::fs_mgr::ReadMetadata(super, slot);
    if (!md) continue;
    for (const auto& part : md->partitions) {
      std::string pname = android::fs_mgr::GetPartitionName(part);
      if (!wanted.count(pname)) continue;
      std::string mapper = "/dev/block/mapper/" + pname;
      if (access(mapper.c_str(), F_OK) == 0) continue;
      android::fs_mgr::CreateLogicalPartitionParams params;
      params.block_device = super;
      params.metadata = md.get();
      params.partition_name = pname;
      params.force_writable = true;
      std::string path;
      if (android::fs_mgr::CreateLogicalPartition(std::move(params), &path))
        LOG("ota_apply: 已映射逻辑分区 %s -> %s", pname.c_str(), path.c_str());
      else
        ERR("ota_apply: 映射逻辑分区 %s 失败", pname.c_str());
    }
  }
}

// 把 super 里的逻辑分区扩容到 new_size(用于增量包目标比源大的情况)。
// 空间不足时尝试删除残留的 VAB COW 分区(-cow)再试。
// 成功后销毁并重建 dm 设备。无需扩容(当前尺寸足够)直接返回 true。
static bool GrowLogicalPartition(const std::string& mapper_path, const std::string& pname,
                                 uint64_t new_size) {
  int fd = open(mapper_path.c_str(), O_RDONLY);
  if (fd < 0) return true;  // 非 dm 设备或不归这里管
  uint64_t cur = 0;
  bool got = ioctl(fd, BLKGETSIZE64, &cur) == 0;
  close(fd);
  if (!got || cur >= new_size) return true;

  std::string super = "/dev/block/bootdevice/by-name/super";
  for (int attempt = 0; attempt < 2; attempt++) {
    for (uint32_t slot = 0; slot < 2; slot++) {
      std::unique_ptr<android::fs_mgr::LpMetadata> md =
          android::fs_mgr::ReadMetadata(super, slot);
      if (!md) continue;
      auto builder = android::fs_mgr::MetadataBuilder::New(*md);
      auto* part = builder->FindPartition(pname);
      if (!part) continue;
      if (attempt == 1) {
        // 第二轮:清掉残留 COW 分区腾空间
        for (const auto& lp : md->partitions) {
          std::string n = android::fs_mgr::GetPartitionName(lp);
          if (n.size() > 4 && n.compare(n.size() - 4, 4, "-cow") == 0) {
            LOG("ota_apply: 删除残留 COW 分区 %s 以释放 super 空间", n.c_str());
            builder->RemovePartition(n);
          }
        }
      }
      if (!builder->ResizePartition(part, new_size)) continue;
      auto updated = builder->Export();
      if (!updated || !android::fs_mgr::UpdatePartitionTable(super, *updated, slot))
        continue;
      // 重建 dm 设备
      android::fs_mgr::DestroyLogicalPartition(pname);
      android::fs_mgr::CreateLogicalPartitionParams params;
      params.block_device = super;
      params.partition_name = pname;
      params.force_writable = true;
      std::string path;
      if (android::fs_mgr::CreateLogicalPartition(std::move(params), &path)) {
        LOG("ota_apply: 逻辑分区 %s 已扩容 %" PRIu64 " -> %" PRIu64, pname.c_str(), cur,
            new_size);
        return true;
      }
    }
    if (attempt == 0)
      LOG("ota_apply: %s 扩容空间不足,尝试清理 COW 分区后重试", pname.c_str());
  }
  ERR("ota_apply: 逻辑分区 %s 扩容到 %" PRIu64 " 失败", pname.c_str(), new_size);
  return false;
}

static void Usage(const char* argv0) {
  fprintf(stderr,
          "用法: %s --payload payload.bin [选项]\n"
          "  --staging DIR   暂存目录(默认 /sdcard/ota_apply_stage)\n"
          "  --parts a,b,c   只处理指定分区\n"
          "  --skip a,b,c    跳过指定分区(不校验也不写入)\n"
          "  --dry-run       只做基线校验,不应用\n",
          argv0);
}

static void SplitCsv(const std::string& s, std::set<std::string>* out) {
  size_t pos = 0;
  while (pos <= s.size()) {
    size_t comma = s.find(',', pos);
    std::string item = s.substr(pos, comma == std::string::npos ? comma : comma - pos);
    if (!item.empty()) out->insert(item);
    if (comma == std::string::npos) break;
    pos = comma + 1;
  }
}

int main(int argc, char** argv) {
  std::string payload_path, staging = "/sdcard/ota_apply_stage";
  std::set<std::string> parts_filter, skip_filter;
  bool dry_run = false, no_flash = false;
  for (int i = 1; i < argc; i++) {
    std::string a = argv[i];
    if (a == "--payload" && i + 1 < argc) {
      payload_path = argv[++i];
    } else if (a == "--staging" && i + 1 < argc) {
      staging = argv[++i];
    } else if (a == "--parts" && i + 1 < argc) {
      SplitCsv(argv[++i], &parts_filter);
    } else if (a == "--skip" && i + 1 < argc) {
      SplitCsv(argv[++i], &skip_filter);
    } else if (a == "--dry-run") {
      dry_run = true;
    } else if (a == "--no-flash") {
      no_flash = true;  // 应用到暂存并校验新哈希,但不写块设备(测试用)
    } else {
      Usage(argv[0]);
      return 2;
    }
  }
  if (payload_path.empty()) {
    Usage(argv[0]);
    return 2;
  }

  xz_crc32_init();  // xz-embedded 要求:任何其他 xz_* 调用之前初始化 CRC 表

  int fd = open(payload_path.c_str(), O_RDONLY);
  if (fd < 0) {
    ERR("无法打开 %s: %s", payload_path.c_str(), strerror(errno));
    return 1;
  }

  // payload 头: "CrAU" + u64 版本 + u64 manifest 长度 + (v2) u32 签名长度
  uint8_t hdr[24];
  if (pread(fd, hdr, sizeof(hdr), 0) != (ssize_t)sizeof(hdr) || memcmp(hdr, "CrAU", 4)) {
    ERR("不是有效的 payload.bin");
    return 1;
  }
  uint64_t manifest_size = 0;
  for (int i = 0; i < 8; i++) manifest_size = (manifest_size << 8) | hdr[12 + i];
  uint32_t sig_size = 0;
  for (int i = 0; i < 4; i++) sig_size = (sig_size << 8) | hdr[20 + i];
  uint64_t data_base = 24 + manifest_size + sig_size;

  std::vector<uint8_t> mbuf(manifest_size);
  if (!ReadPayloadBlob(fd, 0, 24, manifest_size, mbuf.data())) {
    ERR("读取 manifest 失败");
    return 1;
  }
  DeltaArchiveManifest ma;
  if (!ma.ParseFromArray(mbuf.data(), mbuf.size())) {
    ERR("解析 manifest 失败");
    return 1;
  }
  uint32_t bs = ma.block_size() ? ma.block_size() : 4096;
  LOG("ota_apply: 共 %d 个分区,块大小 %u", ma.partitions_size(), bs);

  // 过滤分区(--skip 优先,跳过的分区不校验也不写入)
  std::vector<const chromeos_update_engine::PartitionUpdate*> parts;
  std::vector<std::string> skipped;
  uint64_t max_part_size = 0, total_size = 0;
  for (const auto& p : ma.partitions()) {
    if (!parts_filter.empty() && !parts_filter.count(p.partition_name())) continue;
    if (skip_filter.count(p.partition_name())) {
      skipped.push_back(p.partition_name());
      continue;
    }
    parts.push_back(&p);
    max_part_size = std::max<uint64_t>(max_part_size, p.new_partition_info().size());
    total_size += p.new_partition_info().size();
  }
  for (const auto& s : skipped) LOG("ota_apply: 跳过分区 %s", s.c_str());
  if (parts.empty()) {
    ERR("没有需要处理的分区");
    return 1;
  }

  // 逻辑分区 dm 映射
  {
    std::set<std::string> names;
    for (auto* p : parts) names.insert(p->partition_name());
    MapLogicalPartitions(names);
  }

  // 校验阶段:源哈希匹配(待应用)或新哈希匹配(已刷过,续刷跳过)才允许写
  LOG("ota_apply: 校验基线(%zu 个分区)...", parts.size());
  std::vector<std::string> resolved(parts.size());
  std::vector<bool> already_done(parts.size(), false);
  bool verify_ok = true;
  for (size_t i = 0; i < parts.size(); i++) {
    const auto& p = *parts[i];
    if (!p.has_old_partition_info()) {
      // 全量替换分区:无需源,取第一个存在的候选
      auto cands = Candidates(p.partition_name());
      if (cands.empty()) {
        ERR("ota_apply: 分区 %s 找不到块设备", p.partition_name().c_str());
        verify_ok = false;
        continue;
      }
      resolved[i] = cands.front();
      continue;
    }
    uint64_t src_size = p.old_partition_info().size();
    uint64_t new_size = p.new_partition_info().size();
    std::string want_old = Hex((const uint8_t*)p.old_partition_info().hash().data(),
                               p.old_partition_info().hash().size());
    std::string want_new;
    if (!p.new_partition_info().hash().empty())
      want_new = Hex((const uint8_t*)p.new_partition_info().hash().data(),
                     p.new_partition_info().hash().size());
    bool found = false;
    for (const auto& c : Candidates(p.partition_name())) {
      int cfd = open(c.c_str(), O_RDONLY);
      if (cfd < 0) continue;
      uint8_t h[SHA256_DIGEST_LENGTH];
      bool ok = HashFdPrefix(cfd, src_size, h);
      // 源不匹配且尺寸已达新大小:再看是否已是新版本(续刷场景)
      bool is_new = false;
      if (!want_new.empty() && (!ok || Hex(h, sizeof(h)) != want_old)) {
        is_new = HashFdPrefix(cfd, new_size, h) && Hex(h, sizeof(h)) == want_new;
      }
      close(cfd);
      if (is_new) {
        resolved[i] = c;
        already_done[i] = true;
        found = true;
        break;
      }
      if (ok && Hex(h, sizeof(h)) == want_old) {
        resolved[i] = c;
        found = true;
        break;
      }
    }
    if (already_done[i])
      LOG("ota_apply: 分区 %s 已是新版本,将跳过", p.partition_name().c_str());
    if (!found) {
      ERR("ota_apply: 分区 %s 源哈希不匹配,基线不符(需要 %s)", p.partition_name().c_str(),
          want_old.substr(0, 16).c_str());
      verify_ok = false;
    }
  }
  if (!verify_ok) {
    ERR("ota_apply: 基线校验失败,未写入任何数据。该增量包要求设备处于其指定的源版本。");
    return 1;
  }
  LOG("ota_apply: 基线校验通过");
  if (dry_run) {
    for (size_t i = 0; i < parts.size(); i++)
      LOG("ota_apply: %s -> %s", parts[i]->partition_name().c_str(), resolved[i].c_str());
    return 0;
  }

  // 暂存空间检查:峰值占用 = 最大单个分区
  if (mkdir(staging.c_str(), 0755) && errno != EEXIST) {
    ERR("无法创建暂存目录 %s: %s", staging.c_str(), strerror(errno));
    return 1;
  }
  struct statvfs sv;
  if (statvfs(staging.c_str(), &sv) == 0) {
    uint64_t avail = (uint64_t)sv.f_bavail * sv.f_frsize;
    if (avail < max_part_size + (max_part_size / 10)) {
      ERR("暂存空间不足: %s 可用 %" PRIu64 " 字节,需要约 %" PRIu64, staging.c_str(), avail,
          max_part_size + max_part_size / 10);
      return 1;
    }
  }

  // 应用阶段
  uint64_t done_size = 0;
  for (size_t i = 0; i < parts.size(); i++) {
    const auto& p = *parts[i];
    const std::string& name = p.partition_name();
    uint64_t new_size = p.new_partition_info().size();
    if (already_done[i]) {
      LOG("ota_apply: [%zu/%zu] %s 已是新版本,跳过", i + 1, parts.size(), name.c_str());
      done_size += new_size;
      continue;
    }
    LOG("ota_apply: [%zu/%zu] 应用 %s ...", i + 1, parts.size(), name.c_str());

    // 目标镜像比分区大的逻辑分区需要先扩容(super 元数据 + 重建 dm)
    if (resolved[i].find("/dev/block/mapper/") == 0) {
      std::string lname = resolved[i].substr(strlen("/dev/block/mapper/"));
      if (!GrowLogicalPartition(resolved[i], lname, new_size)) return 1;
    }

    std::string stage = staging + "/" + name + ".img";
    int ofd = open(stage.c_str(), O_CREAT | O_TRUNC | O_RDWR, 0644);
    if (ofd < 0) {
      ERR("无法创建暂存文件 %s: %s", stage.c_str(), strerror(errno));
      return 1;
    }
    if (ftruncate(ofd, new_size)) {
      ERR("暂存文件分配失败(%" PRIu64 " 字节): %s", new_size, strerror(errno));
      close(ofd);
      unlink(stage.c_str());
      return 1;
    }

    int sfd = -1;
    if (p.has_old_partition_info()) {
      sfd = open(resolved[i].c_str(), O_RDONLY);
      if (sfd < 0) {
        ERR("无法打开源分区 %s", resolved[i].c_str());
        close(ofd);
        unlink(stage.c_str());
        return 1;
      }
    }

    bool ok = true;
    for (const auto& op : p.operations()) {
      if (!ApplyOp(op, fd, data_base, sfd, ofd, bs, name)) {
        ok = false;
        break;
      }
    }
    if (sfd >= 0) close(sfd);
    if (!ok) {
      close(ofd);
      unlink(stage.c_str());
      return 1;
    }

    // verity hash tree(逻辑分区才有,普通分区直接跳过)
    if (!WriteVerityTree(ofd, p, bs)) {
      close(ofd);
      unlink(stage.c_str());
      return 1;
    }
    fsync(ofd);

    // 校验新分区哈希
    if (p.has_new_partition_info() && !p.new_partition_info().hash().empty()) {
      uint8_t h[SHA256_DIGEST_LENGTH];
      lseek(ofd, 0, SEEK_SET);
      if (!HashFdPrefix(ofd, new_size, h) ||
          Hex(h, sizeof(h)) != Hex((const uint8_t*)p.new_partition_info().hash().data(),
                                   p.new_partition_info().hash().size())) {
        ERR("ota_apply: 分区 %s 新镜像哈希校验失败,未写入", name.c_str());
        close(ofd);
        if (!getenv("OTA_APPLY_KEEP_STAGE")) unlink(stage.c_str());
        return 1;
      }
    }

    if (no_flash) {
      LOG("ota_apply: %s 应用并校验通过(--no-flash,未写块设备)", name.c_str());
      close(ofd);
      if (getenv("OTA_APPLY_KEEP_STAGE"))
        LOG("ota_apply: 保留暂存文件 %s", stage.c_str());
      else
        unlink(stage.c_str());
      done_size += new_size;
      continue;
    }

    // 写入块设备
    LOG("ota_apply: 写入 %s -> %s", name.c_str(), resolved[i].c_str());
    int tfd = open(resolved[i].c_str(), O_WRONLY);
    if (tfd < 0) {
      ERR("无法打开目标分区 %s: %s", resolved[i].c_str(), strerror(errno));
      close(ofd);
      return 1;
    }
    std::vector<uint8_t> buf(kChunk);
    uint64_t d = 0;
    ok = true;
    while (d < new_size) {
      size_t want = std::min<uint64_t>(kChunk, new_size - d);
      ssize_t r = pread(ofd, buf.data(), want, d);
      if (r <= 0) { ok = false; break; }
      uint64_t w = 0;
      while (w < (uint64_t)r) {
        ssize_t wr = write(tfd, buf.data() + w, r - w);
        if (wr <= 0) { ok = false; break; }
        w += wr;
      }
      if (!ok) break;
      d += r;
    }
    fsync(tfd);
    close(tfd);
    close(ofd);
    if (!ok) {
      ERR("ota_apply: 写入分区 %s 失败(已写 %" PRIu64 "/%" PRIu64 " 字节): %s", name.c_str(),
          d, new_size, strerror(errno));
      ERR("ota_apply: 已校验的完整镜像保留在 %s,可手动 dd 恢复", stage.c_str());
      return 1;
    }
    unlink(stage.c_str());

    done_size += new_size;
    LOG("ota_apply: 进度 %" PRIu64 "%%", total_size ? done_size * 100 / total_size : 100);
  }

  LOG("ota_apply: 全部完成,共写入 %zu 个分区", parts.size());
  close(fd);
  return 0;
}
