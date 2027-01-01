/* main.c -- cross-language conformance implementation for the "generic data
 * receive integrity" wire protocol (SPEC.md, wire v0.2).
 *
 * Pure C11, standard library only.  The JSON parser/serializer and the UTC
 * RFC3339 validation are hand written on purpose (they are part of the task).
 *
 * stdin  : {"task":"assess"|"adapter","cases":[...]}
 * stdout : {"language":"c","results":[...],"notes":[...]}
 */
#define _CRT_SECURE_NO_WARNINGS 1
#include <ctype.h>
#include <errno.h>
#include <math.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#ifdef _WIN32
#include <io.h>
#include <fcntl.h>
#endif

/* ====================================================================== */
/* A. memory helpers + growable byte buffer                               */
/* ====================================================================== */

static void *xmalloc(size_t n) {
    void *p = malloc(n ? n : 1);
    if (!p) { fputs("out of memory\n", stderr); exit(70); }
    return p;
}

static void *xrealloc(void *p, size_t n) {
    void *q = realloc(p, n ? n : 1);
    if (!q) { fputs("out of memory\n", stderr); exit(70); }
    return q;
}

static char *xstrdup(const char *s) {
    size_t n = strlen(s);
    char *p = (char *)xmalloc(n + 1);
    memcpy(p, s, n + 1);
    return p;
}

static char *xmemncpy(const char *s, size_t n) {
    char *p = (char *)xmalloc(n + 1);
    if (n) memcpy(p, s, n);
    p[n] = '\0';
    return p;
}

typedef struct { char *p; size_t len, cap; } Buf;

static void buf_init(Buf *b) { b->p = NULL; b->len = 0; b->cap = 0; }
static void buf_free(Buf *b) { free(b->p); b->p = NULL; b->len = 0; b->cap = 0; }

static void buf_reserve(Buf *b, size_t extra) {
    if (b->cap >= b->len + extra + 1) return;
    size_t nc = b->cap ? b->cap : 128;
    while (nc < b->len + extra + 1) {
        if (nc > ((size_t)-1) / 2) { fputs("buffer overflow\n", stderr); exit(70); }
        nc *= 2;
    }
    b->p = (char *)xrealloc(b->p, nc);
    b->cap = nc;
}

static void buf_putn(Buf *b, const char *s, size_t n) {
    buf_reserve(b, n);
    if (n) memcpy(b->p + b->len, s, n);
    b->len += n;
    b->p[b->len] = '\0';
}

static void buf_puts(Buf *b, const char *s) { buf_putn(b, s, strlen(s)); }
static void buf_putc(Buf *b, char c) { buf_putn(b, &c, 1); }

static void buf_printf(Buf *b, const char *fmt, ...) {
    va_list ap, ap2;
    va_start(ap, fmt);
    va_copy(ap2, ap);
    int n = vsnprintf(NULL, 0, fmt, ap);
    va_end(ap);
    if (n > 0) {
        buf_reserve(b, (size_t)n);
        vsnprintf(b->p + b->len, (size_t)n + 1, fmt, ap2);
        b->len += (size_t)n;
    }
    va_end(ap2);
}

static void buf_utf8(Buf *b, unsigned long cp) {
    if (cp < 0x80UL) {
        buf_putc(b, (char)cp);
    } else if (cp < 0x800UL) {
        buf_putc(b, (char)(0xC0UL | (cp >> 6)));
        buf_putc(b, (char)(0x80UL | (cp & 0x3FUL)));
    } else if (cp < 0x10000UL) {
        buf_putc(b, (char)(0xE0UL | (cp >> 12)));
        buf_putc(b, (char)(0x80UL | ((cp >> 6) & 0x3FUL)));
        buf_putc(b, (char)(0x80UL | (cp & 0x3FUL)));
    } else {
        buf_putc(b, (char)(0xF0UL | (cp >> 18)));
        buf_putc(b, (char)(0x80UL | ((cp >> 12) & 0x3FUL)));
        buf_putc(b, (char)(0x80UL | ((cp >> 6) & 0x3FUL)));
        buf_putc(b, (char)(0x80UL | (cp & 0x3FUL)));
    }
}

/* ====================================================================== */
/* B. minimal JSON parser                                                 */
/* ====================================================================== */

typedef enum { J_NULL = 0, J_BOOL, J_NUM, J_STR, J_ARR, J_OBJ } JType;

typedef struct JVal JVal;
struct JVal {
    JType type;
    int b;              /* J_BOOL */
    int is_int;         /* J_NUM: literal had no '.' / 'e' / 'E' */
    int int_ok;         /* J_NUM: integer literal fits in long long */
    long long inum;     /* J_NUM: integer value when int_ok */
    double dnum;        /* J_NUM: double value */
    char *s;            /* J_STR: NUL terminated UTF-8 */
    JVal **items;       /* J_ARR */
    size_t n;
    char **keys;        /* J_OBJ */
    JVal **vals;
    size_t nkv;
};

static JVal *new_val(JType t) {
    JVal *v = (JVal *)xmalloc(sizeof(JVal));
    memset(v, 0, sizeof(*v));
    v->type = t;
    return v;
}

static void free_val(JVal *v) {
    if (!v) return;
    switch (v->type) {
    case J_STR:
        free(v->s);
        break;
    case J_ARR:
        for (size_t i = 0; i < v->n; i++) free_val(v->items[i]);
        free(v->items);
        break;
    case J_OBJ:
        for (size_t i = 0; i < v->nkv; i++) { free(v->keys[i]); free_val(v->vals[i]); }
        free(v->keys);
        free(v->vals);
        break;
    default:
        break;
    }
    free(v);
}

typedef struct { const char *s; size_t len, pos; int err; int depth; } JP;

static int is_dig(char c) { return c >= '0' && c <= '9'; }

static void jp_ws(JP *p) {
    while (p->pos < p->len) {
        char c = p->s[p->pos];
        if (c == ' ' || c == '\t' || c == '\n' || c == '\r') p->pos++;
        else break;
    }
}

static int hex4(const char *s, unsigned *out) {
    unsigned v = 0;
    for (int i = 0; i < 4; i++) {
        char c = s[i];
        unsigned d;
        if (c >= '0' && c <= '9') d = (unsigned)(c - '0');
        else if (c >= 'a' && c <= 'f') d = (unsigned)(c - 'a' + 10);
        else if (c >= 'A' && c <= 'F') d = (unsigned)(c - 'A' + 10);
        else return 0;
        v = (v << 4) | d;
    }
    *out = v;
    return 1;
}

