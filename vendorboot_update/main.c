/*
 * NX819J (REDMAGIC 12 Pro+) TWRP vendor_boot updater.
 *
 * Replaces only the RECOVERY ramdisk fragment inside the currently booted
 * slot's vendor_boot partition, preserving the platform/16K fragments, DTB,
 * bootconfig and header layout.  A backup of the current partition is written
 * to /sdcard/TWRP/Backups/vendor_boot/ before writing, the new image is
 * verified by reading the partition back, and the old image is restored if
 * the write or readback fails.  The trailing AVB hash footer (Algorithm:
 * NONE) is regenerated exactly like tools/repack_vendor_boot.py builds it.
 *
 * Mode used by the recovery zip:
 *   nx819j-vendorboot-update --install PAYLOAD META [--dry-run]
 * Mode used by the in-system flasher APK (root via KernelSU/Magisk, skips the
 * TWRP-only check; still verifies uid 0 and the NX819J product properties):
 *   nx819j-vendorboot-update --install PAYLOAD META --allow-system [--dry-run]
 * Host-side verification mode (no device/property access):
 *   nx819j-vendorboot-update --test-repack CURRENT PAYLOAD META OUTPUT
 *   nx819j-vendorboot-update --verify PAYLOAD META
 */

#define _GNU_SOURCE
#include <ctype.h>
#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <stdarg.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/stat.h>
#include <sys/statvfs.h>
#include <sys/types.h>
#include <unistd.h>
#include <linux/fs.h>

#ifdef __ANDROID__
#include <sys/system_properties.h>
#else
#ifndef PROP_VALUE_MAX
#define PROP_VALUE_MAX 92
#endif
#endif

#define NX_PARTITION_SIZE UINT64_C(100663296)
#define NX_PAGE_SIZE 4096u
#define NX_HEADER_V4_SIZE 2128u
#define NX_MAX_FRAGMENTS 32
#define NX_MIN_ENTRY_SIZE 108u
#define NX_MAX_ENTRY_SIZE 4096u
#define NX_META_MAX 4096u
#define NX_FINGERPRINT_MAX 200u
#define NX_IO_CHUNK (1u << 20)

#define NX_VERSION "NX819J-TWRP-VENDOR-BOOT-1"
#define NX_FINGERPRINT_KEY "com.android.build.vendor_boot.fingerprint"
#define NX_PARTITION_NAME "vendor_boot"
#define NX_RECOVERY_NAME "recovery"

static char g_error[1024];

static int fail(const char *fmt, ...)
{
	va_list ap;
	va_start(ap, fmt);
	vsnprintf(g_error, sizeof(g_error), fmt, ap);
	va_end(ap);
	return -1;
}

/* ------------------------------------------------------------------ */
/* small helpers                                                       */
/* ------------------------------------------------------------------ */

static uint32_t le32_get(const uint8_t *p)
{
	return (uint32_t)p[0] | ((uint32_t)p[1] << 8) |
	       ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}

static void le32_put(uint8_t *p, uint32_t v)
{
	p[0] = (uint8_t)v;
	p[1] = (uint8_t)(v >> 8);
	p[2] = (uint8_t)(v >> 16);
	p[3] = (uint8_t)(v >> 24);
}

static void be32_put(uint8_t *p, uint32_t v)
{
	p[0] = (uint8_t)(v >> 24);
	p[1] = (uint8_t)(v >> 16);
	p[2] = (uint8_t)(v >> 8);
	p[3] = (uint8_t)v;
}

static void be64_put(uint8_t *p, uint64_t v)
{
	for (int i = 0; i < 8; i++)
		p[i] = (uint8_t)(v >> ((7 - i) * 8));
}

static uint64_t align_up(uint64_t v, uint64_t a)
{
	return (v + a - 1) / a * a;
}

static uint64_t round_up_to(uint64_t v, uint64_t a)
{
	return (v + a - 1) / a * a;
}

/* ------------------------------------------------------------------ */
/* SHA-256                                                             */
/* ------------------------------------------------------------------ */

typedef struct {
	uint32_t state[8];
	uint64_t bitlen;
	uint8_t data[64];
	size_t datalen;
} sha256_ctx;

static const uint32_t k256[64] = {
	0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1,
	0x923f82a4, 0xab1c5ed5, 0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3,
	0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174, 0xe49b69c1, 0xefbe4786,
	0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
	0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147,
	0x06ca6351, 0x14292967, 0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13,
	0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85, 0xa2bfe8a1, 0xa81a664b,
	0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
	0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a,
	0x5b9cca4f, 0x682e6ff3, 0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208,
	0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2,
};

static uint32_t ror32(uint32_t x, unsigned n)
{
	return (x >> n) | (x << (32 - n));
}

static void sha256_transform(sha256_ctx *ctx, const uint8_t data[64])
{
	uint32_t m[64];
	for (unsigned i = 0; i < 16; i++) {
		m[i] = ((uint32_t)data[i * 4] << 24) |
		       ((uint32_t)data[i * 4 + 1] << 16) |
		       ((uint32_t)data[i * 4 + 2] << 8) |
		       (uint32_t)data[i * 4 + 3];
	}
	for (unsigned i = 16; i < 64; i++) {
		uint32_t s0 = ror32(m[i - 15], 7) ^ ror32(m[i - 15], 18) ^ (m[i - 15] >> 3);
		uint32_t s1 = ror32(m[i - 2], 17) ^ ror32(m[i - 2], 19) ^ (m[i - 2] >> 10);
		m[i] = m[i - 16] + s0 + m[i - 7] + s1;
	}

	uint32_t a = ctx->state[0], b = ctx->state[1], c = ctx->state[2], d = ctx->state[3];
	uint32_t e = ctx->state[4], f = ctx->state[5], g = ctx->state[6], h = ctx->state[7];

	for (unsigned i = 0; i < 64; i++) {
		uint32_t s1 = ror32(e, 6) ^ ror32(e, 11) ^ ror32(e, 25);
		uint32_t ch = (e & f) ^ (~e & g);
		uint32_t t1 = h + s1 + ch + k256[i] + m[i];
		uint32_t s0 = ror32(a, 2) ^ ror32(a, 13) ^ ror32(a, 22);
		uint32_t maj = (a & b) ^ (a & c) ^ (b & c);
		uint32_t t2 = s0 + maj;
		h = g;
		g = f;
		f = e;
		e = d + t1;
		d = c;
		c = b;
		b = a;
		a = t1 + t2;
	}

	ctx->state[0] += a;
	ctx->state[1] += b;
	ctx->state[2] += c;
	ctx->state[3] += d;
	ctx->state[4] += e;
	ctx->state[5] += f;
	ctx->state[6] += g;
	ctx->state[7] += h;
}

