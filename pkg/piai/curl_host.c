// libcurl host boundary only. One handle pair per request. libcurl's callbacks
// run synchronously within step(), never across a Blood callback or a worker.
#include <curl/curl.h>
#include <limits.h>
#include <math.h>
#include <pthread.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>

#if LIBCURL_VERSION_NUM < 0x075500
#error "piai needs libcurl >= 7.85.0 (CURLOPT_PROTOCOLS_STR)"
#endif

typedef struct {
    CURL *easy;
    CURLM *multi;
    struct curl_slist *headers;
    uint8_t *buffer;
    size_t used, capacity;
    int added, paused, done;
    CURLcode result;
} Transfer;

// Layout matches piai.Meta. Only the TUI can request a JSON client-error body.
typedef struct {
    uint64_t status;
    int64_t retry_ms;
    int64_t should_retry;
    uint64_t terminal_diagnostics;
} Meta;

static pthread_once_t once = PTHREAD_ONCE_INIT;
static CURLcode initialized = CURLE_FAILED_INIT;
static void init(void) { initialized = curl_global_init(CURL_GLOBAL_DEFAULT); }

// Pause, rather than buffer the whole response, when a single perform has more
// than one full read available. libcurl redelivers the same chunk on unpause.
static size_t receive(char *p, size_t size, size_t count, void *opaque) {
    Transfer *t = opaque;
    if (!t->buffer || (size && count > SIZE_MAX / size)) return 0;
    size_t n = size * count;
    if (n > t->capacity) return 0;
    if (n > t->capacity - t->used) {
        t->paused = 1;
        return CURL_WRITEFUNC_PAUSE;
    }
    memcpy(t->buffer + t->used, p, n);
    t->used += n;
    return n;
}

void piai_curl_close(Transfer *t) {
    if (!t) return;
    if (t->added) curl_multi_remove_handle(t->multi, t->easy);
    if (t->easy) curl_easy_cleanup(t->easy);
    if (t->multi) curl_multi_cleanup(t->multi);
    curl_slist_free_all(t->headers);
    free(t);
}

// Blood supplies validated, NUL-terminated URL and header lines. libcurl takes
// its own copies, including the complete POST body, before this function returns.
Transfer *piai_curl_open(const uint8_t *url, size_t url_len,
                         const uint8_t *headers, size_t header_len,
                         const uint8_t *body, size_t body_len, uint64_t timeout_ms) {
    if (pthread_once(&once, init) || initialized != CURLE_OK) return NULL;
    if (!url_len || url[url_len - 1] || memchr(url, 0, url_len - 1) ||
        timeout_ms == 0 || timeout_ms > LONG_MAX || body_len > INT64_MAX) return NULL;
    const char *address = (const char *)url;
    // URL has already been canonicalized. Never allow a different cleartext host.
    int local = strncmp(address, "http://127.0.0.1:", sizeof("http://127.0.0.1:") - 1) == 0 ||
                strncmp(address, "http://127.0.0.1/", sizeof("http://127.0.0.1/") - 1) == 0 ||
                strncmp(address, "http://[::1]:", sizeof("http://[::1]:") - 1) == 0 ||
                strncmp(address, "http://[::1]/", sizeof("http://[::1]/") - 1) == 0;
    Transfer *t = calloc(1, sizeof(*t));
    if (!t) return NULL;
    t->easy = curl_easy_init();
    t->multi = curl_multi_init();
    if (!t->easy || !t->multi) goto fail;
    while (header_len) {
        const uint8_t *end = memchr(headers, 0, header_len);
        if (!end || end == headers) goto fail;
        struct curl_slist *next = curl_slist_append(t->headers, (const char *)headers);
        if (!next) goto fail;
        t->headers = next;
        header_len -= (size_t)(end - headers) + 1;
        headers = end + 1;
    }
#define SET(option, value) do { if (curl_easy_setopt(t->easy, option, value) != CURLE_OK) goto fail; } while (0)
    SET(CURLOPT_URL, address);
    SET(CURLOPT_PROTOCOLS_STR, local ? "http" : "https");
    SET(CURLOPT_DISALLOW_USERNAME_IN_URL, 1L);
    SET(CURLOPT_SSL_VERIFYPEER, 1L);
    SET(CURLOPT_SSL_VERIFYHOST, 2L);
    SET(CURLOPT_SSLVERSION, (long)CURL_SSLVERSION_TLSv1_2);
    SET(CURLOPT_FOLLOWLOCATION, 0L);
    SET(CURLOPT_MAXREDIRS, 0L);
    SET(CURLOPT_UNRESTRICTED_AUTH, 0L);
    SET(CURLOPT_PROXY, "");
    SET(CURLOPT_NETRC, (long)CURL_NETRC_IGNORED);
    SET(CURLOPT_VERBOSE, 0L);
    SET(CURLOPT_NOSIGNAL, 1L);
    SET(CURLOPT_TIMEOUT_MS, (long)timeout_ms);
    SET(CURLOPT_CONNECTTIMEOUT_MS, timeout_ms < 30000 ? (long)timeout_ms : 30000L);
    SET(CURLOPT_POST, 1L);
    SET(CURLOPT_HTTPHEADER, t->headers);
    SET(CURLOPT_POSTFIELDSIZE_LARGE, (curl_off_t)body_len);
    SET(CURLOPT_COPYPOSTFIELDS, body_len ? (const char *)body : "");
    SET(CURLOPT_WRITEFUNCTION, receive);
    SET(CURLOPT_WRITEDATA, t);
#undef SET
    if (curl_multi_add_handle(t->multi, t->easy) != CURLM_OK) goto fail;
    t->added = 1;
    return t;
fail:
    piai_curl_close(t);
    return NULL;
}