static char *jp_string_raw(JP *p) {
    if (p->pos >= p->len || p->s[p->pos] != '"') { p->err = 1; return NULL; }
    p->pos++;
    Buf b;
    buf_init(&b);
    buf_puts(&b, "");
    while (p->pos < p->len) {
        unsigned char c = (unsigned char)p->s[p->pos++];
        if (c == '"') return b.p;
        if (c == '\\') {
            if (p->pos >= p->len) { p->err = 1; buf_free(&b); return NULL; }
            char e = p->s[p->pos++];
            switch (e) {
            case '"': buf_putc(&b, '"'); break;
            case '\\': buf_putc(&b, '\\'); break;
            case '/': buf_putc(&b, '/'); break;
            case 'b': buf_putc(&b, '\b'); break;
            case 'f': buf_putc(&b, '\f'); break;
            case 'n': buf_putc(&b, '\n'); break;
            case 'r': buf_putc(&b, '\r'); break;
            case 't': buf_putc(&b, '\t'); break;
            case 'u': {
                unsigned cp = 0;
                if (p->pos + 4 > p->len || !hex4(p->s + p->pos, &cp)) {
                    p->err = 1; buf_free(&b); return NULL;
                }
                p->pos += 4;
                if (cp >= 0xD800u && cp <= 0xDBFFu) {
                    unsigned lo = 0;
                    if (p->pos + 6 > p->len || p->s[p->pos] != '\\' || p->s[p->pos + 1] != 'u' ||
                        !hex4(p->s + p->pos + 2, &lo) || lo < 0xDC00u || lo > 0xDFFFu) {
                        p->err = 1; buf_free(&b); return NULL;
                    }
                    p->pos += 6;
                    cp = 0x10000u + ((cp - 0xD800u) << 10) + (lo - 0xDC00u);
                } else if (cp >= 0xDC00u && cp <= 0xDFFFu) {
                    p->err = 1; buf_free(&b); return NULL;
                }
                buf_utf8(&b, cp);
                break;
            }
            default:
                p->err = 1; buf_free(&b); return NULL;
            }
        } else if (c < 0x20u) {
            p->err = 1; buf_free(&b); return NULL;
        } else {
            buf_putc(&b, (char)c);
        }
    }
    p->err = 1;
    buf_free(&b);
    return NULL;
}

static JVal *jp_number(JP *p) {
    size_t start = p->pos;
    size_t i = p->pos;
    int is_float = 0;
    if (i < p->len && p->s[i] == '-') i++;
    if (i >= p->len) { p->err = 1; return NULL; }
    if (p->s[i] == '0') {
        i++;
    } else if (p->s[i] >= '1' && p->s[i] <= '9') {
        while (i < p->len && is_dig(p->s[i])) i++;
    } else {
        p->err = 1; return NULL;
    }
    if (i < p->len && p->s[i] == '.') {
        is_float = 1;
        i++;
        if (i >= p->len || !is_dig(p->s[i])) { p->err = 1; return NULL; }
        while (i < p->len && is_dig(p->s[i])) i++;
    }
    if (i < p->len && (p->s[i] == 'e' || p->s[i] == 'E')) {
        is_float = 1;
        i++;
        if (i < p->len && (p->s[i] == '+' || p->s[i] == '-')) i++;
        if (i >= p->len || !is_dig(p->s[i])) { p->err = 1; return NULL; }
        while (i < p->len && is_dig(p->s[i])) i++;
    }
    char *tmp = xmemncpy(p->s + start, i - start);
    p->pos = i;

    JVal *v = new_val(J_NUM);
    v->is_int = !is_float;
    v->dnum = strtod(tmp, NULL);
    if (!is_float) {
        char *end = NULL;
        errno = 0;
        long long iv = strtoll(tmp, &end, 10);
        v->int_ok = (errno == 0 && end != NULL && *end == '\0');
        v->inum = iv;
    }
    free(tmp);
    return v;
}

static JVal *jp_value(JP *p);

static JVal *jp_array(JP *p) {
    p->pos++; /* '[' */
    JVal *v = new_val(J_ARR);
    jp_ws(p);
    if (p->pos < p->len && p->s[p->pos] == ']') { p->pos++; return v; }
    for (;;) {
        jp_ws(p);
        JVal *it = jp_value(p);
        if (!it) { free_val(v); return NULL; }
        v->items = (JVal **)xrealloc(v->items, sizeof(JVal *) * (v->n + 1));
        v->items[v->n++] = it;
        jp_ws(p);
        if (p->pos < p->len && p->s[p->pos] == ',') { p->pos++; continue; }
        if (p->pos < p->len && p->s[p->pos] == ']') { p->pos++; return v; }
        p->err = 1; free_val(v); return NULL;
    }
}

static JVal *jp_object(JP *p) {
    p->pos++; /* '{' */
    JVal *v = new_val(J_OBJ);
    jp_ws(p);
    if (p->pos < p->len && p->s[p->pos] == '}') { p->pos++; return v; }
    for (;;) {
        jp_ws(p);
        char *key = jp_string_raw(p);
        if (!key) { p->err = 1; free_val(v); return NULL; }
        jp_ws(p);
        if (p->pos >= p->len || p->s[p->pos] != ':') { free(key); p->err = 1; free_val(v); return NULL; }
        p->pos++;
        jp_ws(p);
        JVal *val = jp_value(p);
        if (!val) { free(key); free_val(v); return NULL; }
        v->keys = (char **)xrealloc(v->keys, sizeof(char *) * (v->nkv + 1));
        v->vals = (JVal **)xrealloc(v->vals, sizeof(JVal *) * (v->nkv + 1));
        v->keys[v->nkv] = key;
        v->vals[v->nkv] = val;
        v->nkv++;
        jp_ws(p);
        if (p->pos < p->len && p->s[p->pos] == ',') { p->pos++; continue; }
        if (p->pos < p->len && p->s[p->pos] == '}') { p->pos++; return v; }
        p->err = 1; free_val(v); return NULL;
    }
}

static JVal *jp_value(JP *p) {
    if (p->err) return NULL;
    if (p->depth > 200) { p->err = 1; return NULL; }
    jp_ws(p);
    if (p->pos >= p->len) { p->err = 1; return NULL; }
    char c = p->s[p->pos];
    if (c == '{') {
        JVal *v;
        p->depth++;
        v = jp_object(p);
        p->depth--;
        return v;
    }
    if (c == '[') {
        JVal *v;
        p->depth++;
        v = jp_array(p);
        p->depth--;
        return v;
    }
    if (c == '"') {
        char *s = jp_string_raw(p);
        if (!s) return NULL;
        JVal *v = new_val(J_STR);
        v->s = s;
        return v;
    }
    if (c == 't') {
        if (p->pos + 4 <= p->len && memcmp(p->s + p->pos, "true", 4) == 0) {
            p->pos += 4;
            JVal *v = new_val(J_BOOL);
            v->b = 1;
            return v;
        }
        p->err = 1; return NULL;
    }
    if (c == 'f') {
        if (p->pos + 5 <= p->len && memcmp(p->s + p->pos, "false", 5) == 0) {
            p->pos += 5;
            JVal *v = new_val(J_BOOL);
            v->b = 0;
            return v;
        }
        p->err = 1; return NULL;
    }
    if (c == 'n') {
        if (p->pos + 4 <= p->len && memcmp(p->s + p->pos, "null", 4) == 0) {
            p->pos += 4;
            return new_val(J_NULL);
        }
        p->err = 1; return NULL;
    }
    if (c == '-' || is_dig(c)) return jp_number(p);
    p->err = 1;
    return NULL;
}

