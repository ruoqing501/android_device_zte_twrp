#include <cctype>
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
#include <BootControlClient.h>
#include <liblp/builder.h>
#include <openssl/err.h>
#include <openssl/evp.h>
#include <openssl/pem.h>
#include <openssl/rsa.h>
#include <verity/hash_tree_builder.h>
#include <fs_mgr_dm_linear.h>
#include <liblp/liblp.h>
#include <xz.h>
#include <lz4.h>
#include <lz4hc.h>

#include "bsdiff/bspatch.h"
#include "update_metadata.pb.h"
#include "lz4diff.pb.h"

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
  std::vector<std::pair<uint64_t, uint64_t>> extents_;
  uint64_t total_;
  size_t idx_ = 0;
  uint64_t in_ext_ = 0;
};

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

static bool ParseSha256Hex(std::string value, std::string* normalized) {
  if (value.size() != SHA256_DIGEST_LENGTH * 2) return false;
  for (char& c : value) {
    if (!std::isxdigit(static_cast<unsigned char>(c))) return false;
    c = std::tolower(static_cast<unsigned char>(c));
  }
  *normalized = std::move(value);
  return true;
}

static bool HashFdRanges(int fd, const std::vector<std::pair<uint64_t, uint64_t>>& ranges,
                         uint8_t out[SHA256_DIGEST_LENGTH]) {
  SHA256_CTX ctx;
  SHA256_Init(&ctx);
  std::vector<uint8_t> buf(kChunk);
  for (const auto& range : ranges) {
    uint64_t done = 0;
    while (done < range.second) {
      size_t want = std::min<uint64_t>(kChunk, range.second - done);
      ssize_t r = pread(fd, buf.data(), want, range.first + done);
      if (r <= 0) return false;
      SHA256_Update(&ctx, buf.data(), r);
      done += r;
    }
  }
  SHA256_Final(out, &ctx);
  return true;
}

using EvpKey = std::unique_ptr<EVP_PKEY, decltype(&EVP_PKEY_free)>;

static bool LoadTrustedKeys(const std::string& path, std::vector<EvpKey>* keys) {
  std::unique_ptr<BIO, decltype(&BIO_free)> bio(BIO_new_file(path.c_str(), "r"), BIO_free);
  if (!bio) {
    ERR("无法读取受信 OTA 公钥 %s", path.c_str());
    return false;
  }
  while (true) {
    EVP_PKEY* raw = PEM_read_bio_PUBKEY(bio.get(), nullptr, nullptr, nullptr);
    if (!raw) break;
    keys->emplace_back(raw, EVP_PKEY_free);
  }
  ERR_clear_error();
  if (keys->empty()) {
    ERR("受信 OTA 公钥文件为空或格式错误: %s", path.c_str());
    return false;
  }
  return true;
}

static bool VerifySignatureBlob(const std::vector<uint8_t>& blob,
                                const uint8_t hash[SHA256_DIGEST_LENGTH],
                                const std::vector<EvpKey>& keys) {
  chromeos_update_engine::Signatures signatures;
  if (!signatures.ParseFromArray(blob.data(), blob.size()) || signatures.signatures_size() == 0) {
    ERR("payload 签名块为空或无法解析");
    return false;
  }
  for (const auto& signature : signatures.signatures()) {
    if (signature.has_unpadded_signature_size() &&
        signature.unpadded_signature_size() > signature.data().size()) {
      ERR("payload 签名长度字段异常");
      return false;
    }
    size_t sig_size = signature.has_unpadded_signature_size()
                          ? signature.unpadded_signature_size()
                          : signature.data().size();
    const auto* sig = reinterpret_cast<const uint8_t*>(signature.data().data());
    for (const auto& key : keys) {
      std::unique_ptr<EVP_PKEY_CTX, decltype(&EVP_PKEY_CTX_free)> ctx(
          EVP_PKEY_CTX_new(key.get(), nullptr), EVP_PKEY_CTX_free);
      if (!ctx || EVP_PKEY_verify_init(ctx.get()) <= 0 ||
          EVP_PKEY_CTX_set_signature_md(ctx.get(), EVP_sha256()) <= 0) {
        continue;
      }
      if (EVP_PKEY_base_id(key.get()) == EVP_PKEY_RSA &&
          EVP_PKEY_CTX_set_rsa_padding(ctx.get(), RSA_PKCS1_PADDING) <= 0) {
        continue;
      }
      int rc = EVP_PKEY_verify(ctx.get(), sig, sig_size, hash, SHA256_DIGEST_LENGTH);
      if (rc == 1) return true;
      ERR_clear_error();
    }
  }
  return false;
}