static void sha256_init(sha256_ctx *ctx)
{
	ctx->datalen = 0;
	ctx->bitlen = 0;
	ctx->state[0] = 0x6a09e667;
	ctx->state[1] = 0xbb67ae85;
	ctx->state[2] = 0x3c6ef372;
	ctx->state[3] = 0xa54ff53a;
	ctx->state[4] = 0x510e527f;
	ctx->state[5] = 0x9b05688c;
	ctx->state[6] = 0x1f83d9ab;
	ctx->state[7] = 0x5be0cd19;
}

static void sha256_update(sha256_ctx *ctx, const uint8_t *data, size_t len)
{
	for (size_t i = 0; i < len; i++) {
		ctx->data[ctx->datalen++] = data[i];
		if (ctx->datalen == 64) {
			sha256_transform(ctx, ctx->data);
			ctx->bitlen += 512;
			ctx->datalen = 0;
		}
	}
}

static void sha256_final(sha256_ctx *ctx, uint8_t digest[32])
{
	size_t i = ctx->datalen;

	if (ctx->datalen < 56) {
		ctx->data[i++] = 0x80;
		while (i < 56)
			ctx->data[i++] = 0x00;
	} else {
		ctx->data[i++] = 0x80;
		while (i < 64)
			ctx->data[i++] = 0x00;
		sha256_transform(ctx, ctx->data);
		memset(ctx->data, 0, 56);
	}

	ctx->bitlen += (uint64_t)ctx->datalen * 8;
	ctx->data[63] = (uint8_t)ctx->bitlen;
	ctx->data[62] = (uint8_t)(ctx->bitlen >> 8);
	ctx->data[61] = (uint8_t)(ctx->bitlen >> 16);
	ctx->data[60] = (uint8_t)(ctx->bitlen >> 24);
	ctx->data[59] = (uint8_t)(ctx->bitlen >> 32);
	ctx->data[58] = (uint8_t)(ctx->bitlen >> 40);
	ctx->data[57] = (uint8_t)(ctx->bitlen >> 48);
	ctx->data[56] = (uint8_t)(ctx->bitlen >> 56);
	sha256_transform(ctx, ctx->data);

	for (i = 0; i < 4; i++) {
		digest[i] = (uint8_t)(ctx->state[0] >> (24 - i * 8));
		digest[i + 4] = (uint8_t)(ctx->state[1] >> (24 - i * 8));
		digest[i + 8] = (uint8_t)(ctx->state[2] >> (24 - i * 8));
		digest[i + 12] = (uint8_t)(ctx->state[3] >> (24 - i * 8));
		digest[i + 16] = (uint8_t)(ctx->state[4] >> (24 - i * 8));
		digest[i + 20] = (uint8_t)(ctx->state[5] >> (24 - i * 8));
		digest[i + 24] = (uint8_t)(ctx->state[6] >> (24 - i * 8));
		digest[i + 28] = (uint8_t)(ctx->state[7] >> (24 - i * 8));
	}
}

static void sha256_buffer(const uint8_t *data, size_t len, uint8_t digest[32])
{
	sha256_ctx ctx;
	sha256_init(&ctx);
	sha256_update(&ctx, data, len);
	sha256_final(&ctx, digest);
}

static void digest_to_hex(const uint8_t digest[32], char out[65])
{
	static const char hex[] = "0123456789abcdef";
	for (int i = 0; i < 32; i++) {
		out[i * 2] = hex[digest[i] >> 4];
		out[i * 2 + 1] = hex[digest[i] & 15];
	}
	out[64] = '\0';
}

static void sha256_hex(const uint8_t *data, size_t len, char out[65])
{
	uint8_t digest[32];
	sha256_buffer(data, len, digest);
	digest_to_hex(digest, out);
}

/* ------------------------------------------------------------------ */
/* bounded file I/O                                                    */
/* ------------------------------------------------------------------ */

static uint8_t *read_regular_file(const char *path, uint64_t limit, size_t *out_len)
{
	int fd = open(path, O_RDONLY | O_CLOEXEC | O_NOFOLLOW);
	if (fd < 0) {
		fail("无法打开文件 %s: %s", path, strerror(errno));
		return NULL;
	}
	struct stat st;
	if (fstat(fd, &st) != 0 || !S_ISREG(st.st_mode) || st.st_size <= 0 ||
	    (uint64_t)st.st_size > limit) {
		fail("无效的更新文件 %s", path);
		close(fd);
		return NULL;
	}
	size_t size = (size_t)st.st_size;
	uint8_t *buf = malloc(size);
	if (!buf) {
		fail("内存不足");
		close(fd);
		return NULL;
	}
	size_t done = 0;
	while (done < size) {
		ssize_t n = read(fd, buf + done, size - done);
		if (n < 0 && errno == EINTR)
			continue;
		if (n <= 0) {
			fail("读取 %s 失败", path);
			free(buf);
			close(fd);
			return NULL;
		}
		done += (size_t)n;
	}
	close(fd);
	*out_len = size;
	return buf;
}

static int pread_all(int fd, uint8_t *buf, uint64_t len, uint64_t offset)
{
	uint64_t done = 0;
	while (done < len) {
		ssize_t n = pread(fd, buf + done, (size_t)(len - done), (off_t)(offset + done));
		if (n < 0 && errno == EINTR)
			continue;
		if (n <= 0)
			return fail("读取 vendor_boot 分区失败: %s", n < 0 ? strerror(errno) : "数据不完整");
		done += (uint64_t)n;
	}
	return 0;
}

static int pwrite_all(int fd, const uint8_t *buf, uint64_t len)
{
	uint64_t done = 0;
	while (done < len) {
		ssize_t n = pwrite(fd, buf + done, (size_t)(len - done), (off_t)done);
		if (n < 0 && errno == EINTR)
			continue;
		if (n <= 0)
			return fail("写入 vendor_boot 分区失败: %s", n < 0 ? strerror(errno) : "写入不完整");
		done += (uint64_t)n;
	}
	if (fsync(fd) != 0)
		return fail("同步 vendor_boot 分区失败: %s", strerror(errno));
	return 0;
}

static int write_all_fd(int fd, const uint8_t *buf, size_t len)
{
	size_t done = 0;
	while (done < len) {
		ssize_t n = write(fd, buf + done, len - done);
		if (n < 0 && errno == EINTR)
			continue;
		if (n <= 0)
			return fail("写入文件失败: %s", n < 0 ? strerror(errno) : "写入不完整");
		done += (size_t)n;
	}
	return 0;
}

/* ------------------------------------------------------------------ */
/* update metadata (key=value)                                         */
/* ------------------------------------------------------------------ */

struct update_meta {
	uint64_t payload_size;
	char payload_name[128];
	char payload_sha256[65];
	char fingerprint[NX_FINGERPRINT_MAX + 1];
	char version[128];
};

static bool parse_decimal(const char *s, uint64_t *out)
{
	if (!s || !*s)
		return false;
	uint64_t v = 0;
	for (const char *p = s; *p; p++) {
		if (*p < '0' || *p > '9')
			return false;
		uint64_t d = (uint64_t)(*p - '0');
		if (v > (UINT64_MAX - d) / 10)
			return false;
		v = v * 10 + d;
	}
	*out = v;
	return true;
}