static JVal *obj_get(const JVal *o, const char *key) {
    if (!o || o->type != J_OBJ) return NULL;
    for (size_t i = 0; i < o->nkv; i++) {
        if (strcmp(o->keys[i], key) == 0) return o->vals[i];
    }
    return NULL;
}

/* ====================================================================== */
/* C. UTC RFC3339 validation / epoch conversion                           */
/* ====================================================================== */

static int is_leap(long long y) { return (y % 4 == 0 && y % 100 != 0) || (y % 400 == 0); }

static int days_in_month(long long y, int m) {
    static const int dm[12] = { 31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31 };
    if (m < 1 || m > 12) return 0;
    if (m == 2 && is_leap(y)) return 29;
    return dm[m - 1];
}

static long long days_from_civil(long long y, int m, int d) {
    long long era, yoe, doy, doe;
    y -= (m <= 2) ? 1 : 0;
    era = (y >= 0 ? y : y - 399) / 400;
    yoe = y - era * 400;                                  /* [0, 399] */
    doy = (153LL * (m + (m > 2 ? -3 : 9)) + 2) / 5 + d - 1;
    doe = yoe * 365 + yoe / 4 - yoe / 100 + doy;
    return era * 146097 + doe - 719468;
}

static void civil_from_days(long long z, long long *py, int *pm, int *pd) {
    long long era, doe, yoe, y, doy, mp;
    int d, m;
    z += 719468;
    era = (z >= 0 ? z : z - 146096) / 146097;
    doe = z - era * 146097;
    yoe = (doe - doe / 1460 + doe / 36524 - doe / 146096) / 365;
    y = yoe + era * 400;
    doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    mp = (5 * doy + 2) / 153;
    d = (int)(doy - (153 * mp + 2) / 5 + 1);
    m = (int)(mp < 10 ? mp + 3 : mp - 9);
    y += (m <= 2) ? 1 : 0;
    *py = y; *pm = m; *pd = d;
}

static int parse_digits_n(const char *s, size_t n, int *out) {
    int v = 0;
    for (size_t i = 0; i < n; i++) {
        if (!is_dig(s[i])) return 0;
        v = v * 10 + (s[i] - '0');
    }
    *out = v;
    return 1;
}

/* Strict UTC form: YYYY-MM-DDTHH:MM:SS[.fraction]Z with real calendar check. */
static int parse_utc_rfc3339(const char *s, long long *epoch_out) {
    size_t n, i;
    int Y, M, D, h, mi, se;
    long long days;
    if (!s) return 0;
    n = strlen(s);
    if (n < 20) return 0;
    if (s[4] != '-' || s[7] != '-' || s[10] != 'T' || s[13] != ':' || s[16] != ':') return 0;
    if (!parse_digits_n(s, 4, &Y) || !parse_digits_n(s + 5, 2, &M) || !parse_digits_n(s + 8, 2, &D)) return 0;
    if (!parse_digits_n(s + 11, 2, &h) || !parse_digits_n(s + 14, 2, &mi) || !parse_digits_n(s + 17, 2, &se)) return 0;
    i = 19;
    if (i < n && s[i] == '.') {
        size_t fs;
        i++;
        fs = i;
        while (i < n && is_dig(s[i])) i++;
        if (i == fs) return 0;
    }
    if (i != n - 1 || s[i] != 'Z') return 0;
    if (M < 1 || M > 12) return 0;
    if (D < 1 || D > days_in_month(Y, M)) return 0;
    if (h > 23 || mi > 59 || se > 59) return 0;
    days = days_from_civil(Y, M, D);
    if (epoch_out) *epoch_out = days * 86400LL + (long long)h * 3600LL + (long long)mi * 60LL + (long long)se;
    return 1;
}

static void fmt_utc(long long epoch, char *out, size_t outsz) {
    long long days = epoch / 86400LL;
    long long rem = epoch % 86400LL;
    long long y;
    int m, d;
    if (rem < 0) { rem += 86400LL; days -= 1; }
    civil_from_days(days, &y, &m, &d);
    snprintf(out, outsz, "%04lld-%02d-%02dT%02lld:%02lld:%02lldZ",
             y, m, d, rem / 3600LL, (rem % 3600LL) / 60LL, rem % 60LL);
}

/* ====================================================================== */
/* D. tri-state gates, constructor guard, decision kernel                 */
/* ====================================================================== */

typedef enum { TRI_NULL = 0, TRI_FALSE = 1, TRI_TRUE = 2 } Tri;

/* Five gates.  record_errors uses an explicit presence flag so that
 * "null / unknown" is never conflated with the integer 0. */
typedef struct {
    Tri se;                 /* source_exhausted */
    int has_err;            /* 0 => record_errors is null */
    long long err;
    Tri scp;                /* scope_coverage_proven */
    Tri ex;                 /* results_exhausted */
    Tri cap;                /* cap_has_more (inverted polarity) */
} Bundle;

typedef struct {
    const char *fetch_status;
    int is_truncated;
    int complete_for_requested_scope;
    const char *completeness_category;
    const char *completeness_basis;
    const char *deficiencies[5];  /* At most one per gate, or just the terminal status. */
    size_t ndeficiencies;
} Assessment;

static int tri_from_json(const JVal *v, Tri *out) {
    if (!v) return 0;
    if (v->type == J_NULL) { *out = TRI_NULL; return 1; }
    if (v->type == J_BOOL) { *out = v->b ? TRI_TRUE : TRI_FALSE; return 1; }
    return 0;
}

/* Returns 1 when the bundle passes the constructor guard.  On failure the
 * human readable reason is written into err (ASCII). */
