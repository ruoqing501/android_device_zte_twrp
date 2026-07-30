/*
 * xz -- 功能完整的 xz 命令行工具(压缩 + 解压),供 recovery 使用。
 *
 * 基于 external/lzma (7-Zip SDK liblzma) 的 XZ 容器编解码:
 *   压缩: Xz_Encode() 一次性编码
 *   解压: CXzUnpacker 流式解码(支持拼接的多 stream)
 *
 * 支持刷机脚本里常见的调用形式:
 *   xz file            -> file.xz(总是保留源文件)
 *   xz -c file         -> stdout
 *   xz -d file.xz      -> file
 *   xz -dc file.xz     -> stdout
 *   xz / xz -d         -> stdin -> stdout
 *   unxz == xz -d, xzcat == xz -dc(按 argv[0] 判断)
 * -0..-9 设置压缩级别,-k/-q/-f 静默接受。
 */

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "7zTypes.h"
#include "Alloc.h"
#include "Xz.h"
#include "XzEnc.h"
#include "LzmaEnc.h"

#define IN_BUF_SIZE  (1 << 16)
#define OUT_BUF_SIZE (1 << 16)

/* ---- FILE* 的 ISeqInStream / ISeqOutStream 适配器 ---- */

typedef struct
{
  ISeqInStream vt;
  FILE *file;
  int error;
} CFileSeqInStream;

static SRes FileSeqInStream_Read(const ISeqInStream *pp, void *buf, size_t *size)
{
  CFileSeqInStream *p = Z7_CONTAINER_FROM_VTBL_CLS(pp, CFileSeqInStream, vt);
  size_t n = fread(buf, 1, *size, p->file);
  if (n < *size && ferror(p->file))
    p->error = 1;
  *size = n;
  return p->error ? SZ_ERROR_READ : SZ_OK;
}

typedef struct
{
  ISeqOutStream vt;
  FILE *file;
  int error;
} CFileSeqOutStream;

static size_t FileSeqOutStream_Write(const ISeqOutStream *pp, const void *buf, size_t size)
{
  CFileSeqOutStream *p = Z7_CONTAINER_FROM_VTBL_CLS(pp, CFileSeqOutStream, vt);
  size_t n = fwrite(buf, 1, size, p->file);
  if (n != size)
    p->error = 1;
  return n;
}

static void FileSeqInStream_Init(CFileSeqInStream *p, FILE *file)
{
  p->vt.Read = FileSeqInStream_Read;
  p->file = file;
  p->error = 0;
}

static void FileSeqOutStream_Init(CFileSeqOutStream *p, FILE *file)
{
  p->vt.Write = FileSeqOutStream_Write;
  p->file = file;
  p->error = 0;
}

/* ---- 压缩 ---- */

static int xz_compress(FILE *in, FILE *out, int level)
{
  CFileSeqInStream inStream;
  CFileSeqOutStream outStream;
  CXzProps props;
  SRes res;

  FileSeqInStream_Init(&inStream, in);
  FileSeqOutStream_Init(&outStream, out);

  XzProps_Init(&props);
  props.lzma2Props.lzmaProps.level = level;

  res = Xz_Encode(&outStream.vt, &inStream.vt, &props, NULL);
  if (res == SZ_OK && (inStream.error || outStream.error))
    res = SZ_ERROR_WRITE;
  if (fflush(out) != 0)
    res = SZ_ERROR_WRITE;
  if (res != SZ_OK)
  {
    fprintf(stderr, "xz: encode failed (error %d)\n", (int)res);
    return 1;
  }
  return 0;
}

/* ---- 解压 ---- */

static int xz_decompress(FILE *in, FILE *out)
{
  static Byte inBuf[IN_BUF_SIZE];
  static Byte outBuf[OUT_BUF_SIZE];
  CXzUnpacker dec;
  size_t inPos = 0, inSize = 0;
  int eof = 0;

  XzUnpacker_Construct(&dec, &g_Alloc);
  XzUnpacker_Init(&dec);

  for (;;)
  {
    SizeT srcLen, destLen;
    ECoderStatus status;
    SRes res;

    if (inPos == inSize && !eof)
    {
      inSize = fread(inBuf, 1, IN_BUF_SIZE, in);
      inPos = 0;
      if (inSize == 0)
      {
        if (ferror(in))
        {
          fprintf(stderr, "xz: read error\n");
          XzUnpacker_Free(&dec);
          return 1;
        }
        eof = 1;
      }
    }

    srcLen = inSize - inPos;
    destLen = OUT_BUF_SIZE;
    res = XzUnpacker_Code(&dec, outBuf, &destLen,
        inBuf + inPos, &srcLen, eof, CODER_FINISH_ANY, &status);
    inPos += srcLen;

    if (destLen != 0 && fwrite(outBuf, 1, destLen, out) != destLen)
    {
      fprintf(stderr, "xz: write error\n");
      XzUnpacker_Free(&dec);
      return 1;
    }

    if (res != SZ_OK)
    {
      fprintf(stderr, "xz: decode failed (error %d): corrupt input?\n", (int)res);
      XzUnpacker_Free(&dec);
      return 1;
    }

    if (eof && inPos == inSize)
      break;
  }

  if (!XzUnpacker_IsStreamWasFinished(&dec))
  {
    fprintf(stderr, "xz: unexpected end of input\n");
    XzUnpacker_Free(&dec);
    return 1;
  }

  XzUnpacker_Free(&dec);
  if (fflush(out) != 0)
  {
    fprintf(stderr, "xz: write error\n");
    return 1;
  }
  return 0;
}