static bool VerifyPayloadSignatures(int fd, uint64_t file_size, uint64_t metadata_size,
                                    uint32_t metadata_sig_size, uint64_t data_base,
                                    const DeltaArchiveManifest& manifest,
                                    const std::string& key_path, bool* authenticated) {
  *authenticated = false;
  std::vector<EvpKey> keys;
  if (!LoadTrustedKeys(key_path, &keys)) return false;
  if (!manifest.has_signatures_offset() && !manifest.has_signatures_size()) {
    LOG("ota_apply: payload 无内嵌签名，将要求包外 SHA-256 校验");
    return true;
  }
  if (!manifest.has_signatures_offset() || !manifest.has_signatures_size() ||
      manifest.signatures_size() == 0 || manifest.signatures_size() > 16 * 1024 * 1024 ||
      metadata_sig_size > 16 * 1024 * 1024) {
    ERR("payload 签名字段缺失或长度异常");
    return false;
  }
  if (manifest.signatures_offset() > file_size || data_base > file_size ||
      manifest.signatures_offset() > file_size - data_base) {
    ERR("payload 签名偏移超出文件");
    return false;
  }
  uint64_t signature_offset = data_base + manifest.signatures_offset();
  if (manifest.signatures_size() != file_size - signature_offset) {
    ERR("payload 签名偏移/长度与文件大小不符");
    return false;
  }
  uint8_t payload_hash[SHA256_DIGEST_LENGTH];
  if (!HashFdRanges(fd,
                    {{0, metadata_size}, {data_base, signature_offset - data_base}},
                    payload_hash)) {
    ERR("计算 payload 签名哈希失败");
    return false;
  }
  std::vector<uint8_t> signature_blob(manifest.signatures_size());
  if (!ReadPayloadBlob(fd, 0, signature_offset, signature_blob.size(), signature_blob.data()) ||
      !VerifySignatureBlob(signature_blob, payload_hash, keys)) {
    ERR("payload 数据签名验证失败，拒绝处理该包");
    return false;
  }
  if (metadata_sig_size > 0) {
    uint8_t metadata_hash[SHA256_DIGEST_LENGTH];
    std::vector<uint8_t> metadata_signature(metadata_sig_size);
    if (!HashFdPrefix(fd, metadata_size, metadata_hash) ||
        !ReadPayloadBlob(fd, 0, metadata_size, metadata_signature.size(),
                         metadata_signature.data()) ||
        !VerifySignatureBlob(metadata_signature, metadata_hash, keys)) {
      ERR("payload 元数据签名验证失败，拒绝处理该包");
      return false;
    }
  }
  LOG("ota_apply: payload 签名验证通过（%s）", key_path.c_str());
  *authenticated = true;
  return true;
}

// ---- LZ4DIFF_BSDIFF:EROFS 压缩分区的 lz4 差分 ----
// 语义移植自 system/update_engine/lz4diff/lz4patch.cc:源/目标是按块 lz4
// 压缩的文件系统镜像,差分在解压域做(bsdiff),再把结果按 dst_info 逐块
// 重新压缩写回;postfix_bspatch 用于修正重压缩与官方 mkfs.erofs 输出的差异。

static bool Lz4TryDecompress(
    const uint8_t* data, size_t size,
    const RepeatedPtrField<chromeos_update_engine::CompressedBlockInfo>& blocks,
    bool zero_padding, std::vector<uint8_t>* out, const std::string& part) {
  if (blocks.empty()) return false;
  uint64_t expect_uoff = 0, ctotal = 0, utotal = 0;
  for (const auto& b : blocks) {
    if (b.uncompressed_offset() != expect_uoff) {
      ERR("分区 %s lz4diff 块信息不连续", part.c_str());
      return false;
    }
    expect_uoff += b.uncompressed_length();
    utotal += b.uncompressed_length();
    ctotal += b.compressed_length();
  }
  if (size != ctotal) {
    ERR("分区 %s lz4diff 源数据长度不符: 需要 %" PRIu64 " 实际 %zu", part.c_str(),
        ctotal, size);
    return false;
  }
  out->resize(utotal);
  uint64_t coff = 0;
  uint8_t* op = out->data();
  for (const auto& b : blocks) {
    const uint8_t* cluster = data + coff;
    uint64_t clen = b.compressed_length(), ulen = b.uncompressed_length();
    if (clen == ulen) {  // 未压缩块
      memcpy(op, cluster, ulen);
    } else if (clen < ulen) {
      uint64_t margin = 0;
      if (zero_padding) {
        while (margin < std::min<uint64_t>(4096, clen) && cluster[margin] == 0) margin++;
      }
      int r = LZ4_decompress_safe_partial(reinterpret_cast<const char*>(cluster + margin),
                                          reinterpret_cast<char*>(op), (int)(clen - margin),
                                          (int)ulen, (int)ulen);
      if (r < 0 || (uint64_t)r != ulen) {
        ERR("分区 %s lz4 解压失败: %d", part.c_str(), r);
        return false;
      }
    } else {
      ERR("分区 %s lz4diff 块长度异常(压缩后大于原始)", part.c_str());
      return false;
    }
    op += ulen;
    coff += clen;
  }
  return true;
}