static int guard_bundle(const JVal *bundle, Bundle *out, char *err, size_t errsz) {
    JVal *v;
    memset(out, 0, sizeof(*out));
    if (!bundle || bundle->type != J_OBJ) {
        snprintf(err, errsz, "bundle must be an object");
        return 0;
    }

    v = obj_get(bundle, "source_exhausted");
    if (!v) { snprintf(err, errsz, "missing required gate field: source_exhausted"); return 0; }
    if (!tri_from_json(v, &out->se)) {
        snprintf(err, errsz, "invalid type for gate field: source_exhausted (expected boolean or null)");
        return 0;
    }

    v = obj_get(bundle, "record_errors");
    if (!v) { snprintf(err, errsz, "missing required gate field: record_errors"); return 0; }
    if (v->type == J_NULL) {
        out->has_err = 0;
        out->err = 0;
    } else if (v->type == J_NUM) {
        if (!v->is_int) {
            snprintf(err, errsz, "record_errors must be a non-negative integer or null (float literal rejected)");
            return 0;
        }
        if (!v->int_ok) {
            snprintf(err, errsz, "record_errors integer literal out of range");
            return 0;
        }
        if (v->inum < 0) {
            snprintf(err, errsz, "record_errors must be non-negative (negative value rejected)");
            return 0;
        }
        out->has_err = 1;
        out->err = v->inum;
    } else {
        snprintf(err, errsz, "record_errors must be a non-negative integer or null (boolean/string rejected)");
        return 0;
    }

    v = obj_get(bundle, "scope_coverage_proven");
    if (!v) { snprintf(err, errsz, "missing required gate field: scope_coverage_proven"); return 0; }
    if (!tri_from_json(v, &out->scp)) {
        snprintf(err, errsz, "invalid type for gate field: scope_coverage_proven (expected boolean or null)");
        return 0;
    }

    v = obj_get(bundle, "results_exhausted");
    if (!v) { snprintf(err, errsz, "missing required gate field: results_exhausted"); return 0; }
    if (!tri_from_json(v, &out->ex)) {
        snprintf(err, errsz, "invalid type for gate field: results_exhausted (expected boolean or null)");
        return 0;
    }

    v = obj_get(bundle, "cap_has_more");
    if (!v) { snprintf(err, errsz, "missing required gate field: cap_has_more"); return 0; }
    if (!tri_from_json(v, &out->cap)) {
        snprintf(err, errsz, "invalid type for gate field: cap_has_more (expected boolean or null)");
        return 0;
    }

    /* basis_refs: optional presence, but must be an array of strings if present */
    {
        size_t nrefs = 0;
        JVal *br = obj_get(bundle, "basis_refs");
        if (br) {
            if (br->type != J_ARR) {
                snprintf(err, errsz, "basis_refs must be an array of strings");
                return 0;
            }
            for (size_t i = 0; i < br->n; i++) {
                if (!br->items[i] || br->items[i]->type != J_STR) {
                    snprintf(err, errsz, "basis_refs must be an array of strings");
                    return 0;
                }
            }
            nrefs = br->n;
        }
        if (out->scp == TRI_TRUE && nrefs == 0) {
            snprintf(err, errsz, "scope_coverage_proven=true requires non-empty basis_refs");
            return 0;
        }
    }

    /* four descriptive time fields: valid UTC RFC3339 string or null */
    {
        static const char *tfields[4] = { "declared_start", "declared_end", "observed_first", "observed_last" };
        for (int i = 0; i < 4; i++) {
            JVal *tv = obj_get(bundle, tfields[i]);
            if (!tv || tv->type == J_NULL) continue;
            if (tv->type != J_STR) {
                snprintf(err, errsz, "%s must be a UTC RFC3339 string or null", tfields[i]);
                return 0;
            }
            if (!parse_utc_rfc3339(tv->s, NULL)) {
                snprintf(err, errsz, "%s is not a valid UTC RFC3339 timestamp", tfields[i]);
                return 0;
            }
        }
    }
    return 1;
}

static void kernel(const Bundle *b, const char *term, Assessment *a) {
    /* 3.1 terminal status takes precedence */
    if (term && (strcmp(term, "failed") == 0 || strcmp(term, "denied") == 0)) {
        a->fetch_status = term;
        a->is_truncated = 0;
        a->complete_for_requested_scope = 0;
        a->completeness_category = term;
        a->completeness_basis = term;
        a->deficiencies[0] = term;
        a->ndeficiencies = 1;
        return;
    }

    /* 3.3 Collect all unmet gates before applying the distinct 3.2 priority. */
    a->ndeficiencies = 0;
    if (b->se != TRI_TRUE) a->deficiencies[a->ndeficiencies++] = "source_scan_incomplete";
    if (!b->has_err || b->err != 0) a->deficiencies[a->ndeficiencies++] = "record_errors";
    if (b->scp != TRI_TRUE) a->deficiencies[a->ndeficiencies++] = "scope_coverage_unproven";
    if (b->ex != TRI_TRUE) a->deficiencies[a->ndeficiencies++] = "result_page_not_exhausted";
    if (b->cap != TRI_FALSE) {
        a->deficiencies[a->ndeficiencies++] = (b->cap == TRI_NULL) ? "result_limit_unknown" : "result_limit_reached";
    }

    a->fetch_status = "partial";
    a->is_truncated = 1;
    a->complete_for_requested_scope = 0;

    /* 1: record_errors != 0  (null and >0 both fail) */
    if (!b->has_err || b->err != 0) {
        a->completeness_category = "record_errors";
        a->completeness_basis = "record_errors";
        return;
    }
    /* 2: source_exhausted != true */
    if (b->se != TRI_TRUE) {
        a->completeness_category = "source_scan_incomplete";
        a->completeness_basis = "source_scan_incomplete";
        return;
    }
    /* 3: scope_coverage_proven != true */
    if (b->scp != TRI_TRUE) {
        a->completeness_category = "scope_coverage_unproven";
        a->completeness_basis = "scope_coverage_unproven";
        return;
    }
    /* 4: cap_has_more != false  (inverted polarity) */
    if (b->cap != TRI_FALSE) {
        a->completeness_category = "result_limit_reached";
        a->completeness_basis = (b->cap == TRI_TRUE) ? "result_limit_reached" : "result_limit_unknown";
        return;
    }
    /* 5: results_exhausted != true */
    if (b->ex != TRI_TRUE) {
        a->completeness_category = "result_page_not_exhausted";
        a->completeness_basis = "result_page_not_exhausted";
        return;
    }
    /* 6: all five gates passed */
    a->fetch_status = "complete";
    a->is_truncated = 0;
    a->complete_for_requested_scope = 1;
    a->completeness_category = "complete";
    a->completeness_basis = "complete";
}

/* ====================================================================== */
/* E. JSON output helpers                                                 */
/* ====================================================================== */