/* ---- CLI ---- */

static const char *g_prog = "xz";

static int usage_err(const char *arg)
{
  if (arg)
    fprintf(stderr, "%s: unrecognized option: %s\n", g_prog, arg);
  fprintf(stderr, "usage: %s [-d] [-c] [-k] [-q] [-f] [-0..-9] [file ...]\n", g_prog);
  return 1;
}

/* 去掉文件名末尾的 .xz 后缀,没有则返回 0 */
static int strip_xz_suffix(char *name)
{
  size_t len = strlen(name);
  if (len > 3 && strcmp(name + len - 3, ".xz") == 0)
  {
    name[len - 3] = '\0';
    return 1;
  }
  return 0;
}

static int process_one(const char *path, int decompress, int toStdout, int level)
{
  FILE *in = NULL, *out = NULL;
  char *outName = NULL;
  int rc;

  if (strcmp(path, "-") == 0)
  {
    in = stdin;
  }
  else
  {
    in = fopen(path, "rb");
    if (!in)
    {
      fprintf(stderr, "%s: %s: no such file or directory\n", g_prog, path);
      return 1;
    }
  }

  if (toStdout || in == stdin)
  {
    out = stdout;
  }
  else
  {
    outName = (char *)malloc(strlen(path) + 4);
    if (!outName)
    {
      fprintf(stderr, "%s: out of memory\n", g_prog);
      fclose(in);
      return 1;
    }
    strcpy(outName, path);
    if (decompress)
    {
      if (!strip_xz_suffix(outName))
      {
        fprintf(stderr, "%s: %s: filename does not end in .xz\n", g_prog, path);
        free(outName);
        fclose(in);
        return 1;
      }
    }
    else
    {
      strcat(outName, ".xz");
    }
    out = fopen(outName, "wb");
    if (!out)
    {
      fprintf(stderr, "%s: cannot create %s\n", g_prog, outName);
      free(outName);
      fclose(in);
      return 1;
    }
  }

  rc = decompress ? xz_decompress(in, out) : xz_compress(in, out, level);

  if (out != stdout)
    fclose(out);
  else
    fflush(out);
  if (in != stdin)
    fclose(in);

  /* 失败时删掉不完整的输出文件,避免刷机脚本误判 */
  if (rc != 0 && outName)
    remove(outName);
  free(outName);
  return rc;
}

int main(int argc, char **argv)
{
  int decompress = 0, toStdout = 0, level = 6;
  int i, rc = 0;
  const char *base;

  if (argc > 0 && argv[0] && argv[0][0])
  {
    base = strrchr(argv[0], '/');
    base = base ? base + 1 : argv[0];
    g_prog = base;
    if (strcmp(base, "unxz") == 0)
      decompress = 1;
    else if (strcmp(base, "xzcat") == 0)
      decompress = toStdout = 1;
  }

  for (i = 1; i < argc; i++)
  {
    const char *a = argv[i];
    if (a[0] == '-' && a[1] == '-' && a[2] != '\0')
    {
      if (strcmp(a, "--decompress") == 0 || strcmp(a, "--uncompress") == 0)
        decompress = 1;
      else if (strcmp(a, "--compress") == 0)
        decompress = 0;
      else if (strcmp(a, "--stdout") == 0 || strcmp(a, "--to-stdout") == 0)
        toStdout = 1;
      else if (strcmp(a, "--keep") == 0 || strcmp(a, "--quiet") == 0 ||
               strcmp(a, "--force") == 0)
        ; /* 静默接受 */
      else if (strcmp(a, "--help") == 0)
      {
        usage_err(NULL);
        return 0;
      }
      else
        return usage_err(a);
    }
    else if (a[0] == '-' && a[1] != '\0')
    {
      const char *p;
      if (strcmp(a, "--") == 0)
      {
        i++;
        break;
      }
      for (p = a + 1; *p; p++)
      {
        if (*p == 'd')
          decompress = 1;
        else if (*p == 'z')
          decompress = 0;
        else if (*p == 'c')
          toStdout = 1;
        else if (*p == 'k' || *p == 'q' || *p == 'f' || *p == 'v')
          ; /* 静默接受 */
        else if (*p >= '0' && *p <= '9')
          level = *p - '0';
        else
          return usage_err(a);
      }
    }
    else
    {
      /* 第一个文件名,参数解析结束 */
      break;
    }
  }

  if (i >= argc)
  {
    /* 没有文件参数:stdin -> stdout */
    return process_one("-", decompress, 1, level);
  }

  for (; i < argc; i++)
    if (process_one(argv[i], decompress, toStdout, level) != 0)
      rc = 1;

  return rc;
}