static bool Lz4TryCompress(const std::vector<uint8_t>& blob,
                           const chromeos_update_engine::CompressionInfo& info,
                           ExtentWriter& writer, const std::string& part) {
  const auto& blocks = info.block_info();
  uint64_t expect_uoff = 0, utotal = 0;
  for (const auto& b : blocks) {
    if (b.uncompressed_offset() != expect_uoff) {
      ERR("分区 %s lz4diff 目标块信息不连续", part.c_str());
      return false;
    }
    expect_uoff += b.uncompressed_length();
    utotal += b.uncompressed_length();
  }
  if (utotal > blob.size()) {
    ERR("分区 %s lz4diff 解压后长度不足: %" PRIu64 " > %zu", part.c_str(), utotal,
        blob.size());
    return false;
  }

  LZ4_streamHC_t* hc = LZ4_createStreamHC();
  if (!hc) return false;

  // 压缩输出按块回调(每块恰好 compressed_length 字节),带 postfix 修正
  size_t blk_idx = 0;
  bool ok = true;
  auto emit = [&](const uint8_t* d, size_t n) -> bool {
    if (blk_idx < (size_t)blocks.size()) {
      const auto& bi = blocks.Get(blk_idx++);
      if (n != (size_t)bi.compressed_length()) return false;
      if (!bi.postfix_bspatch().empty()) {
        if (!bi.sha256_hash().empty()) {
          uint8_t h[SHA256_DIGEST_LENGTH];
          SHA256(d, n, h);
          if (Hex(h, sizeof(h)) !=
              Hex(reinterpret_cast<const uint8_t*>(bi.sha256_hash().data()),
                  bi.sha256_hash().size())) {
            ERR("分区 %s 第 %zu 块重压缩结果与官方不一致且无 postfix 匹配(lz4 版本差异?)",
                part.c_str(), blk_idx - 1);
            return false;
          }
        }
        std::vector<uint8_t> fixed;
        int rc = bsdiff::bspatch(
            d, n, reinterpret_cast<const uint8_t*>(bi.postfix_bspatch().data()),
            bi.postfix_bspatch().size(),
            [&fixed](const uint8_t* data, size_t size) -> size_t {
              fixed.insert(fixed.end(), data, data + size);
              return size;
            });
        if (rc != 0) {
          ERR("分区 %s 第 %zu 块 postfix 修正失败: rc=%d", part.c_str(), blk_idx - 1, rc);
          return false;
        }
        return writer.Write(fixed.data(), fixed.size());
      }
    }
    return writer.Write(d, n);
  };

  std::vector<uint8_t> buf;
  for (const auto& b : blocks) {
    const char* ublock = reinterpret_cast<const char*>(blob.data()) + b.uncompressed_offset();
    uint64_t clen = b.compressed_length(), ulen = b.uncompressed_length();
    if (clen >= ulen) {  // 未压缩块原样写
      if (clen != ulen || !emit(reinterpret_cast<const uint8_t*>(ublock), ulen)) {
        ok = false;
        break;
      }
      continue;
    }
    buf.resize(clen);
    // 与 update_engine 一致:故意传剩余全部长度,让压缩器可以用后面的数据收尾
    // (避免为凑结尾插入字面量而改变输出);int 截断只影响 >2GB 的极端情况
    int src_size = (int)std::min<uint64_t>(blob.size() - b.uncompressed_offset(), INT32_MAX);
    int ret = 0;
    switch (info.algo().type()) {
      case chromeos_update_engine::CompressionAlgorithm::LZ4HC:
        ret = LZ4_compress_HC_destSize(hc, ublock, reinterpret_cast<char*>(buf.data()),
                                       &src_size, (int)clen, info.algo().level());
        break;
      case chromeos_update_engine::CompressionAlgorithm::LZ4:
        ret = LZ4_compress_destSize(ublock, reinterpret_cast<char*>(buf.data()),
                                    &src_size, (int)clen);
        break;
      default:
        ERR("分区 %s 未知 lz4diff 压缩算法 %d", part.c_str(), (int)info.algo().type());
        break;
    }
    if (ret <= 0 || (uint64_t)ret > clen) {
      ERR("分区 %s lz4 重压缩失败: %d", part.c_str(), ret);
      ok = false;
      break;
    }
    if ((uint64_t)ret < clen) {
      if (info.zero_padding_enabled()) {
        memmove(buf.data() + (clen - ret), buf.data(), ret);
        memset(buf.data(), 0, clen - ret);
      } else {
        memset(buf.data() + ret, 0, clen - ret);
      }
    }
    if (!emit(buf.data(), clen)) {
      ok = false;
      break;
    }
  }
  LZ4_freeStreamHC(hc);
  // 尾部未被块信息覆盖的数据原样透传(与上游一致;正常为 0 字节)
  if (ok && utotal < blob.size() && !emit(blob.data() + utotal, blob.size() - utotal))
    ok = false;
  return ok;
}