static void jstr(Buf *out, const char *s) {
    buf_putc(out, '"');
    if (s) {
        for (const unsigned char *p = (const unsigned char *)s; *p; p++) {
            switch (*p) {
            case '"': buf_puts(out, "\\\""); break;
            case '\\': buf_puts(out, "\\\\"); break;
            case '\b': buf_puts(out, "\\b"); break;
            case '\f': buf_puts(out, "\\f"); break;
            case '\n': buf_puts(out, "\\n"); break;
            case '\r': buf_puts(out, "\\r"); break;
            case '\t': buf_puts(out, "\\t"); break;
            default:
                if (*p < 0x20u) buf_printf(out, "\\u%04x", (unsigned)*p);
                else buf_putc(out, (char)*p);
                break;
            }
        }
    }
    buf_putc(out, '"');
}

static void jstr_or_null(Buf *out, const char *s) {
    if (s) jstr(out, s);
    else buf_puts(out, "null");
}

static void jtri(Buf *out, Tri t) {
    if (t == TRI_TRUE) buf_puts(out, "true");
    else if (t == TRI_FALSE) buf_puts(out, "false");
    else buf_puts(out, "null");
}

static void emit_assessment(Buf *out, const Assessment *a) {
    buf_puts(out, "{\"fetch_status\":");
    jstr(out, a->fetch_status);
    buf_puts(out, ",\"is_truncated\":");
    buf_puts(out, a->is_truncated ? "true" : "false");
    buf_puts(out, ",\"complete_for_requested_scope\":");
    buf_puts(out, a->complete_for_requested_scope ? "true" : "false");
    buf_puts(out, ",\"completeness_category\":");
    jstr(out, a->completeness_category);
    buf_puts(out, ",\"completeness_basis\":");
    jstr(out, a->completeness_basis);
    buf_puts(out, ",\"deficiencies\":[");
    for (size_t i = 0; i < a->ndeficiencies; i++) {
        if (i) buf_putc(out, ',');
        jstr(out, a->deficiencies[i]);
    }
    buf_puts(out, "]}");
}

static void emit_error_result(Buf *out, const char *id, const char *msg) {
    buf_puts(out, "{\"id\":");
    jstr(out, id ? id : "");
    buf_puts(out, ",\"error\":");
    jstr(out, msg);
    buf_puts(out, "}");
}

/* ====================================================================== */
/* F. receive-integrity adapter (CSV source)                              */
/* ====================================================================== */

typedef struct { long long *v; size_t n, cap; } LLArr;

static void ll_push(LLArr *a, long long x) {
    if (a->n == a->cap) {
        a->cap = a->cap ? a->cap * 2 : 64;
        a->v = (long long *)xrealloc(a->v, sizeof(long long) * a->cap);
    }
    a->v[a->n++] = x;
}

typedef struct {
    int capture_error;
    double frame_period;
    int has_hb;
    long long hb_first, hb_last;
    LLArr frames;                 /* timestamps of valid frames (all) */
    int has_last_ts;
    long long last_ts;            /* last valid timestamp seen (heartbeat or frame) */
    long long valid_in_window;    /* valid frames with ts in [start,end) */
    long long bad_in_window;      /* invalid payload frames / timestamped garbage in window */
    long long garbage_in_window;  /* timestamp-less damaged lines attributed to window */
} CsvData;

typedef struct {
    Tri se, scp, ex, cap;
    int has_err;
    long long err;
    char **refs;
    size_t nrefs;
    const char *decl_start, *decl_end, *obs_first, *obs_last; /* NULL => null */
} OutBundle;

static void add_ref(OutBundle *b, const char *fmt, ...) {
    char tmp[512];
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(tmp, sizeof(tmp), fmt, ap);
    va_end(ap);
    b->refs = (char **)xrealloc(b->refs, sizeof(char *) * (b->nrefs + 1));
    b->refs[b->nrefs++] = xstrdup(tmp);
}

static void emit_out_bundle(Buf *out, const OutBundle *b) {
    buf_puts(out, "{\"source_exhausted\":");
    jtri(out, b->se);
    buf_puts(out, ",\"record_errors\":");
    if (b->has_err) buf_printf(out, "%lld", b->err);
    else buf_puts(out, "null");
    buf_puts(out, ",\"scope_coverage_proven\":");
    jtri(out, b->scp);
    buf_puts(out, ",\"results_exhausted\":");
    jtri(out, b->ex);
    buf_puts(out, ",\"cap_has_more\":");
    jtri(out, b->cap);
    buf_puts(out, ",\"basis_refs\":[");
    for (size_t i = 0; i < b->nrefs; i++) {
        if (i) buf_putc(out, ',');
        jstr(out, b->refs[i]);
    }
    buf_puts(out, "],\"declared_start\":");
    jstr_or_null(out, b->decl_start);
    buf_puts(out, ",\"declared_end\":");
    jstr_or_null(out, b->decl_end);
    buf_puts(out, ",\"observed_first\":");
    jstr_or_null(out, b->obs_first);
    buf_puts(out, ",\"observed_last\":");
    jstr_or_null(out, b->obs_last);
    buf_puts(out, "}");
}

static int read_all_file(const char *path, char **data_out, size_t *len_out) {
    FILE *f = fopen(path, "rb");
    char *buf;
    size_t cap = 65536, len = 0;
    if (!f) return 0;
    buf = (char *)xmalloc(cap);
    for (;;) {
        size_t got;
        if (len + 1 >= cap) {
            cap *= 2;
            buf = (char *)xrealloc(buf, cap);
        }
        got = fread(buf + len, 1, cap - len - 1, f);
        len += got;
        if (got == 0) break;
    }
    if (ferror(f)) { fclose(f); free(buf); return 0; }
    fclose(f);
    buf[len] = '\0';
    *data_out = buf;
    *len_out = len;
    return 1;
}

static void parse_meta_line(CsvData *d, const char *line, size_t n) {
    char *tmp = xmemncpy(line, n);
    const char *p;
    if (strstr(tmp, "CAPTURE_ERROR")) d->capture_error = 1;
    p = strstr(tmp, "frame_period=");
    if (p) {
        double v = strtod(p + 13, NULL);
        if (v > 0.0 && isfinite(v)) d->frame_period = v;
    }
    free(tmp);
}

/* strict decimal number grammar + finiteness */
static int is_finite_number(const char *s) {
    const char *p = s;
    int d_before = 0, d_after = 0, d_exp = 0;
    double v;
    if (!p || !*p) return 0;
    if (*p == '+' || *p == '-') p++;
    while (is_dig(*p)) { p++; d_before++; }
    if (*p == '.') {
        p++;
        while (is_dig(*p)) { p++; d_after++; }
    }
    if (d_before == 0 && d_after == 0) return 0;
    if (*p == 'e' || *p == 'E') {
        p++;
        if (*p == '+' || *p == '-') p++;
        while (is_dig(*p)) { p++; d_exp++; }
        if (d_exp == 0) return 0;
    }
    if (*p != '\0') return 0;
    errno = 0;
    v = strtod(s, NULL);
    if (!isfinite(v)) return 0;
    return 1;
}

