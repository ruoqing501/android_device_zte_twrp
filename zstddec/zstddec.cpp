// zstddec - minimal streaming zstd decompressor for TWRP recovery.
// Usage: zstddec <input.zst> <output>
// Prints one progress line every 128 MiB so the GUI shows it is alive.
#include <cstdio>
#include <cstdlib>
#include <zstd.h>

#define CHUNK (128 * 1024)

int main(int argc, char** argv) {
    if (argc != 3) {
        fprintf(stderr, "usage: zstddec <input.zst> <output>\n");
        return 2;
    }
    FILE* in = fopen(argv[1], "rb");
    if (!in) {
        fprintf(stderr, "zstddec: cannot open %s\n", argv[1]);
        return 1;
    }
    FILE* out = fopen(argv[2], "wb");
    if (!out) {
        fprintf(stderr, "zstddec: cannot create %s\n", argv[2]);
        fclose(in);
        return 1;
    }

    ZSTD_DCtx* dctx = ZSTD_createDCtx();
    if (!dctx) {
        fprintf(stderr, "zstddec: ZSTD_createDCtx failed\n");
        fclose(in);
        fclose(out);
        return 1;
    }

    void* ibuf = malloc(CHUNK);
    void* obuf = malloc(CHUNK);
    int rc = 0;
    unsigned long long total = 0, next_report = 128ull << 20;
    size_t got;

    while ((got = fread(ibuf, 1, CHUNK, in)) > 0) {
        ZSTD_inBuffer zin = { ibuf, got, 0 };
        while (zin.pos < zin.size) {
            ZSTD_outBuffer zout = { obuf, CHUNK, 0 };
            size_t r = ZSTD_decompressStream(dctx, &zout, &zin);
            if (ZSTD_isError(r)) {
                fprintf(stderr, "zstddec: decompress error: %s\n", ZSTD_getErrorName(r));
                rc = 1;
                goto done;
            }
            if (zout.pos && fwrite(obuf, 1, zout.pos, out) != zout.pos) {
                fprintf(stderr, "zstddec: write failed (out of space?)\n");
                rc = 1;
                goto done;
            }
            total += zout.pos;
        }
        if (total >= next_report) {
            printf("zstddec: %llu MiB decompressed\n", total >> 20);
            next_report += 128ull << 20;
        }
    }
    if (ferror(in)) {
        fprintf(stderr, "zstddec: read error\n");
        rc = 1;
    }
    printf("zstddec: done, %llu MiB decompressed\n", total >> 20);

done:
    ZSTD_freeDCtx(dctx);
    free(ibuf);
    free(obuf);
    fclose(in);
    fclose(out);
    if (rc)
        remove(argv[2]);
    return rc;
}