static const char *header(CURL *easy, const char *name) {
    struct curl_header *h = NULL;
    return curl_easy_header(easy, name, 0, CURLH_HEADER, -1, &h) == CURLHE_OK ? h->value : NULL;
}

static void read_retry(CURL *easy, Meta *m) {
    const char *hint = header(easy, "x-should-retry");
    if (hint && !strcmp(hint, "false")) m->should_retry = -1;
    if (hint && !strcmp(hint, "true")) m->should_retry = 1;
    const char *v = header(easy, "retry-after-ms");
    double scale = 1.0;
    if (!v) {
        v = header(easy, "retry-after");
        scale = 1000.0;
    }
    if (!v) return;
    char *end = NULL;
    double ms = strtod(v, &end) * scale;
    if (end != v && !*end && isfinite(ms) && ms >= 0) {
        m->retry_ms = ms > 60000 ? 60001 : (int64_t)ms;
    } else {
        curl_off_t secs = 0;
        if (!curl_easy_getinfo(easy, CURLINFO_RETRY_AFTER, &secs) && secs > 0)
            m->retry_ms = secs > 60 ? 60001 : (int64_t)secs * 1000;
    }
}

// >0: body bytes, 0: EOF or HTTP failure, -1: poll tick, -2: I/O error,
// -3: TLS error, -4: timeout. If a final read also failed, deliver bytes first.
int32_t piai_curl_step(Transfer *t, uint8_t *buffer, size_t cap, Meta *m) {
    if (!t || !buffer || !m || cap < CURL_MAX_WRITE_SIZE || cap > INT32_MAX) return -2;
    t->buffer = buffer;
    t->capacity = cap;
    t->used = 0;
    if (t->paused) {
        t->paused = 0;
        if (curl_easy_pause(t->easy, CURLPAUSE_CONT) != CURLE_OK) goto fail;
    }
    if (!t->done && !t->paused) {
        int running = 0, queued = 0;
        if (curl_multi_perform(t->multi, &running) != CURLM_OK) goto fail;
        CURLMsg *msg;
        while ((msg = curl_multi_info_read(t->multi, &queued))) {
            if (msg->msg == CURLMSG_DONE) {
                t->done = 1;
                t->result = msg->data.result;
            }
        }
        if (!running && !t->done) goto fail;
    }
    t->buffer = NULL;
    long status = 0;
    if (curl_easy_getinfo(t->easy, CURLINFO_RESPONSE_CODE, &status) != CURLE_OK) return -2;
    m->status = status > 0 ? (uint64_t)status : 0;
    if (status >= 300 && (t->used || t->done)) {
        read_retry(t->easy, m);
        if (t->done && t->result != CURLE_OK) return -2;
        // Deliver bounded chunks to the separate error parser, never the SSE
        // consumer. Ordinary calls and retryable/server failures stay opaque.
        if (m->terminal_diagnostics && status >= 400 && status < 500 && t->used &&
            status != 408 && status != 409 && status != 429 && m->should_retry <= 0) {
            const char *type = header(t->easy, "Content-Type");
            size_t n = sizeof("application/json") - 1;
            if (type && !strncasecmp(type, "application/json", n) &&
                (!type[n] || type[n] == ';' || type[n] == ' ')) return (int32_t)t->used;
        }
        return 0;
    }
    if (t->used) return (int32_t)t->used;
    if (!t->done) return curl_multi_poll(t->multi, NULL, 0, 50, NULL) == CURLM_OK ? -1 : -2;
    switch (t->result) {
        case CURLE_OK: return 0;
        case CURLE_OPERATION_TIMEDOUT: return -4;
        case CURLE_PEER_FAILED_VERIFICATION:
        case CURLE_SSL_CACERT_BADFILE:
        case CURLE_SSL_CONNECT_ERROR: return -3;
        default: return -2;
    }
fail:
    t->buffer = NULL;
    return -2;
}