static void csv_note_ts(CsvData *d, long long ts, long long ws, long long we, long long *pending) {
    if (*pending > 0) {
        if (ts >= ws && ts < we) d->garbage_in_window += *pending;
        *pending = 0;
    }
    d->last_ts = ts;
    d->has_last_ts = 1;
}

static void csv_garbage(CsvData *d, long long ws, long long we, long long *pending) {
    if (d->has_last_ts) {
        if (d->last_ts >= ws && d->last_ts < we) d->garbage_in_window++;
    } else {
        (*pending)++;
    }
}

static void csv_parse(const char *buf, size_t len, long long ws, long long we, CsvData *d) {
    size_t i = 0;
    int header_seen = 0;
    long long pending_leading = 0;

    if (len >= 3 && (unsigned char)buf[0] == 0xEF && (unsigned char)buf[1] == 0xBB && (unsigned char)buf[2] == 0xBF) i = 3;

    while (i < len) {
        size_t j = i, e, llen, k, nf, fstart[4], flen[4], start;
        const char *line;
        char *kind;
        int has_ts = 0, inw;
        long long ts = 0;

        while (j < len && buf[j] != '\n') j++;
        e = j;
        if (e > i && buf[e - 1] == '\r') e--;
        llen = e - i;
        line = buf + i;
        i = (j < len) ? j + 1 : len;
        if (llen == 0) continue;

        if (!header_seen) {
            if (line[0] == '#') { parse_meta_line(d, line, llen); continue; }
            header_seen = 1;      /* skip the "kind,utc,payload" header row */
            continue;
        }

        {   /* skip whitespace-only lines */
            int blank = 1;
            for (k = 0; k < llen; k++) {
                if (line[k] != ' ' && line[k] != '\t') { blank = 0; break; }
            }
            if (blank) continue;
        }

        nf = 0;
        start = 0;
        for (k = 0; k <= llen && nf < 4; k++) {
            if (k == llen || line[k] == ',') {
                fstart[nf] = start;
                flen[nf] = k - start;
                nf++;
                start = k + 1;
            }
        }

        kind = xmemncpy(line + fstart[0], flen[0]);
        if (nf >= 2) {
            char *utcs = xmemncpy(line + fstart[1], flen[1]);
            if (parse_utc_rfc3339(utcs, &ts)) has_ts = 1;
            free(utcs);
        }
        inw = has_ts && ts >= ws && ts < we;

        if (strcmp(kind, "heartbeat") == 0) {
            if (has_ts) {
                if (!d->has_hb) {
                    d->has_hb = 1;
                    d->hb_first = ts;
                    d->hb_last = ts;
                } else {
                    if (ts < d->hb_first) d->hb_first = ts;
                    if (ts > d->hb_last) d->hb_last = ts;
                }
                csv_note_ts(d, ts, ws, we, &pending_leading);
            } else {
                csv_garbage(d, ws, we, &pending_leading);
            }
        } else if (strcmp(kind, "frame") == 0) {
            if (has_ts) {
                char *pay = (nf >= 3) ? xmemncpy(line + fstart[2], flen[2]) : xstrdup("");
                int okp = is_finite_number(pay);
                free(pay);
                csv_note_ts(d, ts, ws, we, &pending_leading);
                if (okp) {
                    ll_push(&d->frames, ts);
                    if (inw) d->valid_in_window++;
                } else {
                    if (inw) d->bad_in_window++;
                }
            } else {
                csv_garbage(d, ws, we, &pending_leading);
            }
        } else {
            /* unknown kind */
            if (has_ts) {
                csv_note_ts(d, ts, ws, we, &pending_leading);
                if (inw) d->bad_in_window++;
            } else {
                csv_garbage(d, ws, we, &pending_leading);
            }
        }
        free(kind);
    }
    /* leading timestamp-less damaged lines with no following timestamp are not counted */
    (void)pending_leading;
}

/* returns 1: every slot in [ws,we) has exactly one valid frame, 0: not so, -1: cannot decide */
static int check_slots(const CsvData *d, long long ws, long long we,
                       long long *first_slot, long long *last_slot,
                       long long *expected, long long *valid) {
    double pk = d->frame_period;
    double origin;
    long long k0 = 0, n = 0, fst = 0, lst = 0, vtot = 0;
    int all_one = 1;

    if (!d->has_hb || !(pk > 0.0)) return -1;
    origin = (double)d->hb_first;
    if ((double)ws > origin) {
        double diff = ((double)ws - origin) / pk;
        double kd = ceil(diff - 1e-9);
        if (kd < 0.0) kd = 0.0;
        if (kd > 9.0e15) return -1;
        k0 = (long long)kd;
    }
    for (;;) {
        double st = origin + (double)k0 * pk;
        long long c = 0, st_ll;
        if (st >= (double)we - 1e-9) break;
        if (st >= (double)ws - 1e-9) {
            if (n >= 2000000) return -1;
            for (size_t i = 0; i < d->frames.n; i++) {
                if (fabs((double)d->frames.v[i] - st) < 1e-6) c++;
            }
            st_ll = (long long)llround(st);
            if (n == 0) fst = st_ll;
            lst = st_ll;
            n++;
            vtot += c;
            if (c != 1) all_one = 0;
        }
        k0++;
        if (k0 > 9000000000000000000LL) return -1;
    }
    *first_slot = fst;
    *last_slot = lst;
    *expected = n;
    *valid = vtot;
    return all_one ? 1 : 0;
}

static void emit_adapter_result(Buf *out, const char *id, const OutBundle *b, const Assessment *a) {
    buf_puts(out, "{\"id\":");
    jstr(out, id ? id : "");
    buf_puts(out, ",\"bundle\":");
    emit_out_bundle(out, b);
    buf_puts(out, ",\"assessment\":");
    emit_assessment(out, a);
    buf_puts(out, "}");
}

static const char *path_basename(const char *path) {
    const char *a = strrchr(path, '/');
    const char *b = strrchr(path, '\\');
    const char *p = a > b ? a : b;
    return p ? p + 1 : path;
}

