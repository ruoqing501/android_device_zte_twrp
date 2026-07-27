/*
 * nxdl - minimal HTTP/HTTPS downloader for TWRP recovery (NX809J)
 *
 * Usage: nxdl <url> <outfile>
 *
 * Plain sockets + boringssl (libssl/libcrypto are recovery_available).
 * Sends an HTTP/1.0 request so servers answer with a delimited body
 * (no chunked encoding). Follows up to 5 redirects.
 * TLS certificate verification is disabled (recovery has no CA store);
 * verify the downloaded zip yourself before flashing.
 */

#include <errno.h>
#include <fcntl.h>
#include <netdb.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <unistd.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/types.h>

#include <openssl/ssl.h>
#include <openssl/err.h>

#define BUF_SIZE 65536
#define MAX_REDIRECTS 5
#define CONNECT_TIMEOUT_SEC 15
#define READ_TIMEOUT_SEC 30

struct url_parts {
    bool tls;
    char host[256];
    char port[8];
    char path[1024];
};

static int parse_url(const char* url, struct url_parts* u) {
    memset(u, 0, sizeof(*u));
    strcpy(u->port, "80");
    strcpy(u->path, "/");
    const char* p = url;
    if (strncmp(p, "https://", 8) == 0) {
        u->tls = true;
        strcpy(u->port, "443");
        p += 8;
    } else if (strncmp(p, "http://", 7) == 0) {
        p += 7;
    } else {
        fprintf(stderr, "nxdl: url must start with http:// or https://\n");
        return -1;
    }
    const char* slash = strchr(p, '/');
    size_t hostlen = slash ? (size_t)(slash - p) : strlen(p);
    const char* colon = (const char*)memchr(p, ':', hostlen);
    size_t namelen = colon ? (size_t)(colon - p) : hostlen;
    if (namelen == 0 || namelen >= sizeof(u->host)) {
        fprintf(stderr, "nxdl: bad host in url\n");
        return -1;
    }
    memcpy(u->host, p, namelen);
    if (colon) {
        size_t portlen = hostlen - namelen - 1;
        if (portlen == 0 || portlen >= sizeof(u->port)) {
            fprintf(stderr, "nxdl: bad port in url\n");
            return -1;
        }
        memcpy(u->port, colon + 1, portlen);
    }
    if (slash)
        snprintf(u->path, sizeof(u->path), "%s", slash);
    return 0;
}

static int tcp_connect(const char* host, const char* port) {
    struct addrinfo hints, *res, *rp;
    memset(&hints, 0, sizeof(hints));
    hints.ai_family = AF_UNSPEC;
    hints.ai_socktype = SOCK_STREAM;
    int rc = getaddrinfo(host, port, &hints, &res);
    if (rc != 0) {
        fprintf(stderr, "nxdl: DNS lookup failed for %s: %s\n", host, gai_strerror(rc));
        return -1;
    }
    int fd = -1;
    for (rp = res; rp; rp = rp->ai_next) {
        fd = socket(rp->ai_family, rp->ai_socktype, rp->ai_protocol);
        if (fd < 0)
            continue;
        struct timeval tv = { CONNECT_TIMEOUT_SEC, 0 };
        setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof(tv));
        setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &tv, sizeof(tv));
        if (connect(fd, rp->ai_addr, rp->ai_addrlen) == 0)
            break;
        close(fd);
        fd = -1;
    }
    freeaddrinfo(res);
    if (fd < 0)
        fprintf(stderr, "nxdl: connect to %s:%s failed: %s\n", host, port, strerror(errno));
    else {
        struct timeval tv = { READ_TIMEOUT_SEC, 0 };
        setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof(tv));
    }
    return fd;
}

/* stream wrapper: plain socket or SSL */
struct io {
    int fd;
    SSL* ssl;
};

static int io_read(struct io* io, void* buf, int len) {
    return io->ssl ? SSL_read(io->ssl, buf, len) : (int)read(io->fd, buf, len);
}

static int io_write_all(struct io* io, const void* buf, int len) {
    const char* p = (const char*)buf;
    while (len > 0) {
        int n = io->ssl ? SSL_write(io->ssl, p, len) : (int)write(io->fd, p, len);
        if (n <= 0)
            return -1;
        p += n;
        len -= n;
    }
    return 0;
}

/* read one header line (\r\n terminated), returns length or <=0 on error */
static int io_readline(struct io* io, char* buf, int maxlen) {
    int i = 0;
    while (i < maxlen - 1) {
        char c;
        int n = io_read(io, &c, 1);
        if (n <= 0)
            return -1;
        if (c == '\n')
            break;
        if (c != '\r')
            buf[i++] = c;
    }
    buf[i] = 0;
    return i;
}

static int fetch(const char* url, const char* outfile, int redirects_left);