static bool Lz4diffBsdiff(const std::vector<uint8_t>& src_raw,
                          const std::vector<uint8_t>& patch, ExtentWriter& writer,
                          const std::string& part) {
  // 布局:magic(7) version(4,BE) pb_size(4,BE) [1 字节填充] pb_header inner_patch
  if (patch.size() < 16 || memcmp(patch.data(), "LZ4DIFF", 7)) {
    ERR("分区 %s 不是有效的 lz4diff 补丁", part.c_str());
    return false;
  }
  uint32_t version = 0, pb_size = 0;
  for (int i = 0; i < 4; i++) version = (version << 8) | patch[7 + i];
  for (int i = 0; i < 4; i++) pb_size = (pb_size << 8) | patch[11 + i];
  if (version != 1 || (uint64_t)16 + pb_size > patch.size()) {
    ERR("分区 %s lz4diff 版本/头长度异常", part.c_str());
    return false;
  }
  chromeos_update_engine::Lz4diffHeader hdr;
  if (!hdr.ParseFromArray(patch.data() + 16, pb_size)) {
    ERR("分区 %s lz4diff 头解析失败", part.c_str());
    return false;
  }
  if (hdr.inner_type() != chromeos_update_engine::BSDIFF) {
    ERR("分区 %s lz4diff 内层为 PUFFDIFF,暂不支持", part.c_str());
    return false;
  }
  std::vector<uint8_t> src_dec;
  if (!Lz4TryDecompress(src_raw.data(), src_raw.size(), hdr.src_info().block_info(),
                        hdr.src_info().zero_padding_enabled(), &src_dec, part))
    return false;
  std::vector<uint8_t> dst_dec;
  uint64_t dst_size = 0;
  for (const auto& b : hdr.dst_info().block_info()) dst_size += b.uncompressed_length();
  dst_dec.reserve(dst_size);
  const uint8_t* inner = patch.data() + 16 + pb_size;
  size_t inner_len = patch.size() - 16 - pb_size;
  int rc = bsdiff::bspatch(src_dec.data(), src_dec.size(), inner, inner_len,
                           [&dst_dec](const uint8_t* d, size_t n) -> size_t {
                             dst_dec.insert(dst_dec.end(), d, d + n);
                             return n;
                           });
  if (rc != 0) {
    ERR("分区 %s lz4diff 内层 bsdiff 失败: rc=%d", part.c_str(), rc);
    return false;
  }
  return Lz4TryCompress(dst_dec, hdr.dst_info(), writer, part);
}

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
          if (req.in_pos == req.in_size) break;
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

      ExtentReader reader(src_fd, op.src_extents(), bs);
      std::vector<uint8_t> old_data(reader.Total());
      if (!reader.Read(old_data.data(), old_data.size())) return false;

      std::vector<uint8_t> patch(op.data_length());
      if (!ReadPayloadBlob(payload_fd, data_base, op.data_offset(), op.data_length(),
                           patch.data()))
        return false;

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
    case chromeos_update_engine::InstallOperation_Type_LZ4DIFF_BSDIFF: {
      ExtentReader reader(src_fd, op.src_extents(), bs);
      std::vector<uint8_t> src_raw(reader.Total());
      if (!reader.Read(src_raw.data(), src_raw.size())) return false;
      std::vector<uint8_t> patch(op.data_length());
      if (!ReadPayloadBlob(payload_fd, data_base, op.data_offset(), op.data_length(),
                           patch.data()))
        return false;
      if (!Lz4diffBsdiff(src_raw, patch, writer, part)) return false;
      if (writer.Written() != writer.Total()) {
        ERR("分区 %s lz4diff 输出长度不符: %" PRIu64 " != %" PRIu64, part.c_str(),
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

// 活动槽后缀("a"/"b",取不到返回空);src 记录判定来源,用于日志与交叉校验
static std::string ActiveSlotSuffix(const char** src) {
  std::string s = android::base::GetProperty("ro.boot.slot_suffix", "");
  if (!s.empty()) {
    *src = "ro.boot.slot_suffix";
  } else {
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
        *src = f;
        break;
      }
    }
  }
  if (!s.empty() && s[0] == '_') s = s.substr(1);
  return (s == "a" || s == "b") ? s : "";
}

// bootctrl HAL 报告的活动槽(bootloader 元数据,bootloader 实际按它选槽,
// 与内核传参相互独立);HAL 不可用或值异常时返回空
static std::string HalSlotSuffix() {
  const auto bc = android::hal::BootControlClient::WaitForService();
  if (!bc) return "";
  int32_t s = bc->GetCurrentSlot();
  return s == 0 ? "a" : s == 1 ? "b" : "";
}

// 当前槽位("a"/"b",可能为空)与目标槽位;官方 A/B 语义:从活动槽读源,写非活动槽
static std::string g_active, g_target;

static std::vector<std::string> CandidatesFor(const std::string& name,
                                              const std::string& slot) {
  static const char* kPrefixes[] = {"/dev/block/bootdevice/by-name/", "/dev/block/by-name/",
                                    "/dev/block/mapper/"};
  std::vector<std::string> out;
  std::set<std::string> seen;
  auto add = [&](const std::string& p) {
    if (!seen.count(p) && access(p.c_str(), F_OK) == 0) {
      seen.insert(p);
      out.push_back(p);
    }
  };
  std::string full = slot.empty() ? name : name + "_" + slot;
  for (const char* pre : kPrefixes) add(std::string(pre) + full);
  return out;
}

// 源设备候选:活动槽分区
static std::vector<std::string> SourceCandidates(const std::string& name) {
  return CandidatesFor(name, g_active);
}

// 目标设备:非活动槽分区
static std::string TargetDevice(const std::string& name) {
  auto cands = CandidatesFor(name, g_target);
  return cands.empty() ? "" : cands.front();
}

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

static bool GrowLogicalPartition(const std::string& mapper_path, const std::string& pname,
                                 uint64_t new_size) {
  int fd = open(mapper_path.c_str(), O_RDONLY);
  if (fd < 0) return true;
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
          "  --staging DIR      暂存目录(默认 /sdcard/ota_apply_stage)\n"
          "  --parts a,b,c      只处理指定分区\n"
          "  --skip a,b,c       跳过指定分区(不校验也不写入)\n"
          "  --skip-verify a,b  跳过基线校验(仍写入,源不对时依赖写入前哈希兜底)\n"
          "  --skip-flash a,b   跳过写入(仍参与基线校验)\n"
          "  --target-slot S    目标槽位 a|b|active|inactive(默认 inactive,与官方一致)\n"
          "  --active-slot S    显式指定活动槽 a|b(跳过自动判定与交叉校验)\n"
          "  --expected-sha256 H  校验完整 payload.bin 的 SHA-256(包外可信摘要)\n"
          "  --trusted-key FILE  用于 payload 验签的受信 PEM 公钥\n"
          "                      默认查找 /persist/twrp/ota_payload_pubkey.pem 和\n"
          "                      /twres/ota_payload_pubkey.pem\n"
          "  --dry-run          只做身份与基线校验,不应用\n",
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
  std::string target_req = "inactive", active_req;
  std::string expected_sha256, trusted_key;
  std::set<std::string> parts_filter, skip_filter, skip_verify, skip_flash;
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
    } else if (a == "--skip-verify" && i + 1 < argc) {
      SplitCsv(argv[++i], &skip_verify);
    } else if (a == "--skip-flash" && i + 1 < argc) {
      SplitCsv(argv[++i], &skip_flash);
    } else if (a == "--target-slot" && i + 1 < argc) {
      target_req = argv[++i];
    } else if (a == "--active-slot" && i + 1 < argc) {
      active_req = argv[++i];
    } else if (a == "--expected-sha256" && i + 1 < argc) {
      expected_sha256 = argv[++i];
    } else if (a == "--trusted-key" && i + 1 < argc) {
      trusted_key = argv[++i];
    } else if (a == "--dry-run") {
      dry_run = true;
    } else if (a == "--no-flash") {
      no_flash = true;
    } else {
      Usage(argv[0]);
      return 2;
    }
  }
  if (payload_path.empty()) {
    Usage(argv[0]);
    return 2;
  }
  if (!expected_sha256.empty() && !ParseSha256Hex(expected_sha256, &expected_sha256)) {
    ERR("--expected-sha256 必须是 64 位十六进制 SHA-256");
    return 2;
  }
  if (trusted_key.empty()) {
    for (const char* path : {"/persist/twrp/ota_payload_pubkey.pem",
                             "/twres/ota_payload_pubkey.pem"}) {
      if (access(path, R_OK) == 0) {
        trusted_key = path;
        break;
      }
    }
  }
  if (expected_sha256.empty() && trusted_key.empty()) {
    ERR("缺少可信校验：请提供 --expected-sha256，或安装受信 OTA 公钥");
    ERR("公钥路径: /persist/twrp/ota_payload_pubkey.pem");
    return 1;
  }

  // --skip 等价于同时跳过校验与写入
  for (const auto& s : skip_filter) {
    skip_verify.insert(s);
    skip_flash.insert(s);
  }

  // 槽位判定:内核传参(属性/proc)与 bootctrl HAL 双源交叉校验。
  // 两者不一致(如切槽后未重启 recovery)时判定结果不可信,宁可拒绝刷入
  // 也不冒把增量写进活动槽的风险
  const char* det_src = "无";
  std::string detected = ActiveSlotSuffix(&det_src);
  std::string hal = HalSlotSuffix();
  LOG("ota_apply: 槽位判定: 内核传参=_%s(来源 %s),bootctrl=_%s",
      detected.empty() ? "?" : detected.c_str(), det_src, hal.empty() ? "?" : hal.c_str());
  if (!active_req.empty()) {
    if (active_req != "a" && active_req != "b") {
      Usage(argv[0]);
      return 2;
    }
    if (!detected.empty() && detected != active_req)
      ERR("ota_apply: 警告: 内核传参活动槽 _%s 与 --active-slot _%s 不一致,按命令行指定继续",
          detected.c_str(), active_req.c_str());
    if (!hal.empty() && hal != active_req)
      ERR("ota_apply: 警告: bootctrl 活动槽 _%s 与 --active-slot _%s 不一致,按命令行指定继续",
          hal.c_str(), active_req.c_str());
    g_active = active_req;
  } else {
    if (!detected.empty() && !hal.empty() && detected != hal) {
      ERR("ota_apply: 槽位状态不一致: 内核传参活动槽 _%s(来源 %s),bootctrl 报告 _%s。",
          detected.c_str(), det_src, hal.c_str());
      ERR("ota_apply: 通常是切槽后未重启 recovery 所致;已拒绝刷入,未写入任何数据。");
      ERR("ota_apply: 请重启 recovery 使两者一致后再刷;确认无误也可用 --active-slot 显式指定。");
      return 1;
    }
    g_active = !detected.empty() ? detected : hal;
  }
  if (target_req == "active") {
    g_target = g_active;
  } else if (target_req == "inactive") {
    if (g_active.empty()) {
      ERR("无法确定当前槽位,--target-slot inactive 不可用;请显式指定 a/b");
      return 2;
    }
    g_target = g_active == "a" ? "b" : "a";
  } else if (target_req == "a" || target_req == "b") {
    g_target = target_req;
  } else {
    Usage(argv[0]);
    return 2;
  }
  if (!g_active.empty())
    LOG("ota_apply: 当前槽位 _%s,目标槽位 _%s%s", g_active.c_str(), g_target.c_str(),
        g_target == g_active ? "(原地模式)" : "(官方 A/B 方式,写非活动槽)");

  xz_crc32_init();

  int fd = open(payload_path.c_str(), O_RDONLY);
  if (fd < 0) {
    ERR("无法打开 %s: %s", payload_path.c_str(), strerror(errno));
    return 1;
  }

  struct stat payload_stat;
  if (fstat(fd, &payload_stat) != 0 || payload_stat.st_size < 24) {
    ERR("无法取得 payload 大小或文件过短");
    return 1;
  }
  uint64_t payload_size = payload_stat.st_size;
  uint8_t hdr[24];
  if (pread(fd, hdr, sizeof(hdr), 0) != (ssize_t)sizeof(hdr) || memcmp(hdr, "CrAU", 4)) {
    ERR("不是有效的 payload.bin");
    return 1;
  }
  uint64_t major_version = 0;
  for (int i = 0; i < 8; i++) major_version = (major_version << 8) | hdr[4 + i];
  if (major_version != 2) {
    ERR("不支持的 payload 主版本: %" PRIu64, major_version);
    return 1;
  }
  uint64_t manifest_size = 0;
  for (int i = 0; i < 8; i++) manifest_size = (manifest_size << 8) | hdr[12 + i];
  uint32_t sig_size = 0;
  for (int i = 0; i < 4; i++) sig_size = (sig_size << 8) | hdr[20 + i];
  if (manifest_size > 64 * 1024 * 1024 || manifest_size > payload_size - 24) {
    ERR("manifest 长度超出文件或超过 64 MiB 安全上限");
    return 1;
  }
  uint64_t metadata_size = 24 + manifest_size;
  if (sig_size > payload_size - metadata_size) {
    ERR("元数据签名长度超出文件");
    return 1;
  }
  uint64_t data_base = metadata_size + sig_size;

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
  bool authenticated = false;
  if (!expected_sha256.empty()) {
    uint8_t actual[SHA256_DIGEST_LENGTH];
    std::string actual_hex;
    if (HashFdPrefix(fd, payload_size, actual))
      actual_hex = Hex(actual, sizeof(actual));
    if (actual_hex != expected_sha256) {
      ERR("完整 payload SHA-256 不匹配，拒绝处理该包");
      return 1;
    }
    LOG("ota_apply: 包外 SHA-256 校验通过");
    authenticated = true;
  }
  if (!trusted_key.empty()) {
    bool signature_authenticated = false;
    if (!VerifyPayloadSignatures(fd, payload_size, metadata_size, sig_size, data_base, ma,
                                 trusted_key, &signature_authenticated)) {
      return 1;
    }
    authenticated = authenticated || signature_authenticated;
  }
  if (!authenticated) {
    ERR("payload 无可用受信签名；请提供正确的 --expected-sha256 后重试");
    return 1;
  }
  for (const auto& p : ma.partitions()) {
    const std::string& name = p.partition_name();
    bool valid_name = !name.empty() && name != "." && name != "..";
    for (unsigned char c : name) {
      if (!std::isalnum(c) && c != '-' && c != '_' && c != '.') valid_name = false;
    }
    if (!valid_name || !p.has_new_partition_info() || p.new_partition_info().size() == 0 ||
        p.new_partition_info().hash().size() != SHA256_DIGEST_LENGTH ||
        (p.has_old_partition_info() &&
         p.old_partition_info().hash().size() != SHA256_DIGEST_LENGTH)) {
      ERR("manifest 分区信息不完整或不安全: %s", name.c_str());
      return 1;
    }
  }
  uint32_t bs = ma.block_size() ? ma.block_size() : 4096;
  LOG("ota_apply: 共 %d 个分区,块大小 %u", ma.partitions_size(), bs);

  std::vector<const chromeos_update_engine::PartitionUpdate*> parts;
  std::vector<std::string> skipped, skipped_flash;
  uint64_t max_part_size = 0, total_size = 0;
  for (const auto& p : ma.partitions()) {
    const std::string& name = p.partition_name();
    if (!parts_filter.empty() && !parts_filter.count(name)) continue;
    if (skip_verify.count(name) && skip_flash.count(name)) {
      skipped.push_back(name);
      continue;
    }
    parts.push_back(&p);
    if (skip_flash.count(name)) continue;  // 只校验不写入,不占暂存空间与进度
    max_part_size = std::max<uint64_t>(max_part_size, p.new_partition_info().size());
    total_size += p.new_partition_info().size();
  }
  for (const auto& s : skipped) LOG("ota_apply: 跳过分区 %s", s.c_str());
  if (parts.empty()) {
    ERR("没有需要处理的分区");
    return 1;
  }

  {
    std::set<std::string> names;
    for (auto* p : parts) names.insert(p->partition_name());
    MapLogicalPartitions(names);
  }

  LOG("ota_apply: 校验基线(%zu 个分区,源=槽位 _%s)...", parts.size(),
      g_active.empty() ? "?" : g_active.c_str());
  std::vector<std::string> src_dev(parts.size()), tgt_dev(parts.size());
  std::vector<bool> already_done(parts.size(), false);
  std::set<std::string> skipv_nosrc;  // 跳过校验且找不到官方源(构造必失败)的分区
  bool verify_ok = true;
  for (size_t i = 0; i < parts.size(); i++) {
    const auto& p = *parts[i];
    const std::string& name = p.partition_name();
    bool skipv = skip_verify.count(name), skipf = skip_flash.count(name);
    uint64_t new_size = p.new_partition_info().size();

    if (!skipf) {
      tgt_dev[i] = TargetDevice(name);
      if (tgt_dev[i].empty()) {
        ERR("ota_apply: 目标分区 %s_%s 不存在", name.c_str(), g_target.c_str());
        verify_ok = false;
        continue;
      }
      // 续刷:目标已是新版本则跳过(无需基线校验)
      if (p.has_new_partition_info() && !p.new_partition_info().hash().empty()) {
        std::string want_new = Hex((const uint8_t*)p.new_partition_info().hash().data(),
                                   p.new_partition_info().hash().size());
        int tfd = open(tgt_dev[i].c_str(), O_RDONLY);
        if (tfd >= 0) {
          uint8_t h[SHA256_DIGEST_LENGTH];
          bool is_new = HashFdPrefix(tfd, new_size, h) && Hex(h, sizeof(h)) == want_new;
          close(tfd);
          if (is_new) {
            already_done[i] = true;
            LOG("ota_apply: 分区 %s 目标已是新版本,将跳过", name.c_str());
            continue;
          }
        }
      }
    }

    if (!p.has_old_partition_info()) continue;  // 全量分区无需基线校验

    uint64_t src_size = p.old_partition_info().size();
    std::string want_old = Hex((const uint8_t*)p.old_partition_info().hash().data(),
                               p.old_partition_info().hash().size());
    auto src_cands = SourceCandidates(name);
    if (skipv) {
      // 跳过校验但仍写入:bsdiff/SOURCE_COPY 的结果取决于源内容,尽量挑内容
      // 匹配官方源版本的副本当源——活动槽被改过(TWRP、--disable-verity 等)
      // 时,目标槽往往还是官方旧版;两个槽都配不上时,依赖源的操作必然构造
      // 失败(写入时跳过该分区),记录下来以便提前处理关联分区
      bool matched = false;
      for (const auto& c : src_cands) {
        int cfd = open(c.c_str(), O_RDONLY);
        if (cfd < 0) continue;
        uint8_t h[SHA256_DIGEST_LENGTH];
        bool ok = HashFdPrefix(cfd, src_size, h);
        close(cfd);
        if (ok && Hex(h, sizeof(h)) == want_old) {
          src_dev[i] = c;
          matched = true;
          break;
        }
      }
      if (!matched && !tgt_dev[i].empty()) {
        int tfd = open(tgt_dev[i].c_str(), O_RDONLY);
        if (tfd >= 0) {
          uint8_t h[SHA256_DIGEST_LENGTH];
          bool ok = HashFdPrefix(tfd, src_size, h);
          close(tfd);
          if (ok && Hex(h, sizeof(h)) == want_old) {
            src_dev[i] = tgt_dev[i];
            matched = true;
            LOG("ota_apply: 分区 %s 活动槽源已修改,改用目标槽 _%s 的副本作增量源",
                name.c_str(), g_target.c_str());
          }
        }
      }
      if (!matched) {
        if (!src_cands.empty()) src_dev[i] = src_cands.front();
        for (const auto& op : p.operations()) {
          if (op.type() == chromeos_update_engine::InstallOperation_Type_SOURCE_COPY ||
              op.type() == chromeos_update_engine::InstallOperation_Type_BROTLI_BSDIFF ||
              op.type() == chromeos_update_engine::InstallOperation_Type_LZ4DIFF_BSDIFF) {
            skipv_nosrc.insert(name);
            break;
          }
        }
      }
      LOG("ota_apply: 分区 %s 按设置跳过基线校验", name.c_str());
      continue;
    }
    bool found = false;
    for (const auto& c : src_cands) {
      int cfd = open(c.c_str(), O_RDONLY);
      if (cfd < 0) continue;
      uint8_t h[SHA256_DIGEST_LENGTH];
      bool ok = HashFdPrefix(cfd, src_size, h);
      close(cfd);
      if (ok && Hex(h, sizeof(h)) == want_old) {
        src_dev[i] = c;
        found = true;
        break;
      }
    }
    if (!found) {
      ERR("ota_apply: 分区 %s 源哈希不匹配,基线不符(需要 %s)", name.c_str(),
          want_old.substr(0, 16).c_str());
      verify_ok = false;
    }
  }
  if (!verify_ok) {
    ERR("ota_apply: 基线校验失败,未写入任何数据。该增量包要求设备处于其指定的源版本。");
    return 1;
  }
  LOG("ota_apply: 基线校验通过");

  // recovery 保留旧版时 vendor_boot 必须一并保留:recovery 的 AVB 验证链挂在
  // vendor_boot 上,旧 rec 配新 vendor_boot 会在进 recovery 时卡 AVB 验证。
  // 必须在刷写开始前处理(分区顺序不定,vendor_boot 可能先刷)
  if (skipv_nosrc.count("recovery") || skip_flash.count("recovery")) {
    for (size_t i = 0; i < parts.size(); i++) {
      if (parts[i]->partition_name() != "vendor_boot") continue;
      if (skip_flash.count("vendor_boot")) break;
      if (already_done[i]) {
        ERR("ota_apply: 警告: recovery 将保留旧版,但目标槽 vendor_boot 已是新版本,"
            "进 recovery 可能卡 AVB 验证");
        break;
      }
      LOG("ota_apply: recovery 将保留旧版,为保持 AVB 链一致,vendor_boot 一并跳过");
      skip_flash.insert("vendor_boot");
      total_size -= parts[i]->new_partition_info().size();
      break;
    }
  }
  if (dry_run) {
    for (size_t i = 0; i < parts.size(); i++) {
      const auto& name = parts[i]->partition_name();
      if (already_done[i])
        LOG("ota_apply: %s 已是新版本", name.c_str());
      else if (skip_flash.count(name))
        LOG("ota_apply: %s 源=%s(按设置不写入)", name.c_str(),
            src_dev[i].empty() ? "-" : src_dev[i].c_str());
      else
        LOG("ota_apply: %s %s -> %s", name.c_str(),
            src_dev[i].empty() ? "-" : src_dev[i].c_str(), tgt_dev[i].c_str());
    }
    return 0;
  }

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

  uint64_t done_size = 0;
  for (size_t i = 0; i < parts.size(); i++) {
    const auto& p = *parts[i];
    const std::string& name = p.partition_name();
    uint64_t new_size = p.new_partition_info().size();
    if (skip_flash.count(name)) {
      LOG("ota_apply: [%zu/%zu] %s 按设置跳过写入", i + 1, parts.size(), name.c_str());
      continue;
    }
    if (already_done[i]) {
      LOG("ota_apply: [%zu/%zu] %s 已是新版本,跳过", i + 1, parts.size(), name.c_str());
      done_size += new_size;
      continue;
    }
    LOG("ota_apply: [%zu/%zu] 应用 %s ...", i + 1, parts.size(), name.c_str());

    if (!no_flash && tgt_dev[i].find("/dev/block/mapper/") == 0) {
      std::string lname = tgt_dev[i].substr(strlen("/dev/block/mapper/"));
      if (!GrowLogicalPartition(tgt_dev[i], lname, new_size)) return 1;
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
    if (p.has_old_partition_info() && !src_dev[i].empty()) {
      sfd = open(src_dev[i].c_str(), O_RDONLY);
      if (sfd < 0) {
        ERR("无法打开源分区 %s", src_dev[i].c_str());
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
      if (skip_verify.count(name)) {
        // 跳过校验的分区:源内容不符导致构造失败(bsdiff 中途即可能报错,
        // 不一定能走到哈希校验),跳过该分区写入,与其余跳过统一汇报
        ERR("ota_apply: 分区 %s 构造失败(源内容不符),跳过该分区写入(目标槽保留旧内容)",
            name.c_str());
        skipped_flash.push_back(name);
        continue;
      }
      return 1;
    }

    if (!WriteVerityTree(ofd, p, bs)) {
      close(ofd);
      unlink(stage.c_str());
      return 1;
    }
    if (fsync(ofd) != 0) {
      ERR("暂存文件 %s 落盘失败: %s", stage.c_str(), strerror(errno));
      close(ofd);
      unlink(stage.c_str());
      return 1;
    }

    if (p.has_new_partition_info() && !p.new_partition_info().hash().empty()) {
      uint8_t h[SHA256_DIGEST_LENGTH];
      lseek(ofd, 0, SEEK_SET);
      bool hash_ok = HashFdPrefix(ofd, new_size, h) &&
          Hex(h, sizeof(h)) == Hex((const uint8_t*)p.new_partition_info().hash().data(),
                                   p.new_partition_info().hash().size());
      if (!hash_ok) {
        close(ofd);
        if (!getenv("OTA_APPLY_KEEP_STAGE")) unlink(stage.c_str());
        if (skip_verify.count(name)) {
          // 跳过校验的分区:活动槽与目标槽都没有官方源,bsdiff 构造不出正确
          // 镜像。不写入该分区(目标槽保留旧内容),继续其余分区,最后统一汇报
          ERR("ota_apply: 分区 %s 新镜像哈希校验失败,两个槽均无官方源,"
              "跳过该分区写入(目标槽保留旧内容)", name.c_str());
          skipped_flash.push_back(name);
          continue;
        }
        ERR("ota_apply: 分区 %s 新镜像哈希校验失败,未写入", name.c_str());
        return 1;
      }
    }

    if (no_flash) {
      if (close(ofd) != 0) {
        ERR("关闭暂存文件 %s 失败: %s", stage.c_str(), strerror(errno));
        return 1;
      }
      LOG("ota_apply: %s 应用并校验通过(--no-flash,未写块设备)", name.c_str());
      if (getenv("OTA_APPLY_KEEP_STAGE"))
        LOG("ota_apply: 保留暂存文件 %s", stage.c_str());
      else
        unlink(stage.c_str());
      done_size += new_size;
      continue;
    }

    LOG("ota_apply: 写入 %s -> %s", name.c_str(), tgt_dev[i].c_str());
    int tfd = open(tgt_dev[i].c_str(), O_WRONLY);
    if (tfd < 0) {
      ERR("无法打开目标分区 %s: %s", tgt_dev[i].c_str(), strerror(errno));
      close(ofd);
      return 1;
    }
    std::vector<uint8_t> buf(kChunk);
    uint64_t d = 0;
    ok = true;
    int io_error = 0;
    while (d < new_size) {
      size_t want = std::min<uint64_t>(kChunk, new_size - d);
      ssize_t r = pread(ofd, buf.data(), want, d);
      if (r <= 0) {
        io_error = r == 0 ? EIO : errno;
        ok = false;
        break;
      }
      uint64_t w = 0;
      while (w < (uint64_t)r) {
        ssize_t wr = write(tfd, buf.data() + w, r - w);
        if (wr < 0 && errno == EINTR) continue;
        if (wr <= 0) {
          io_error = wr == 0 ? EIO : errno;
          ok = false;
          break;
        }
        w += wr;
      }
      if (!ok) break;
      d += r;
    }
    if (ok && fsync(tfd) != 0) {
      io_error = errno;
      ok = false;
    }
    if (close(tfd) != 0 && ok) {
      io_error = errno;
      ok = false;
    }
    if (close(ofd) != 0 && ok) {
      io_error = errno;
      ok = false;
    }
    if (!ok) {
      ERR("ota_apply: 写入/落盘分区 %s 失败(已读 %" PRIu64 "/%" PRIu64 " 字节): %s",
          name.c_str(), d, new_size, strerror(io_error));
      ERR("ota_apply: 已校验的完整镜像保留在 %s,可手动 dd 恢复", stage.c_str());
      return 1;
    }
    errno = 0;
    int verify_fd = open(tgt_dev[i].c_str(), O_RDONLY);
    uint8_t target_hash[SHA256_DIGEST_LENGTH];
    bool readback_ok = verify_fd >= 0 && HashFdPrefix(verify_fd, new_size, target_hash) &&
        Hex(target_hash, sizeof(target_hash)) ==
            Hex(reinterpret_cast<const uint8_t*>(p.new_partition_info().hash().data()),
                p.new_partition_info().hash().size());
    int readback_error = errno;
    if (verify_fd >= 0 && close(verify_fd) != 0) {
      readback_ok = false;
      readback_error = errno;
    }
    if (!readback_ok) {
      ERR("ota_apply: 分区 %s 写入后读回校验失败: %s", name.c_str(),
          readback_error ? strerror(readback_error) : "SHA-256 不匹配");
      ERR("ota_apply: 已校验的完整镜像保留在 %s,可手动 dd 恢复", stage.c_str());
      return 1;
    }
    LOG("ota_apply: 分区 %s 写入及读回校验通过", name.c_str());
    unlink(stage.c_str());

    done_size += new_size;
    LOG("ota_apply: 进度 %" PRIu64 "%%", total_size ? done_size * 100 / total_size : 100);
  }

  if (!skipped_flash.empty()) {
    // recovery 不参与正常引导,缺了不影响启动;boot/vbmeta 等引导关键分区
    // 未写入则目标槽不可引导。退出码:3 = 部分完成但可安全切槽,4 = 不可切槽
    bool unsafe = false;
    for (const auto& n : skipped_flash) {
      ERR("ota_apply: 未写入分区: %s", n.c_str());
      if (n != "recovery") unsafe = true;
    }
    if (unsafe) {
      ERR("ota_apply: 含引导关键分区未写入,目标槽 _%s 不可引导,请勿切换槽位",
          g_target.c_str());
      close(fd);
      return 4;
    }
    ERR("ota_apply: 上述分区未写入(均不影响正常引导),其余分区已完成");
    close(fd);
    return 3;
  }
  if (g_target != g_active)
    LOG("ota_apply: 全部完成,已写入非活动槽位 _%s;切换槽位并重启后生效", g_target.c_str());
  else
    LOG("ota_apply: 全部完成");
  close(fd);
  return 0;
}