static void run_adapter_case(const JVal *c, Buf *out) {
    const char *id = "";
    JVal *v;
    const char *path, *term = NULL;
    long long ws = 0, we = 0;
    int has_cap = 0;
    long long cap_limit = 0;
    char *filedata = NULL;
    size_t filelen = 0;
    CsvData d;
    OutBundle b;
    Bundle k;
    Assessment a;

    memset(&d, 0, sizeof(d));
    d.frame_period = 1.0;
    memset(&b, 0, sizeof(b));

    if (!c || c->type != J_OBJ) { emit_error_result(out, "", "case must be an object"); return; }
    v = obj_get(c, "id");
    if (v && v->type == J_STR) id = v->s;

    v = obj_get(c, "csv_path");
    if (!v || v->type != J_STR) { emit_error_result(out, id, "csv_path must be a string"); return; }
    path = v->s;

    v = obj_get(c, "start");
    if (!v || v->type != J_STR || !parse_utc_rfc3339(v->s, &ws)) {
        emit_error_result(out, id, "start must be a valid UTC RFC3339 timestamp");
        return;
    }
    v = obj_get(c, "end");
    if (!v || v->type != J_STR || !parse_utc_rfc3339(v->s, &we)) {
        emit_error_result(out, id, "end must be a valid UTC RFC3339 timestamp");
        return;
    }
    if (we <= ws) {
        emit_error_result(out, id, "end must be greater than start");
        return;
    }

    v = obj_get(c, "cap_limit");
    if (v && v->type != J_NULL) {
        if (v->type == J_NUM && v->is_int && v->int_ok && v->inum >= 0) {
            has_cap = 1;
            cap_limit = v->inum;
        } else {
            emit_error_result(out, id, "cap_limit must be a non-negative integer or null");
            return;
        }
    }

    v = obj_get(c, "terminal_status");
    if (v && v->type != J_NULL) {
        if (v->type == J_STR && (strcmp(v->s, "failed") == 0 || strcmp(v->s, "denied") == 0)) {
            term = v->s;
        } else {
            emit_error_result(out, id, "invalid terminal_status: expected null, failed or denied");
            return;
        }
    }

    if (!read_all_file(path, &filedata, &filelen)) {
        /* unreadable / missing source */
        const char *t = term ? term : "failed";
        b.se = TRI_FALSE;
        b.has_err = 0;           /* record_errors = null (unknown) */
        b.scp = TRI_NULL;
        b.ex = TRI_NULL;
        b.cap = TRI_NULL;
        memset(&k, 0, sizeof(k));
        k.se = b.se; k.scp = b.scp; k.ex = b.ex; k.cap = b.cap; k.has_err = 0;
        kernel(&k, t, &a);
        emit_adapter_result(out, id, &b, &a);
        return;
    }

    csv_parse(filedata, filelen, ws, we, &d);
    free(filedata);

    /* 4.3.1 source_exhausted */
    b.se = d.capture_error ? TRI_FALSE : TRI_TRUE;

    /* 4.3.2 record_errors */
    b.has_err = 1;
    b.err = d.bad_in_window + d.garbage_in_window;

    /* 4.3.3 scope_coverage_proven */
    {
        int state;               /* 1 true, 0 false, -1 unknown */
        long long fslot = 0, lslot = 0, exp = 0, val = 0;
        if (b.se != TRI_TRUE) state = 0;
        else if (b.err != 0) state = 0;
        else if (!d.has_hb) state = -1;
        else if (!(ws >= d.hb_first && we <= d.hb_last)) state = 0;
        else {
            int r = check_slots(&d, ws, we, &fslot, &lslot, &exp, &val);
            state = (r == 1) ? 1 : (r == 0 ? 0 : -1);
        }
        b.scp = (state == 1) ? TRI_TRUE : (state == 0 ? TRI_FALSE : TRI_NULL);
        if (b.scp == TRI_TRUE) {
            char t1[40], t2[40];
            add_ref(&b, "file:%s", path_basename(path));
            if (exp > 0) {
                fmt_utc(fslot, t1, sizeof(t1));
                fmt_utc(lslot, t2, sizeof(t2));
                add_ref(&b, "slots:%s..%s expected=%lld valid=%lld", t1, t2, exp, val);
            } else {
                add_ref(&b, "slots:none expected=0 valid=0");
            }
            fmt_utc(d.hb_first, t1, sizeof(t1));
            fmt_utc(d.hb_last, t2, sizeof(t2));
            add_ref(&b, "heartbeat:%s..%s", t1, t2);
            add_ref(&b, "record_errors:0");
        }
    }

    /* 4.3.4 / 4.3.5 results_exhausted + cap_has_more (inverted polarity) */
    if (has_cap && d.valid_in_window > cap_limit) {
        b.cap = TRI_TRUE;
        b.ex = TRI_FALSE;
    } else {
        b.cap = TRI_FALSE;
        b.ex = TRI_TRUE;
    }

    /* 4.3.6 descriptive fields intentionally left null */

    memset(&k, 0, sizeof(k));
    k.se = b.se; k.scp = b.scp; k.ex = b.ex; k.cap = b.cap;
    k.has_err = b.has_err; k.err = b.err;
    kernel(&k, term, &a);
    emit_adapter_result(out, id, &b, &a);

    for (size_t i = 0; i < b.nrefs; i++) free(b.refs[i]);
    free(b.refs);
    free(d.frames.v);
}

/* ====================================================================== */
/* G. tasks + main                                                        */
/* ====================================================================== */