static bool option_printable(const char *s, size_t max_len)
{
	size_t len = strlen(s);
	if (len > max_len)
		return false;
	for (size_t i = 0; i < len; i++) {
		unsigned char c = (unsigned char)s[i];
		if (c < 0x20 || c > 0x7e)
			return false;
	}
	return true;
}

static int load_meta(const char *path, struct update_meta *meta)
{
	size_t len = 0;
	uint8_t *raw = read_regular_file(path, NX_META_MAX, &len);
	if (!raw)
		return -1;
	char *text = calloc(1, len + 1);
	if (!text) {
		free(raw);
		return fail("内存不足");
	}
	memcpy(text, raw, len);
	free(raw);

	memset(meta, 0, sizeof(*meta));
	enum {
		F_SCHEMA = 1u << 0, F_DEVICE = 1u << 1, F_PARTITION = 1u << 2,
		F_SIZE = 1u << 3, F_FRAGMENT = 1u << 4, F_PAYLOAD = 1u << 5,
		F_PAYLOAD_SIZE = 1u << 6, F_PAYLOAD_SHA = 1u << 7,
		F_FINGERPRINT = 1u << 8,
	};
	unsigned seen = 0;
	char *line = text;
	while (line && *line) {
		char *next = strchr(line, '\n');
		if (next)
			*next++ = '\0';
		size_t l = strlen(line);
		while (l && (line[l - 1] == '\r' || line[l - 1] == ' ' || line[l - 1] == '\t'))
			line[--l] = '\0';
		char *start = line;
		while (*start == ' ' || *start == '\t')
			start++;
		if (*start && *start != '#') {
			char *eq = strchr(start, '=');
			if (!eq) {
				free(text);
				return fail("recovery.meta 格式错误");
			}
			*eq = '\0';
			const char *key = start;
			const char *val = eq + 1;
			int rc = 0;
			if (!strcmp(key, "schema")) {
				rc = strcmp(val, "1") ? fail("recovery.meta schema 不受支持") : 0;
				seen |= F_SCHEMA;
			} else if (!strcmp(key, "device")) {
				rc = strcmp(val, "NX819J") ? fail("卡刷包设备标识不是 NX819J") : 0;
				seen |= F_DEVICE;
			} else if (!strcmp(key, "partition")) {
				rc = strcmp(val, NX_PARTITION_NAME) ? fail("recovery.meta 分区标识错误") : 0;
				seen |= F_PARTITION;
			} else if (!strcmp(key, "partition_size")) {
				uint64_t v = 0;
				if (!parse_decimal(val, &v) || v != NX_PARTITION_SIZE)
					rc = fail("recovery.meta 分区大小不匹配");
				seen |= F_SIZE;
			} else if (!strcmp(key, "fragment")) {
				rc = strcmp(val, NX_RECOVERY_NAME) ? fail("recovery.meta 片段标识错误") : 0;
				seen |= F_FRAGMENT;
			} else if (!strcmp(key, "payload")) {
				size_t vl = strlen(val);
				if (!vl || vl >= sizeof(meta->payload_name) || strchr(val, '/'))
					rc = fail("recovery.meta payload 名称无效");
				else
					snprintf(meta->payload_name, sizeof(meta->payload_name), "%s", val);
				seen |= F_PAYLOAD;
			} else if (!strcmp(key, "payload_size")) {
				uint64_t v = 0;
				if (!parse_decimal(val, &v) || !v || v >= NX_PARTITION_SIZE)
					rc = fail("recovery.meta payload 大小无效");
				else
					meta->payload_size = v;
				seen |= F_PAYLOAD_SIZE;
			} else if (!strcmp(key, "payload_sha256")) {
				if (strlen(val) != 64)
					rc = fail("recovery.meta payload SHA-256 无效");
				for (size_t i = 0; rc == 0 && i < 64; i++) {
					char c = val[i];
					if (!((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f')))
						rc = fail("recovery.meta payload SHA-256 无效");
				}
				if (rc == 0)
					snprintf(meta->payload_sha256, sizeof(meta->payload_sha256), "%s", val);
				seen |= F_PAYLOAD_SHA;
			} else if (!strcmp(key, "fingerprint")) {
				if (!*val || strlen(val) > NX_FINGERPRINT_MAX || !option_printable(val, NX_FINGERPRINT_MAX))
					rc = fail("recovery.meta fingerprint 无效");
				else
					snprintf(meta->fingerprint, sizeof(meta->fingerprint), "%s", val);
				seen |= F_FINGERPRINT;
			} else if (!strcmp(key, "version")) {
				if (!option_printable(val, sizeof(meta->version) - 1))
					rc = fail("recovery.meta version 无效");
				else
					snprintf(meta->version, sizeof(meta->version), "%s", val);
			}
			if (rc != 0) {
				free(text);
				return -1;
			}
		}
		line = next;
	}
	free(text);
	const unsigned required = F_SCHEMA | F_DEVICE | F_PARTITION | F_SIZE | F_FRAGMENT |
				  F_PAYLOAD | F_PAYLOAD_SIZE | F_PAYLOAD_SHA | F_FINGERPRINT;
	if ((seen & required) != required)
		return fail("recovery.meta 缺少必要字段");
	return 0;
}

static int load_payload(const char *path, const struct update_meta *meta,
			uint8_t **data, size_t *size_out)
{
	const char *base = strrchr(path, '/');
	base = base ? base + 1 : path;
	if (strcmp(base, meta->payload_name) != 0)
		return fail("payload 文件名与 recovery.meta 不一致");
	size_t len = 0;
	uint8_t *buf = read_regular_file(path, NX_PARTITION_SIZE - 1, &len);
	if (!buf)
		return -1;
	if ((uint64_t)len != meta->payload_size) {
		free(buf);
		return fail("recovery 片段大小与 recovery.meta 不一致");
	}
	if (len < 4 ||
	    !((buf[0] == 0x02 && buf[1] == 0x21 && buf[2] == 0x4c && buf[3] == 0x18) ||
	      (buf[0] == 0x04 && buf[1] == 0x22 && buf[2] == 0x4d && buf[3] == 0x18))) {
		free(buf);
		return fail("recovery 片段不是 LZ4 压缩的 cpio");
	}
	char hex[65];
	sha256_hex(buf, len, hex);
	if (strcmp(hex, meta->payload_sha256) != 0) {
		free(buf);
		return fail("recovery 片段 SHA-256 校验失败，卡刷包可能已损坏");
	}
	*data = buf;
	*size_out = len;
	return 0;
}

/* ------------------------------------------------------------------ */
/* vendor_boot parsing / repacking                                     */
/* ------------------------------------------------------------------ */

struct vboot_fragment {
	uint32_t size;
	uint32_t offset;
	uint32_t type;
	char name[33];
	uint8_t entry[NX_MAX_ENTRY_SIZE];
	bool is_recovery;
};

struct vboot_image {
	const uint8_t *raw;
	uint64_t ramdisk_size;
	uint32_t dtb_size;
	uint32_t table_size;
	uint32_t count;
	uint32_t entry_size;
	uint32_t bootconfig_size;
	uint64_t dtb_start;
	uint64_t table_start;
	uint64_t bootconfig_start;
	uint64_t content_end;
	struct vboot_fragment frags[NX_MAX_FRAGMENTS];
};

static int parse_vboot(const uint8_t *raw, size_t size, struct vboot_image *img)
{
	memset(img, 0, sizeof(*img));
	img->raw = raw;

	if (size != NX_PARTITION_SIZE)
		return fail("vendor_boot 分区大小不是 96 MiB");
	if (memcmp(raw, "VNDRBOOT", 8) != 0)
		return fail("vendor_boot 头部标识无效");
	if (le32_get(raw + 8) != 4 || le32_get(raw + 12) != NX_PAGE_SIZE ||
	    le32_get(raw + 2096) != NX_HEADER_V4_SIZE)
		return fail("不支持的 vendor_boot 头部版本");

	img->ramdisk_size = le32_get(raw + 24);
	img->dtb_size = le32_get(raw + 2100);
	img->table_size = le32_get(raw + 2112);
	img->count = le32_get(raw + 2116);
	img->entry_size = le32_get(raw + 2120);
	img->bootconfig_size = le32_get(raw + 2124);

	if (img->count < 1 || img->count > NX_MAX_FRAGMENTS ||
	    img->entry_size < NX_MIN_ENTRY_SIZE || img->entry_size > NX_MAX_ENTRY_SIZE ||
	    img->table_size != (uint64_t)img->count * img->entry_size)
		return fail("vendor ramdisk 片段表无效");
	if (!img->ramdisk_size || img->ramdisk_size > NX_PARTITION_SIZE ||
	    !img->dtb_size || img->dtb_size > NX_PARTITION_SIZE ||
	    img->bootconfig_size > NX_PARTITION_SIZE)
		return fail("vendor_boot 段大小无效");

	img->dtb_start = align_up(NX_PAGE_SIZE + img->ramdisk_size, NX_PAGE_SIZE);
	img->table_start = align_up((uint64_t)img->dtb_start + img->dtb_size, NX_PAGE_SIZE);
	img->bootconfig_start = align_up((uint64_t)img->table_start + img->table_size, NX_PAGE_SIZE);
	img->content_end = align_up((uint64_t)img->bootconfig_start + img->bootconfig_size, NX_PAGE_SIZE);
	if (img->content_end > NX_PARTITION_SIZE - 64)
		return fail("vendor_boot 内容区超出分区容量");

	int recovery_count = 0;
	for (uint32_t i = 0; i < img->count; i++) {
		struct vboot_fragment *f = &img->frags[i];
		const uint8_t *entry = raw + img->table_start + (uint64_t)i * img->entry_size;
		memcpy(f->entry, entry, img->entry_size);
		f->size = le32_get(entry);
		f->offset = le32_get(entry + 4);
		f->type = le32_get(entry + 8);
		memcpy(f->name, entry + 12, 32);
		f->name[32] = '\0';

		if (!f->size || f->offset > img->ramdisk_size ||
		    f->size > img->ramdisk_size - f->offset)
			return fail("vendor ramdisk 片段范围无效");
		for (uint32_t j = 0; j < i; j++) {
			const struct vboot_fragment *o = &img->frags[j];
			if (f->offset < o->offset + o->size && o->offset < f->offset + f->size)
				return fail("vendor ramdisk 片段重叠");
		}
		if (f->type == 2) {
			if (strcmp(f->name, NX_RECOVERY_NAME) != 0)
				return fail("recovery 片段标识异常");
			f->is_recovery = true;
			recovery_count++;
		}
	}
	if (recovery_count != 1)
		return fail("当前 vendor_boot 中未找到唯一的 recovery 片段");
	return 0;
}

static size_t fingerprint_desc_size(size_t fingerprint_len)
{
	const size_t key_len = strlen(NX_FINGERPRINT_KEY);
	/* AvbPropertyDescriptor: 32-byte header + key + NUL + value + NUL */
	size_t nbf = round_up_to(32 + key_len + 1 + fingerprint_len + 1 - 16, 8);
	return 16 + nbf;
}

static size_t vbmeta_blob_size(size_t fingerprint_len)
{
	/* AvbHashDescriptor for vendor_boot / sha256 / 32-byte salt + digest */
	const size_t hash_nbf = round_up_to(132 + strlen(NX_PARTITION_NAME) + 32 + 32 - 16, 8);
	const size_t descriptors = 16 + hash_nbf + fingerprint_desc_size(fingerprint_len);
	const size_t aux = round_up_to(descriptors, 64);
	return 256 + aux;
}

static int fill_random(uint8_t *buf, size_t len)
{
	int fd = open("/dev/urandom", O_RDONLY | O_CLOEXEC);
	if (fd < 0)
		return fail("无法读取随机数");
	size_t done = 0;
	while (done < len) {
		ssize_t n = read(fd, buf + done, len - done);
		if (n < 0 && errno == EINTR)
			continue;
		if (n <= 0) {
			close(fd);
			return fail("无法读取随机数");
		}
		done += (size_t)n;
	}
	close(fd);
	return 0;
}

/*
 * Build the same unsigned AVB hash footer avbtool emits for:
 *   avbtool add_hash_footer --image raw.img --partition_size 100663296 \
 *       --partition_name vendor_boot \
 *       --prop com.android.build.vendor_boot.fingerprint:<fp>
 * (default algorithm NONE, release string "avbtool 1.3.0").
 */
static int build_vbmeta(uint8_t *dst, uint64_t image_size, const uint8_t *image_data,
			const char *fingerprint, size_t *out_len)
{
	const size_t fp_len = strlen(fingerprint);
	const size_t key_len = strlen(NX_FINGERPRINT_KEY);
	const size_t name_len = strlen(NX_PARTITION_NAME);
	const size_t blob_len = vbmeta_blob_size(fp_len);
	const size_t hash_nbf = round_up_to(132 + name_len + 32 + 32 - 16, 8);
	const size_t hash_desc_len = 16 + hash_nbf;
	const size_t prop_len = fingerprint_desc_size(fp_len);
	const size_t prop_nbf = prop_len - 16;
	const size_t descriptors_size = hash_desc_len + prop_len;
	const size_t aux_size = round_up_to(descriptors_size, 64);
	if (blob_len != 256 + aux_size)
		return fail("内部错误: vbmeta 大小计算不一致");

	memset(dst, 0, blob_len);
	uint8_t salt[32];
	uint8_t digest[32];
	if (fill_random(salt, sizeof(salt)) != 0)
		return -1;
	sha256_ctx ctx;
	sha256_init(&ctx);
	sha256_update(&ctx, salt, sizeof(salt));
	sha256_update(&ctx, image_data, (size_t)image_size);
	sha256_final(&ctx, digest);

	uint8_t *aux = dst + 256;
	uint8_t *h = aux;
	/* AvbHashDescriptor */
	be64_put(h + 0, 2); /* tag */
	be64_put(h + 8, hash_nbf);
	be64_put(h + 16, image_size);
	memcpy(h + 24, "sha256", 6);
	be32_put(h + 56, (uint32_t)name_len);
	be32_put(h + 60, 32);
	be32_put(h + 64, 32);
	be32_put(h + 68, 0); /* flags */
	memcpy(h + 132, NX_PARTITION_NAME, name_len);
	memcpy(h + 132 + name_len, salt, sizeof(salt));
	memcpy(h + 132 + name_len + sizeof(salt), digest, sizeof(digest));

	/* AvbPropertyDescriptor */
	uint8_t *p = aux + hash_desc_len;
	be64_put(p + 0, 0); /* tag */
	be64_put(p + 8, prop_nbf);
	be64_put(p + 16, key_len);
	be64_put(p + 24, fp_len);
	memcpy(p + 32, NX_FINGERPRINT_KEY, key_len);
	p[32 + key_len] = '\0';
	memcpy(p + 32 + key_len + 1, fingerprint, fp_len);
	p[32 + key_len + 1 + fp_len] = '\0';

	/* AvbVBMetaImageHeader */
	memcpy(dst, "AVB0", 4);
	be32_put(dst + 4, 1); /* required libavb major */
	be32_put(dst + 8, 0); /* required libavb minor */
	be64_put(dst + 12, 0); /* authentication block size */
	be64_put(dst + 20, aux_size);
	be32_put(dst + 28, 0); /* algorithm NONE */
	/* avbtool points the (empty) public key fields right after the descriptors. */
	be64_put(dst + 64, descriptors_size); /* public_key_offset */
	be64_put(dst + 80, descriptors_size); /* public_key_metadata_offset */
	be64_put(dst + 96, 0); /* descriptors offset */
	be64_put(dst + 104, descriptors_size);
	memcpy(dst + 128, "avbtool 1.3.0", strlen("avbtool 1.3.0"));

	*out_len = blob_len;
	return 0;
}

static int repack_vboot(const uint8_t *current, const struct update_meta *meta,
			const uint8_t *payload, size_t payload_len,
			uint8_t **out_buf, uint64_t *out_end, uint64_t *out_vbmeta_len)
{
	struct vboot_image img;
	if (parse_vboot(current, NX_PARTITION_SIZE, &img) != 0)
		return -1;

	uint64_t new_ramdisk_size = 0;
	for (uint32_t i = 0; i < img.count; i++) {
		uint64_t sz = img.frags[i].is_recovery ? payload_len : img.frags[i].size;
		if (new_ramdisk_size + sz > UINT32_MAX)
			return fail("新的 vendor ramdisk 过大");
		new_ramdisk_size += sz;
	}
	uint64_t new_dtb_start = align_up(NX_PAGE_SIZE + new_ramdisk_size, NX_PAGE_SIZE);
	uint64_t new_table_start = align_up(new_dtb_start + img.dtb_size, NX_PAGE_SIZE);
	uint64_t new_bc_start = align_up(new_table_start + img.table_size, NX_PAGE_SIZE);
	uint64_t new_end = align_up(new_bc_start + img.bootconfig_size, NX_PAGE_SIZE);
	uint64_t vbmeta_len = vbmeta_blob_size(strlen(meta->fingerprint));
	if (new_end < NX_PAGE_SIZE || new_end + vbmeta_len > NX_PARTITION_SIZE - 64) {
		uint64_t fixed = NX_PARTITION_SIZE - vbmeta_len - 64;
		return fail("新的 recovery 片段过大，vendor_boot 放不下 (内容结束于 %" PRIu64
			    "，上限 %" PRIu64 " 字节)", new_end, fixed);
	}

	uint8_t *out = calloc(1, NX_PARTITION_SIZE);
	if (!out)
		return fail("内存不足");

	/* header page: only vendor_ramdisk_size changes */
	memcpy(out, current, NX_PAGE_SIZE);
	le32_put(out + 24, (uint32_t)new_ramdisk_size);

	uint64_t ramdisk_off = 0;
	for (uint32_t i = 0; i < img.count; i++) {
		struct vboot_fragment *f = &img.frags[i];
		const uint8_t *src;
		uint64_t sz;
		if (f->is_recovery) {
			src = payload;
			sz = payload_len;
		} else {
			src = current + NX_PAGE_SIZE + f->offset;
			sz = f->size;
		}
		if (ramdisk_off + sz > new_ramdisk_size) {
			free(out);
			return fail("内部错误: ramdisk 布局溢出");
		}
		memcpy(out + NX_PAGE_SIZE + ramdisk_off, src, (size_t)sz);
		uint8_t *entry = out + new_table_start + (uint64_t)i * img.entry_size;
		memcpy(entry, f->entry, img.entry_size);
		le32_put(entry, (uint32_t)sz);
		le32_put(entry + 4, (uint32_t)ramdisk_off);
		ramdisk_off += sz;
	}
	if (ramdisk_off != new_ramdisk_size) {
		free(out);
		return fail("内部错误: ramdisk 大小不一致");
	}
	memcpy(out + new_dtb_start, current + img.dtb_start, img.dtb_size);
	memcpy(out + new_bc_start, current + img.bootconfig_start, img.bootconfig_size);

	size_t built_vbmeta_len = 0;
	if (build_vbmeta(out + new_end, new_end, out, meta->fingerprint, &built_vbmeta_len) != 0 ||
	    built_vbmeta_len != vbmeta_len) {
		free(out);
		return fail("生成 AVB 元数据失败");
	}

	uint8_t *footer = out + NX_PARTITION_SIZE - 64;
	memcpy(footer, "AVBf", 4);
	be32_put(footer + 4, 1);
	be32_put(footer + 8, 0);
	be64_put(footer + 12, new_end);
	be64_put(footer + 20, new_end);
	be64_put(footer + 28, vbmeta_len);

	/* sanity check the freshly assembled image */
	struct vboot_image check;
	if (parse_vboot(out, NX_PARTITION_SIZE, &check) != 0 || check.content_end != new_end) {
		free(out);
		return fail("生成的新 vendor_boot 校验失败");
	}
	for (uint32_t i = 0; i < check.count; i++) {
		const struct vboot_fragment *n = &check.frags[i];
		const uint8_t *data = out + NX_PAGE_SIZE + n->offset;
		if (n->is_recovery) {
			if (n->size != payload_len || memcmp(data, payload, payload_len) != 0) {
				free(out);
				return fail("生成的新 vendor_boot 校验失败 (recovery 片段)");
			}
		} else {
			const uint8_t *old = current + NX_PAGE_SIZE + img.frags[i].offset;
			if (n->size != img.frags[i].size || memcmp(data, old, n->size) != 0) {
				free(out);
				return fail("生成的新 vendor_boot 校验失败 (保留片段)");
			}
		}
	}

	*out_buf = out;
	*out_end = new_end;
	*out_vbmeta_len = vbmeta_len;
	return 0;
}

/* ------------------------------------------------------------------ */
/* Android properties / block device                                   */
/* ------------------------------------------------------------------ */

static void get_prop(const char *name, char *out, size_t cap)
{
	out[0] = '\0';
#ifdef __ANDROID__
	char val[PROP_VALUE_MAX] = {0};
	__system_property_get(name, val);
	snprintf(out, cap, "%s", val);
#else
	(void)name;
	(void)cap;
#endif
}

static int check_device_and_recovery(bool allow_system)
{
	if (getuid() != 0 || geteuid() != 0)
		return fail(allow_system ? "需要 root 权限，请授予 KernelSU/Magisk root 后重试"
					 : "需要 root 权限，请在 TWRP 中刷入此卡刷包");
	char v[PROP_VALUE_MAX];
	if (!allow_system) {
		get_prop("ro.twrp.boot", v, sizeof(v));
		bool in_twrp = strcmp(v, "1") == 0;
		if (!in_twrp) {
			get_prop("ro.bootmode", v, sizeof(v));
			in_twrp = strcmp(v, "recovery") == 0;
		}
		if (!in_twrp)
			return fail("请在 TWRP Recovery 中刷入此卡刷包");
	}

	static const char *const keys[] = {
		"ro.product.device", "ro.product.system.device",
		"ro.product.vendor.device", "ro.product.product.device",
		"ro.product.odm.device",
	};
	bool matched = false;
	for (size_t i = 0; i < sizeof(keys) / sizeof(keys[0]); i++) {
		get_prop(keys[i], v, sizeof(v));
		if (!*v)
			continue;
		if (strcmp(v, "NX819J") != 0)
			return fail("此卡刷包仅适用于 NX819J (当前设备: %s)", v);
		matched = true;
	}
	if (!matched)
		return fail("无法识别当前设备型号");
	return 0;
}

static int get_booted_slot(char out[3])
{
	char suffix[PROP_VALUE_MAX], slot[PROP_VALUE_MAX];
	get_prop("ro.boot.slot_suffix", suffix, sizeof(suffix));
	get_prop("ro.boot.slot", slot, sizeof(slot));
	if (!*suffix) {
		if (!strcmp(slot, "a") || !strcmp(slot, "b")) {
			out[0] = '_';
			out[1] = slot[0];
			out[2] = '\0';
			return 0;
		}
		return fail("无法确定当前启动槽位");
	}
	if (strcmp(suffix, "_a") != 0 && strcmp(suffix, "_b") != 0)
		return fail("当前槽位标识异常: %s", suffix);
	if (*slot && strcmp(slot, suffix + 1) != 0)
		return fail("当前槽位信息不一致");
	snprintf(out, 3, "%s", suffix);
	return 0;
}

static int find_partition(const char *slot, char *path, size_t cap)
{
	static const char *const prefixes[] = {
		"/dev/block/by-name/vendor_boot",
		"/dev/block/bootdevice/by-name/vendor_boot",
	};
	for (size_t i = 0; i < sizeof(prefixes) / sizeof(prefixes[0]); i++) {
		snprintf(path, cap, "%s%s", prefixes[i], slot);
		struct stat st;
		if (stat(path, &st) == 0 && S_ISBLK(st.st_mode))
			return 0;
	}
	return fail("找不到当前槽位的 vendor_boot 分区");
}

static int open_partition(const char *path)
{
	int fd = open(path, O_RDWR | O_CLOEXEC);
	if (fd < 0)
		return fail("无法打开 %s: %s", path, strerror(errno));
	struct stat st;
	if (fstat(fd, &st) != 0 || !S_ISBLK(st.st_mode)) {
		close(fd);
		return fail("%s 不是块设备", path);
	}
	uint64_t size = 0;
	if (ioctl(fd, BLKGETSIZE64, &size) != 0 || size != NX_PARTITION_SIZE) {
		close(fd);
		return fail("vendor_boot 分区大小不是 96 MiB");
	}
	int ro = 0;
	if (ioctl(fd, BLKROGET, &ro) == 0 && ro) {
		int zero = 0;
		ioctl(fd, BLKROSET, &zero);
		ro = 0;
		if (ioctl(fd, BLKROGET, &ro) == 0 && ro) {
			close(fd);
			return fail("vendor_boot 分区为只读，无法写入");
		}
	}
	return fd;
}

static int hash_block_fd(int fd, uint64_t len, uint8_t digest[32])
{
	uint8_t *chunk = malloc(NX_IO_CHUNK);
	if (!chunk)
		return fail("内存不足");
	sha256_ctx ctx;
	sha256_init(&ctx);
	uint64_t done = 0;
	int rc = 0;
	while (done < len) {
		uint64_t n = len - done;
		if (n > NX_IO_CHUNK)
			n = NX_IO_CHUNK;
		if (pread_all(fd, chunk, n, done) != 0) {
			rc = -1;
			break;
		}
		sha256_update(&ctx, chunk, (size_t)n);
		done += n;
	}
	free(chunk);
	if (rc == 0)
		sha256_final(&ctx, digest);
	return rc;
}

static int verify_block_data(int fd, const uint8_t *expected, uint64_t len, uint64_t *bad_offset)
{
	uint8_t *chunk = malloc(NX_IO_CHUNK);
	if (!chunk)
		return fail("内存不足");
	int rc = 0;
	uint64_t done = 0;
	while (done < len) {
		uint64_t n = len - done;
		if (n > NX_IO_CHUNK)
			n = NX_IO_CHUNK;
		if (pread_all(fd, chunk, n, done) != 0) {
			rc = -1;
			break;
		}
		if (memcmp(chunk, expected + done, (size_t)n) != 0) {
			for (uint64_t i = 0; i < n; i++) {
				if (chunk[i] != expected[done + i]) {
					if (bad_offset)
						*bad_offset = done + i;
					break;
				}
			}
			rc = fail("vendor_boot 回读数据与写入内容不一致");
			break;
		}
		done += n;
	}
	free(chunk);
	return rc;
}

/* ------------------------------------------------------------------ */
/* backup to /sdcard                                                   */
/* ------------------------------------------------------------------ */

static int verify_backup_file(int fd, const uint8_t *expected)
{
	struct stat st;
	if (fstat(fd, &st) != 0 || !S_ISREG(st.st_mode) ||
	    (uint64_t)st.st_size != NX_PARTITION_SIZE)
		return fail("备份文件大小或类型异常");
	uint8_t *chunk = malloc(NX_IO_CHUNK);
	if (!chunk)
		return fail("内存不足");
	int rc = 0;
	uint64_t done = 0;
	while (done < NX_PARTITION_SIZE) {
		uint64_t n = NX_PARTITION_SIZE - done;
		if (n > NX_IO_CHUNK)
			n = NX_IO_CHUNK;
		ssize_t got = pread(fd, chunk, (size_t)n, (off_t)done);
		if (got < 0 && errno == EINTR)
			continue;
		if (got <= 0 || (uint64_t)got != n ||
		    memcmp(chunk, expected + done, (size_t)n) != 0) {
			rc = fail("备份文件校验失败");
			break;
		}
		done += n;
	}
	free(chunk);
	return rc;
}

static int make_backup(const uint8_t *current, const char *slot,
		       const char *before_hex, char *path_out, size_t path_cap)
{
	int dirfd = open("/sdcard", O_RDONLY | O_DIRECTORY | O_CLOEXEC);
	if (dirfd < 0)
		return fail("无法访问 /sdcard：请先在 TWRP 中解锁/挂载 Data 后再刷入");
	struct statvfs vfs;
	if (fstatvfs(dirfd, &vfs) == 0) {
		uint64_t avail = (uint64_t)vfs.f_bavail * (uint64_t)vfs.f_frsize;
		if (avail < NX_PARTITION_SIZE + 16u * 1024u * 1024u) {
			close(dirfd);
			return fail("内部存储空间不足，至少需要 112 MiB 用于备份 vendor_boot");
		}
	}
	static const char *const subdirs[] = {"TWRP", "Backups", "vendor_boot"};
	for (size_t i = 0; i < sizeof(subdirs) / sizeof(subdirs[0]); i++) {
		if (mkdirat(dirfd, subdirs[i], 0755) != 0 && errno != EEXIST) {
			close(dirfd);
			return fail("无法创建备份目录: %s", strerror(errno));
		}
		int next = openat(dirfd, subdirs[i], O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
		close(dirfd);
		if (next < 0)
			return fail("备份目录不安全或无法访问: %s", subdirs[i]);
		dirfd = next;
	}

	char name[128];
	snprintf(name, sizeof(name), "vendor_boot%s-%s.img", slot, before_hex);
	int fd = openat(dirfd, name, O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW | O_CLOEXEC, 0644);
	if (fd < 0 && errno == EEXIST) {
		int existing = openat(dirfd, name, O_RDONLY | O_NOFOLLOW | O_CLOEXEC);
		if (existing < 0 || verify_backup_file(existing, current) != 0) {
			if (existing >= 0)
				close(existing);
			close(dirfd);
			return fail("同名备份文件已存在但内容不一致，请检查 /sdcard/TWRP/Backups/vendor_boot/");
		}
		close(existing);
	} else if (fd < 0) {
		int saved = errno;
		close(dirfd);
		return fail("无法创建备份文件: %s", strerror(saved));
	} else {
		int rc = write_all_fd(fd, current, NX_PARTITION_SIZE);
		if (rc == 0 && fsync(fd) != 0)
			rc = fail("同步备份文件失败: %s", strerror(errno));
		close(fd);
		if (rc != 0) {
			unlinkat(dirfd, name, 0);
			close(dirfd);
			return -1;
		}
		int check = openat(dirfd, name, O_RDONLY | O_NOFOLLOW | O_CLOEXEC);
		if (check < 0 || verify_backup_file(check, current) != 0) {
			if (check >= 0)
				close(check);
			unlinkat(dirfd, name, 0);
			close(dirfd);
			return fail("备份文件写入后校验失败");
		}
		close(check);
	}
	fsync(dirfd);
	close(dirfd);
	snprintf(path_out, path_cap, "/sdcard/TWRP/Backups/vendor_boot/%s", name);
	return 0;
}

static bool restore_partition(int fd, const uint8_t *current, const char *before_hex)
{
	if (pwrite_all(fd, current, NX_PARTITION_SIZE) != 0)
		return false;
	uint8_t digest[32];
	char hex[65];
	if (hash_block_fd(fd, NX_PARTITION_SIZE, digest) != 0)
		return false;
	digest_to_hex(digest, hex);
	return strcmp(hex, before_hex) == 0;
}

/* ------------------------------------------------------------------ */
/* command implementations                                             */
/* ------------------------------------------------------------------ */

static void print_header(const struct update_meta *meta)
{
	printf("NX819J TWRP vendor_boot 更新器\n");
	if (meta->version[0])
		printf("版本: %s\n", meta->version);
}

static int cmd_verify(const char *payload_path, const char *meta_path)
{
	struct update_meta meta;
	if (load_meta(meta_path, &meta) != 0)
		return -1;
	uint8_t *payload = NULL;
	size_t payload_len = 0;
	if (load_payload(payload_path, &meta, &payload, &payload_len) != 0)
		return -1;
	free(payload);
	print_header(&meta);
	printf("recovery 片段校验通过: %s (%zu 字节)\n", meta.payload_name, payload_len);
	printf("SHA-256: %s\n", meta.payload_sha256);
	return 0;
}

static int cmd_install(const char *payload_path, const char *meta_path, bool dry_run,
		       bool allow_system)
{
	struct update_meta meta;
	if (load_meta(meta_path, &meta) != 0)
		return -1;
	print_header(&meta);
	if (allow_system)
		printf("模式: Android 系统内 root 更新\n");
	uint8_t *payload = NULL;
	size_t payload_len = 0;
	if (load_payload(payload_path, &meta, &payload, &payload_len) != 0)
		return -1;
	printf("recovery 片段: %s (%zu 字节，SHA-256 校验通过)\n",
	       meta.payload_name, payload_len);

	if (check_device_and_recovery(allow_system) != 0) {
		free(payload);
		return -1;
	}
	char slot[3];
	if (get_booted_slot(slot) != 0) {
		free(payload);
		return -1;
	}
	char part_path[256];
	if (find_partition(slot, part_path, sizeof(part_path)) != 0) {
		free(payload);
		return -1;
	}
	printf("当前槽位: %s (%s)\n", slot, part_path);

	int fd = open_partition(part_path);
	if (fd < 0) {
		free(payload);
		return -1;
	}

	uint8_t *current = malloc(NX_PARTITION_SIZE);
	if (!current) {
		close(fd);
		free(payload);
		return fail("内存不足");
	}
	if (pread_all(fd, current, NX_PARTITION_SIZE, 0) != 0) {
		close(fd);
		free(current);
		free(payload);
		return -1;
	}
	char before_hex[65];
	sha256_hex(current, NX_PARTITION_SIZE, before_hex);
	printf("当前 vendor_boot SHA-256: %s\n", before_hex);

	uint8_t *output = NULL;
	uint64_t new_end = 0, vbmeta_len = 0;
	if (repack_vboot(current, &meta, payload, payload_len, &output, &new_end, &vbmeta_len) != 0) {
		close(fd);
		free(current);
		free(payload);
		return -1;
	}
	free(payload);
	char after_hex[65];
	sha256_hex(output, NX_PARTITION_SIZE, after_hex);
	printf("新 vendor_boot SHA-256: %s (内容 %" PRIu64 " 字节，vbmeta %" PRIu64 " 字节)\n",
	       after_hex, new_end, vbmeta_len);

	if (dry_run) {
		printf("dry-run: 未备份、未写入分区\n");
		close(fd);
		free(current);
		free(output);
		return 0;
	}

	char backup_path[512];
	if (make_backup(current, slot, before_hex, backup_path, sizeof(backup_path)) != 0) {
		printf("提示: 刷入前需要备份当前 vendor_boot 到内部存储。\n");
		close(fd);
		free(current);
		free(output);
		return -1;
	}
	printf("已备份当前 vendor_boot: %s\n", backup_path);

	/* Guard against concurrent changes to the partition or booted slot. */
	char slot_now[3] = {0};
	if (get_booted_slot(slot_now) != 0 || strcmp(slot_now, slot) != 0) {
		printf("槽位在更新准备期间发生变化，已取消写入\n");
		close(fd);
		free(current);
		free(output);
		return fail("当前启动槽位已变化");
	}
	uint8_t digest[32];
	if (hash_block_fd(fd, NX_PARTITION_SIZE, digest) != 0) {
		close(fd);
		free(current);
		free(output);
		return -1;
	}
	char now_hex[65];
	digest_to_hex(digest, now_hex);
	if (strcmp(now_hex, before_hex) != 0) {
		close(fd);
		free(current);
		free(output);
		return fail("vendor_boot 在准备期间被修改，已取消写入");
	}

	printf("正在写入 %s ...\n", part_path);
	int write_rc = pwrite_all(fd, output, NX_PARTITION_SIZE);
	int verify_rc = write_rc;
	uint64_t bad_offset = 0;
	if (write_rc == 0)
		verify_rc = verify_block_data(fd, output, NX_PARTITION_SIZE, &bad_offset);
	if (write_rc != 0 || verify_rc != 0) {
		int saved_errno = errno;
		char detail[1200];
		if (write_rc == 0 && g_error[0])
			snprintf(detail, sizeof(detail), "%s (偏移 %" PRIu64 ")", g_error, bad_offset);
		else if (g_error[0])
			snprintf(detail, sizeof(detail), "%s", g_error);
		else
			snprintf(detail, sizeof(detail), "%s", strerror(saved_errno));
		bool restored = restore_partition(fd, current, before_hex);
		close(fd);
		free(current);
		free(output);
		if (restored)
			return fail("写入/回读校验失败 (%s)，已恢复原 vendor_boot", detail);
		return fail("写入/回读校验失败 (%s)，且恢复原 vendor_boot 失败！备份位于 %s，请用 fastboot 刷回",
			    detail, backup_path);
	}

	close(fd);
	free(current);
	free(output);
	printf("回读校验通过\n");
	printf("更新完成: 当前槽位 %s 的 vendor_boot 已替换为新的 TWRP recovery\n", slot);
	printf("请重启到 Recovery 使新版 TWRP 生效\n");
	return 0;
}

static int cmd_test_repack(const char *current_path, const char *payload_path,
			   const char *meta_path, const char *output_path)
{
	struct update_meta meta;
	if (load_meta(meta_path, &meta) != 0)
		return -1;
	uint8_t *payload = NULL;
	size_t payload_len = 0;
	if (load_payload(payload_path, &meta, &payload, &payload_len) != 0)
		return -1;
	size_t image_len = 0;
	uint8_t *current = read_regular_file(current_path, NX_PARTITION_SIZE, &image_len);
	if (!current) {
		free(payload);
		return -1;
	}
	if (image_len != NX_PARTITION_SIZE) {
		free(current);
		free(payload);
		return fail("输入镜像大小不是 96 MiB");
	}
	char before_hex[65];
	sha256_hex(current, NX_PARTITION_SIZE, before_hex);
	uint8_t *output = NULL;
	uint64_t new_end = 0, vbmeta_len = 0;
	if (repack_vboot(current, &meta, payload, payload_len, &output, &new_end, &vbmeta_len) != 0) {
		free(current);
		free(payload);
		return -1;
	}
	free(current);
	free(payload);
	char after_hex[65];
	sha256_hex(output, NX_PARTITION_SIZE, after_hex);

	int fd = open(output_path, O_WRONLY | O_CREAT | O_TRUNC | O_CLOEXEC, 0644);
	if (fd < 0) {
		free(output);
		return fail("无法创建输出文件 %s: %s", output_path, strerror(errno));
	}
	int rc = write_all_fd(fd, output, NX_PARTITION_SIZE);
	if (rc == 0 && fsync(fd) != 0)
		rc = fail("同步输出文件失败: %s", strerror(errno));
	close(fd);
	if (rc != 0) {
		free(output);
		return -1;
	}
	free(output);
	printf("repack 完成: %s\n", output_path);
	printf("before_sha256=%s\n", before_hex);
	printf("after_sha256=%s\n", after_hex);
	printf("content_end=%" PRIu64 " vbmeta_size=%" PRIu64 "\n", new_end, vbmeta_len);
	return 0;
}

static void usage(FILE *f)
{
	fprintf(f, "Usage:\n"
		   "  nx819j-vendorboot-update --install PAYLOAD META [--dry-run] [--allow-system]\n"
		   "  nx819j-vendorboot-update --verify PAYLOAD META\n"
		   "  nx819j-vendorboot-update --test-repack CURRENT PAYLOAD META OUTPUT\n");
}

int main(int argc, char **argv)
{
	if (argc < 2) {
		usage(stderr);
		return 2;
	}
	int rc;
	if (strcmp(argv[1], "--install") == 0) {
		bool dry_run = false, allow_system = false;
		const char *pos[2] = {NULL, NULL};
		int npos = 0;
		for (int i = 2; i < argc; i++) {
			if (strcmp(argv[i], "--dry-run") == 0) {
				dry_run = true;
			} else if (strcmp(argv[i], "--allow-system") == 0) {
				allow_system = true;
			} else if (argv[i][0] == '-' && argv[i][1] == '-') {
				usage(stderr);
				return 2;
			} else if (npos < 2) {
				pos[npos++] = argv[i];
			} else {
				usage(stderr);
				return 2;
			}
		}
		if (npos != 2) {
			usage(stderr);
			return 2;
		}
		rc = cmd_install(pos[0], pos[1], dry_run, allow_system);
	} else if (strcmp(argv[1], "--verify") == 0) {
		if (argc != 4) {
			usage(stderr);
			return 2;
		}
		rc = cmd_verify(argv[2], argv[3]);
	} else if (strcmp(argv[1], "--test-repack") == 0) {
		if (argc != 6) {
			usage(stderr);
			return 2;
		}
		rc = cmd_test_repack(argv[2], argv[3], argv[4], argv[5]);
	} else {
		usage(stderr);
		return 2;
	}
	if (rc != 0) {
		fprintf(stderr, "错误: %s\n", g_error[0] ? g_error : "操作失败");
		return 1;
	}
	return 0;
}