static int download_once(const char* url, const char* outfile, int redirects_left) {
    struct url_parts u;
    if (parse_url(url, &u) != 0)
        return 1;

    struct io io = { -1, NULL };
    /* declared up front: goto fail must not bypass initializations */
    int status = 0;
    long content_length = -1;
    char location[1500] = "";
    io.fd = tcp_connect(u.host, u.port);
    if (io.fd < 0)
        return 1;

    SSL_CTX* ctx = NULL;
    if (u.tls) {
        ctx = SSL_CTX_new(TLS_client_method());
        SSL_CTX_set_verify(ctx, SSL_VERIFY_NONE, NULL);
        io.ssl = SSL_new(ctx);
        SSL_set_fd(io.ssl, io.fd);
        SSL_set_tlsext_host_name(io.ssl, u.host);
        if (SSL_connect(io.ssl) != 1) {
            fprintf(stderr, "nxdl: TLS handshake with %s failed\n", u.host);
            goto fail;
        }
    }

    {
        char req[1600];
        snprintf(req, sizeof(req),
                 "GET %s HTTP/1.0\r\nHost: %s\r\nUser-Agent: nxdl/1.0\r\nAccept: */*\r\n\r\n",
                 u.path, u.host);
        if (io_write_all(&io, req, strlen(req)) != 0)
            goto fail;
    }

    /* status line */
    char line[1500];
    if (io_readline(&io, line, sizeof(line)) <= 0) {
        fprintf(stderr, "nxdl: no response from %s\n", u.host);
        goto fail;
    }
    sscanf(line, "HTTP/%*s %d", &status);
    printf("nxdl: %s -> HTTP %d\n", url, status);

    /* headers */
    while (io_readline(&io, line, sizeof(line)) > 0) {
        if (strncasecmp(line, "Content-Length:", 15) == 0)
            content_length = atol(line + 15);
        else if (strncasecmp(line, "Location:", 9) == 0) {
            const char* v = line + 9;
            while (*v == ' ') v++;
            snprintf(location, sizeof(location), "%s", v);
        }
    }

    if (status == 301 || status == 302 || status == 303 || status == 307 || status == 308) {
        if (!location[0]) {
            fprintf(stderr, "nxdl: redirect without Location header\n");
            goto fail;
        }
        if (redirects_left <= 0) {
            fprintf(stderr, "nxdl: too many redirects\n");
            goto fail;
        }
        if (io.ssl) { SSL_shutdown(io.ssl); }
        /* relative redirect: keep scheme+host, replace path */
        if (location[0] == '/') {
            char abs[1600];
            snprintf(abs, sizeof(abs), "%s://%s%s%s", u.tls ? "https" : "http",
                     u.host,
                     (strcmp(u.port, u.tls ? "443" : "80") == 0) ? "" : ":",
                     (strcmp(u.port, u.tls ? "443" : "80") == 0) ? "" : u.port);
            strncat(abs, location, sizeof(abs) - strlen(abs) - 1);
            snprintf(location, sizeof(location), "%s", abs);
        }
        if (io.ssl) { SSL_free(io.ssl); }
        if (ctx) SSL_CTX_free(ctx);
        close(io.fd);
        return download_once(location, outfile, redirects_left - 1);
    }

    if (status != 200) {
        fprintf(stderr, "nxdl: unexpected HTTP status %d\n", status);
        goto fail;
    }

    {
        int out = open(outfile, O_WRONLY | O_CREAT | O_TRUNC, 0644);
        if (out < 0) {
            fprintf(stderr, "nxdl: cannot write %s: %s\n", outfile, strerror(errno));
            goto fail;
        }
        char buf[BUF_SIZE];
        long total = 0;
        int last_pct = -1;
        while (1) {
            int n = io_read(&io, buf, sizeof(buf));
            if (n < 0) {
                fprintf(stderr, "nxdl: read error after %ld bytes\n", total);
                close(out);
                goto fail;
            }
            if (n == 0)
                break; /* Connection: close => EOF ends body */
            if (write(out, buf, n) != n) {
                fprintf(stderr, "nxdl: write error: %s\n", strerror(errno));
                close(out);
                goto fail;
            }
            total += n;
            if (content_length > 0) {
                int pct = (int)(total * 100 / content_length);
                if (pct != last_pct && pct % 2 == 0) {
                    printf("nxdl: %d%% (%ld/%ld bytes)\n", pct, total, content_length);
                    fflush(stdout);
                    last_pct = pct;
                }
            } else if ((total & 0x3FFFFF) < BUF_SIZE) {
                printf("nxdl: %ld bytes...\n", total);
                fflush(stdout);
            }
        }
        close(out);
        if (content_length > 0 && total != content_length)
            fprintf(stderr, "nxdl: WARNING size mismatch: got %ld, expected %ld\n", total, content_length);
        printf("nxdl: done, %ld bytes saved to %s\n", total, outfile);
    }

    if (io.ssl) { SSL_shutdown(io.ssl); SSL_free(io.ssl); }
    if (ctx) SSL_CTX_free(ctx);
    close(io.fd);
    return 0;

fail:
    if (io.ssl) SSL_free(io.ssl);
    if (ctx) SSL_CTX_free(ctx);
    if (io.fd >= 0) close(io.fd);
    return 1;
}

int main(int argc, char** argv) {
    if (argc != 3) {
        fprintf(stderr, "usage: nxdl <url> <outfile>\n");
        return 2;
    }
    SSL_library_init();
    SSL_load_error_strings();
    return download_once(argv[1], argv[2], MAX_REDIRECTS);
}