static const char *const NOTES[] = {
    "open point / basis_refs naming: when scope_coverage_proven=true the refs are file:<basename>, slots:<first_slot>..<last_slot> expected=<n> valid=<n>, heartbeat:<first_hb>..<last_hb>, record_errors:0 (ASCII, order fixed)",
    "open point / timestamp-less damaged lines: attributed to the request window through the nearest preceding valid timestamp (heartbeat or frame); leading damaged lines before any timestamp are attributed to the first following valid timestamp; damaged lines with no timestamp anywhere in the file are not counted",
    "open point / heartbeat coverage: treated as the closed interval [first_hb,last_hb]; window [start,end) is covered only when start >= first_hb and end <= last_hb (so end may equal last_hb, end beyond last_hb is a known gap); a window outside coverage yields scope_coverage_proven=false, null is used only when no heartbeat exists to define origin/coverage",
    "open point / duplicate frames: a second valid frame in the same slot is NOT counted in record_errors, but it makes scope_coverage_proven=false because every expected slot must hold exactly one valid frame",
    "open point / encoding and newlines: UTF-8 BOM stripped, LF and CRLF both accepted, blank lines ignored, '#' lines are metadata only before the 'kind,utc,payload' header (later '#' lines are damaged lines); non-ASCII bytes pass through unchanged",
    "open point / attributable errors: a frame or unknown-kind line with a valid UTC timestamp inside [start,end) but an invalid payload counts as one record_error; payload must match a strict decimal number grammar and be finite (NaN/Inf/empty rejected), payload spaces are not trimmed",
    "open point / descriptive fields: declared_start, declared_end, observed_first and observed_last are always null in adapter bundles because they are descriptive and never used as proof",
    "open point / missing or unreadable csv: source_exhausted=false, terminal_status=failed unless the case already supplies failed/denied, record_errors=null, scope_coverage_proven=null, results_exhausted=null, cap_has_more=null, basis_refs=[]",
    "open point / cap_limit: counts every valid frame whose timestamp lies in [start,end) regardless of slot alignment; if count > cap_limit then cap_has_more=true and results_exhausted=false, otherwise cap_has_more=false and results_exhausted=true (also true when capture_error is set, since pagination is unrelated)",
    "open point / guard strictness: record_errors accepts only JSON integer literals that fit in a signed 64-bit integer; 1.0, 1e0, booleans and strings are rejected; negative integers are rejected",
    "open point / UTC timestamps: only YYYY-MM-DDTHH:MM:SS[.fraction]Z is accepted, with calendar validation (leap years, month lengths, seconds 0-59); numeric offsets such as +00:00 and lowercase t/z are rejected; fractional seconds are dropped when converting to whole epoch seconds",
    "open point / guard ordering: gate fields are validated in fixed order (source_exhausted, record_errors, scope_coverage_proven, results_exhausted, cap_has_more, basis_refs, four time fields) before terminal_status; unknown extra fields are ignored; basis_refs missing counts as empty",
    "adapter note: slots are origin(first heartbeat) + k*frame_period for k>=0, intersected with [start,end); heartbeat= interval metadata is parsed but unused because slots come from frame_period (default 1s when absent); slot checks are capped at 2,000,000 slots (beyond that scope_coverage_proven=null)",
    "adapter note: only frames with k>=0 slots are checked for coverage; frame timestamps that are off the slot grid inside the window do not affect slot counts but are included in the cap_limit count",
    "language note: C11 uses a tri-state enum (TRI_NULL/TRI_FALSE/TRI_TRUE) for boolean gates plus an explicit {has_err,err} pair for record_errors so null is never conflated with false or 0; stdout is switched to binary mode so no CRLF translation happens",
    NULL
};

static int parse_terminal_case(const JVal *c, const char **term, char *err, size_t errsz) {
    JVal *t = obj_get(c, "terminal_status");
    *term = NULL;
    if (!t || t->type == J_NULL) return 1;
    if (t->type == J_STR && (strcmp(t->s, "failed") == 0 || strcmp(t->s, "denied") == 0)) {
        *term = t->s;
        return 1;
    }
    snprintf(err, errsz, "invalid terminal_status: expected null, \"failed\" or \"denied\"");
    return 0;
}

static void run_assess_case(const JVal *c, Buf *out) {
    const char *id = "";
    JVal *v;
    Bundle b;
    Assessment a;
    const char *term = NULL;
    char err[256];

    if (!c || c->type != J_OBJ) { emit_error_result(out, "", "case must be an object"); return; }
    v = obj_get(c, "id");
    if (v && v->type == J_STR) id = v->s;

    if (!guard_bundle(obj_get(c, "bundle"), &b, err, sizeof(err))) {
        emit_error_result(out, id, err);
        return;
    }
    if (!parse_terminal_case(c, &term, err, sizeof(err))) {
        emit_error_result(out, id, err);
        return;
    }
    kernel(&b, term, &a);
    buf_puts(out, "{\"id\":");
    jstr(out, id);
    buf_puts(out, ",\"assessment\":");
    emit_assessment(out, &a);
    buf_puts(out, "}");
}

static char *read_stdin_all(size_t *len_out) {
    size_t cap = 65536, len = 0;
    char *buf = (char *)xmalloc(cap);
    for (;;) {
        size_t got;
        if (len + 1 >= cap) {
            cap *= 2;
            buf = (char *)xrealloc(buf, cap);
        }
        got = fread(buf + len, 1, cap - len - 1, stdin);
        len += got;
        if (got == 0) break;
    }
    buf[len] = '\0';
    *len_out = len;
    return buf;
}

static void emit_notes(Buf *out) {
    buf_puts(out, ",\"notes\":[");
    for (size_t i = 0; NOTES[i] != NULL; i++) {
        if (i) buf_putc(out, ',');
        jstr(out, NOTES[i]);
    }
    buf_putc(out, ']');
}

int main(void) {
    char *input;
    size_t len = 0;
    JP jp;
    JVal *root;
    JVal *taskv, *cases;
    Buf out;
    const char *task = NULL;
    int is_assess = 0, is_adapter = 0;

#ifdef _WIN32
    _setmode(_fileno(stdin), _O_BINARY);
    _setmode(_fileno(stdout), _O_BINARY);
#endif

    input = read_stdin_all(&len);

    /* strip a UTF-8 BOM if present */
    if (len >= 3 && (unsigned char)input[0] == 0xEF && (unsigned char)input[1] == 0xBB && (unsigned char)input[2] == 0xBF) {
        memmove(input, input + 3, len - 3);
        len -= 3;
    }

    jp.s = input; jp.len = len; jp.pos = 0; jp.err = 0; jp.depth = 0;
    root = jp_value(&jp);
    if (root) jp_ws(&jp);
    if (!root || jp.err || jp.pos != jp.len) {
        buf_init(&out);
        buf_puts(&out, "{\"language\":\"c\",\"results\":[]");
        buf_puts(&out, ",\"notes\":[\"fatal: input is not a single valid JSON value; no results produced\"]}");
        fwrite(out.p, 1, out.len, stdout);
        fflush(stdout);
        return 0;
    }

    buf_init(&out);
    buf_puts(&out, "{\"language\":\"c\",\"results\":[");

    taskv = obj_get(root, "task");
    cases = obj_get(root, "cases");
    if (taskv && taskv->type == J_STR) {
        task = taskv->s;
        is_assess = (strcmp(task, "assess") == 0);
        is_adapter = (strcmp(task, "adapter") == 0);
    }

    if ((!is_assess && !is_adapter) || !cases || cases->type != J_ARR) {
        /* malformed envelope: empty result list (notes still explain the protocol) */
        buf_puts(&out, "]");
        buf_puts(&out, ",\"error\":\"unsupported task or missing cases array\"");
        emit_notes(&out);
        buf_puts(&out, "}");
        fwrite(out.p, 1, out.len, stdout);
        fflush(stdout);
        free_val(root);
        free(input);
        buf_free(&out);
        return 0;
    }

    for (size_t i = 0; i < cases->n; i++) {
        if (i) buf_putc(&out, ',');
        if (is_assess) run_assess_case(cases->items[i], &out);
        else run_adapter_case(cases->items[i], &out);
    }

    buf_puts(&out, "]");
    emit_notes(&out);
    buf_puts(&out, "}");

    fwrite(out.p, 1, out.len, stdout);
    fflush(stdout);

    free_val(root);
    free(input);
    buf_free(&out);
    return 0;
}
