/* FileSentry (C edition): small file integrity monitor for Linux. No external libraries.
 * Build: gcc -O2 -Wall -Wextra -o filesentry filesentry.c */
#define _GNU_SOURCE
#include <ctype.h>
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <poll.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/inotify.h>
#include <sys/ioctl.h>
#include <sys/stat.h>
#include <termios.h>
#include <time.h>
#include <unistd.h>

#define MAX_EVENTS 500
#define UNREADABLE "!"

/* ---------- SHA-256 ---------- */
typedef struct { uint32_t h[8]; uint64_t len; unsigned char buf[64]; size_t n; } Sha;
static const uint32_t K[64] = {
    0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,
    0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,
    0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,
    0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2};
#define ROR(x, n) (((x) >> (n)) | ((x) << (32 - (n))))

static void sha_block(Sha *s, const unsigned char *p) {
    uint32_t w[64], v[8];
    for (int i = 0; i < 16; i++)
        w[i] = (uint32_t)p[4*i] << 24 | (uint32_t)p[4*i+1] << 16 | (uint32_t)p[4*i+2] << 8 | p[4*i+3];
    for (int i = 16; i < 64; i++)
        w[i] = w[i-16] + w[i-7] + (ROR(w[i-15],7) ^ ROR(w[i-15],18) ^ (w[i-15] >> 3))
             + (ROR(w[i-2],17) ^ ROR(w[i-2],19) ^ (w[i-2] >> 10));
    memcpy(v, s->h, sizeof v);
    for (int i = 0; i < 64; i++) {
        uint32_t a = v[0], e = v[4];
        uint32_t t1 = v[7] + (ROR(e,6) ^ ROR(e,11) ^ ROR(e,25)) + ((e & v[5]) ^ (~e & v[6])) + K[i] + w[i];
        uint32_t t2 = (ROR(a,2) ^ ROR(a,13) ^ ROR(a,22)) + ((a & v[1]) ^ (a & v[2]) ^ (v[1] & v[2]));
        memmove(v + 1, v, 7 * sizeof *v);
        v[4] += t1;
        v[0] = t1 + t2;
    }
    for (int i = 0; i < 8; i++) s->h[i] += v[i];
}

static void sha_init(Sha *s) {
    static const uint32_t iv[8] = {0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19};
    memcpy(s->h, iv, sizeof iv);
    s->len = s->n = 0;
}

static void sha_update(Sha *s, const void *data, size_t n) {
    const unsigned char *p = data;
    s->len += n;
    while (n--) {
        s->buf[s->n++] = *p++;
        if (s->n == 64) { sha_block(s, s->buf); s->n = 0; }
    }
}

static void sha_hex(Sha *s, char out[65]) {
    uint64_t bits = s->len * 8;
    unsigned char pad = 0x80, len[8];
    sha_update(s, &pad, 1);
    for (pad = 0; s->n != 56;) sha_update(s, &pad, 1);
    for (int i = 0; i < 8; i++) len[i] = bits >> (56 - 8 * i);
    sha_update(s, len, 8);
    for (int i = 0; i < 8; i++) sprintf(out + 8 * i, "%08x", s->h[i]);
}

/* Returns 0 only for a fully read regular file. */
static int hash_file(const char *path, char out[65]) {
    int fd = open(path, O_RDONLY | O_NOFOLLOW | O_NONBLOCK | O_CLOEXEC);
    struct stat st;
    if (fd < 0) return -1;
    if (fstat(fd, &st) || !S_ISREG(st.st_mode)) { close(fd); return -1; }
    Sha s;
    sha_init(&s);
    unsigned char chunk[65536];
    ssize_t got;
    while ((got = read(fd, chunk, sizeof chunk)) > 0) sha_update(&s, chunk, got);
    close(fd);
    if (got < 0) return -1;
    sha_hex(&s, out);
    return 0;
}

/* ---------- data ---------- */
typedef struct { char *path; char hash[65]; long long size; unsigned mode, uid, gid; } Entry;
typedef struct { Entry *v; size_t n, cap; } List;
typedef struct { char *path; const char *kind; char sig[96], detail[160]; } Dev;
typedef struct { Dev *v; size_t n, cap; } Devs;

static char data_dir[PATH_MAX], **targets, *events[MAX_EVENTS], message[256];
static size_t n_targets, n_events;
static List base;
static Devs active;
static int have_base, running, alerts_view, dark, interval = 5, watch_fd = -1;
static char last_scan[16] = "never";
static struct stat data_st;

static void die(const char *text) { fprintf(stderr, "filesentry: %s\n", text); exit(2); }
static void *grow(void *p, size_t size) { p = realloc(p, size); if (!p) die("out of memory"); return p; }
static char *copy(const char *s) { char *p = strdup(s); if (!p) die("out of memory"); return p; }

static const char *in_data(const char *name) {
    static char buf[4][PATH_MAX + 32];
    static int i;
    i = (i + 1) % 4;
    snprintf(buf[i], sizeof buf[i], "%s/%s", data_dir, name);
    return buf[i];
}

static void push(List *l, Entry e) {
    if (l->n == l->cap) l->v = grow(l->v, (l->cap = l->cap ? l->cap * 2 : 64) * sizeof *l->v);
    l->v[l->n++] = e;
}
static void clear_list(List *l) { for (size_t i = 0; i < l->n; i++) free(l->v[i].path); l->n = 0; }
static void clear_devs(Devs *d) { for (size_t i = 0; i < d->n; i++) free(d->v[i].path); free(d->v); *d = (Devs){0}; }
static int by_path(const void *a, const void *b) { return strcmp(((const Entry *)a)->path, ((const Entry *)b)->path); }

/* ---------- scanning ---------- */
static void watch(const char *path) {
    if (watch_fd >= 0)
        inotify_add_watch(watch_fd, path, IN_MODIFY | IN_ATTRIB | IN_CLOSE_WRITE | IN_CREATE | IN_DELETE |
                          IN_MOVED_FROM | IN_MOVED_TO | IN_DELETE_SELF | IN_MOVE_SELF | IN_DONT_FOLLOW);
}

static void add_unreadable(List *out, const char *path) {
    Entry e = {.path = copy(path), .hash = UNREADABLE};
    push(out, e);
}

static void walk(const char *path, List *out, int is_target) {
    struct stat st;
    if (lstat(path, &st)) {
        if (errno != ENOENT && errno != ENOTDIR) add_unreadable(out, path);
        return;
    }
    if (st.st_dev == data_st.st_dev && st.st_ino == data_st.st_ino) return;
    if (S_ISDIR(st.st_mode)) {
        watch(path);
        DIR *dir = opendir(path);
        if (!dir) { if (errno != ENOENT) add_unreadable(out, path); return; }
        struct dirent *d;
        while ((d = readdir(dir))) {
            char *child;
            if (!strcmp(d->d_name, ".") || !strcmp(d->d_name, "..")) continue;
            if (asprintf(&child, "%s/%s", strcmp(path, "/") ? path : "", d->d_name) < 0) die("out of memory");
            walk(child, out, 0);
            free(child);
        }
        closedir(dir);
        return;
    }
    Entry e = {.size = st.st_size, .mode = st.st_mode, .uid = st.st_uid, .gid = st.st_gid};
    if (S_ISLNK(st.st_mode)) {
        char link[PATH_MAX];
        ssize_t n = readlink(path, link, sizeof link);
        if (n < 0) strcpy(e.hash, UNREADABLE);
        else { Sha s; sha_init(&s); sha_update(&s, link, n); sha_hex(&s, e.hash); }
    } else if (S_ISREG(st.st_mode)) {
        if (is_target) watch(path);
        if (hash_file(path, e.hash)) strcpy(e.hash, UNREADABLE);
    } else return;
    e.path = copy(path);
    push(out, e);
}

static void snapshot(List *out) {
    for (size_t i = 0; i < n_targets; i++) walk(targets[i], out, 1);
    if (!out->n) return;
    qsort(out->v, out->n, sizeof *out->v, by_path);
    size_t kept = 1; /* overlapping targets produce duplicates */
    for (size_t i = 1; i < out->n; i++) {
        if (strcmp(out->v[i].path, out->v[kept - 1].path)) out->v[kept++] = out->v[i];
        else free(out->v[i].path);
    }
    out->n = kept;
}

/* ---------- persistence ---------- */
static int commit(FILE *f, const char *tmp, const char *final) {
    int bad = ferror(f);
    if (fclose(f) || bad) return -1;
    return rename(tmp, final);
}

static int load_baseline(void) {
    FILE *f = fopen(in_data("baseline"), "r");
    clear_list(&base);
    have_base = 0;
    if (!f) return 0;
    char *rec = NULL;
    size_t cap = 0;
    while (getdelim(&rec, &cap, '\0', f) > 0) {
        Entry e;
        int at = 0;
        if (sscanf(rec, "%64s %lld %o %u %u%n", e.hash, &e.size, &e.mode, &e.uid, &e.gid, &at) != 5 || rec[at] != ' ')
            die("baseline file is damaged");
        e.path = copy(rec + at + 1);
        push(&base, e);
    }
    free(rec);
    fclose(f);
    if (base.n) qsort(base.v, base.n, sizeof *base.v, by_path);
    return have_base = 1;
}

static void baseline_id(char out[17]) {
    char hex[65];
    if (hash_file(in_data("baseline"), hex)) strcpy(out, "none");
    else snprintf(out, 17, "%.16s", hex);
}

static void stop_watch(void) {
    if (watch_fd >= 0) close(watch_fd);
    watch_fd = -1;
    running = 0;
}

static void build_baseline(void) {
    if (!n_targets) { strcpy(message, "Add at least one file or folder"); return; }
    stop_watch();
    List now = {0};
    snapshot(&now);
    const char *tmp = in_data("baseline.tmp");
    FILE *f = fopen(tmp, "w");
    size_t skipped = 0;
    for (size_t i = 0; f && i < now.n; i++) {
        Entry *e = &now.v[i];
        if (!strcmp(e->hash, UNREADABLE)) { skipped++; continue; }
        fprintf(f, "%s %lld %o %u %u %s%c", e->hash, e->size, e->mode, e->uid, e->gid, e->path, 0);
    }
    if (!f || commit(f, tmp, in_data("baseline"))) strcpy(message, "Cannot write baseline");
    else {
        load_baseline();
        clear_devs(&active);
        snprintf(message, sizeof message, "Baseline built: %zu file(s), %zu unreadable", base.n, skipped);
    }
    clear_list(&now);
    free(now.v);
}

/* ---------- comparison and alerts ---------- */
static void clean(char *out, size_t size, const char *s) { /* block terminal escape injection */
    size_t n = 0;
    for (const unsigned char *p = (const unsigned char *)s; *p && n + 1 < size; p++) {
        if (*p == 0xC2 && p[1] >= 0x80 && p[1] <= 0x9F) { p++; out[n++] = '?'; }
        else out[n++] = (*p < 32 || *p == 127) ? '?' : *p;
    }
    out[n] = 0;
}

static void json(FILE *f, const char *s) {
    for (const unsigned char *p = (const unsigned char *)s; *p; p++) {
        if (*p == '"' || *p == '\\') fprintf(f, "\\%c", *p);
        else if (*p < 32) fprintf(f, "\\u%04x", *p);
        else fputc(*p, f);
    }
}

static void record(const char *kind, const char *detail, const char *path) {
    char stamp[32], shown[1024], *line;
    time_t t = time(NULL);
    strftime(stamp, sizeof stamp, "%F %T", localtime(&t));
    const char *sev = !strcmp(kind, "restored") ? "info"
                    : !strcmp(kind, "added") || !strcmp(kind, "metadata") ? "warning" : "critical";
    clean(shown, sizeof shown, path);
    if (asprintf(&line, "%s  %s  %s  %s  %s", stamp, sev, kind, shown, detail) < 0) die("out of memory");
    if (n_events == MAX_EVENTS) free(events[--n_events]);
    memmove(events + 1, events, n_events++ * sizeof *events);
    events[0] = line;
    FILE *f = fopen(in_data("events.jsonl"), "a");
    if (!f) return;
    fprintf(f, "{\"time\":\"%s\",\"kind\":\"%s\",\"severity\":\"%s\",\"path\":\"", stamp, kind, sev);
    json(f, path);
    fprintf(f, "\",\"detail\":\"%s\"}\n", detail);
    fclose(f);
}

static void add_dev(Devs *d, const char *path, const char *kind, const char *sig, const char *detail) {
    if (d->n == d->cap) d->v = grow(d->v, (d->cap = d->cap ? d->cap * 2 : 16) * sizeof *d->v);
    Dev *x = &d->v[d->n++];
    x->path = copy(path);
    x->kind = kind;
    snprintf(x->sig, sizeof x->sig, "%s", sig);
    snprintf(x->detail, sizeof x->detail, "%s", detail);
}

static int under_unreadable(const List *now, const char *path) {
    for (size_t i = 0; i < now->n; i++) {
        size_t n = strlen(now->v[i].path);
        if (!strcmp(now->v[i].hash, UNREADABLE) && !strncmp(path, now->v[i].path, n) && path[n] == '/') return 1;
    }
    return 0;
}

static void compare(const List *now, Devs *out) {
    size_t i = 0, j = 0;
    while (i < base.n || j < now->n) {
        int c = i >= base.n ? 1 : j >= now->n ? -1 : strcmp(base.v[i].path, now->v[j].path);
        const Entry *o = c <= 0 ? &base.v[i++] : NULL, *n = c >= 0 ? &now->v[j++] : NULL;
        char sig[96] = "", d[160];
        if (n) snprintf(sig, sizeof sig, "%s:%o:%u:%u", n->hash, n->mode, n->uid, n->gid);
        if ((n && !strcmp(n->hash, UNREADABLE)) || (!n && under_unreadable(now, o->path)))
            add_dev(out, n ? n->path : o->path, "unreadable", "", "Cannot read");
        else if (!n) add_dev(out, o->path, "removed", "", "File no longer exists");
        else if (!o) {
            snprintf(d, sizeof d, "New file, %lld bytes (%.12s)", n->size, n->hash);
            add_dev(out, n->path, "added", sig, d);
        } else if (strcmp(o->hash, n->hash)) {
            snprintf(d, sizeof d, "%.12s -> %.12s, %lld -> %lld bytes", o->hash, n->hash, o->size, n->size);
            add_dev(out, n->path, "modified", sig, d);
        } else if (o->mode != n->mode || o->uid != n->uid || o->gid != n->gid) {
            snprintf(d, sizeof d, "mode %o %u:%u -> %o %u:%u", o->mode, o->uid, o->gid, n->mode, n->uid, n->gid);
            add_dev(out, n->path, "metadata", sig, d);
        }
    }
}

static const Dev *find_dev(const Devs *d, const char *path) {
    for (size_t i = 0; i < d->n; i++) if (!strcmp(d->v[i].path, path)) return &d->v[i];
    return NULL;
}

static size_t scan(void) {
    List now = {0};
    Devs cur = {0};
    size_t fresh = 0;
    snapshot(&now);
    compare(&now, &cur);
    for (size_t i = 0; i < cur.n; i++) {
        const Dev *old = find_dev(&active, cur.v[i].path);
        if (old && !strcmp(old->kind, cur.v[i].kind) && !strcmp(old->sig, cur.v[i].sig)) continue;
        record(cur.v[i].kind, cur.v[i].detail, cur.v[i].path);
        fresh++;
    }
    for (size_t i = 0; i < active.n; i++)
        if (!find_dev(&cur, active.v[i].path)) { record("restored", "Matches baseline again", active.v[i].path); fresh++; }
    clear_devs(&active);
    active = cur;
    clear_list(&now);
    free(now.v);
    time_t t = time(NULL);
    strftime(last_scan, sizeof last_scan, "%T", localtime(&t));
    return fresh;
}

static void notify(size_t count) {
    char body[64];
    snprintf(body, sizeof body, "%zu integrity event(s)", count);
    snprintf(message, sizeof message, "%zu new integrity event(s)", count);
    if (fork() == 0) {
        execlp("notify-send", "notify-send", "-u", "critical", "FileSentry alert", body, (char *)NULL);
        _exit(127);
    }
}

/* ---------- targets and settings ---------- */
static void save_targets(void) {
    const char *tmp = in_data("targets.tmp");
    FILE *f = fopen(tmp, "w");
    if (!f) die("cannot write targets");
    for (size_t i = 0; i < n_targets; i++) fprintf(f, "%s%c", targets[i], 0);
    if (commit(f, tmp, in_data("targets"))) die("cannot write targets");
    unlink(in_data("baseline"));
    stop_watch();
    clear_list(&base);
    clear_devs(&active);
    have_base = 0;
}

static void load_targets(void) {
    FILE *f = fopen(in_data("targets"), "r");
    if (!f) return;
    char *rec = NULL;
    size_t cap = 0;
    while (getdelim(&rec, &cap, '\0', f) > 0) {
        targets = grow(targets, (n_targets + 1) * sizeof *targets);
        targets[n_targets++] = copy(rec);
    }
    free(rec);
    fclose(f);
}

/* Absolute path with resolved parents; a final symlink is kept as a symlink. */
static char *absolute(const char *input) {
    char tmp[PATH_MAX], real[PATH_MAX], *out;
    const char *home = getenv("HOME");
    if (input[0] == '~' && (!input[1] || input[1] == '/') && home) snprintf(tmp, sizeof tmp, "%s%s", home, input + 1);
    else snprintf(tmp, sizeof tmp, "%s", input);
    for (size_t n = strlen(tmp); n > 1 && tmp[n - 1] == '/';) tmp[--n] = 0;
    char *slash = strrchr(tmp, '/'), *name = slash ? slash + 1 : tmp;
    if (!*name || !strcmp(name, ".") || !strcmp(name, "..")) return realpath(tmp, real) ? copy(real) : copy(tmp);
    const char *dir = ".";
    if (slash == tmp) dir = "/";
    else if (slash) { *slash = 0; dir = tmp; }
    if (!realpath(dir, real)) { if (slash && slash != tmp) *slash = '/'; return copy(tmp); }
    if (asprintf(&out, "%s/%s", strcmp(real, "/") ? real : "", name) < 0) die("out of memory");
    return out;
}

static int add_target(const char *input) {
    struct stat st;
    char *path = absolute(input);
    if (lstat(path, &st)) { snprintf(message, sizeof message, "Not found or not accessible"); free(path); return -1; }
    for (size_t i = 0; i < n_targets; i++) if (!strcmp(targets[i], path)) { free(path); return 0; }
    targets = grow(targets, (n_targets + 1) * sizeof *targets);
    targets[n_targets++] = path;
    save_targets();
    strcpy(message, "Added. Build a new baseline.");
    return 0;
}

static void remove_at(size_t i) {
    free(targets[i]);
    memmove(targets + i, targets + i + 1, (--n_targets - i) * sizeof *targets);
    save_targets();
    strcpy(message, "Removed. Build a new baseline.");
}

static void save_setting(const char *name, int value) {
    FILE *f = fopen(in_data(name), "w");
    if (f) { fprintf(f, "%d\n", value); fclose(f); }
}

static int load_setting(const char *name, int fallback, int min, int max) {
    FILE *f = fopen(in_data(name), "r");
    int v;
    if (!f) return fallback;
    if (fscanf(f, "%d", &v) != 1 || v < min || v > max) v = fallback;
    fclose(f);
    return v;
}

/* ---------- terminal interface ---------- */
static struct termios cooked, raw;
static volatile sig_atomic_t quit;
static void on_signal(int s) { if (s != SIGWINCH) quit = 1; }

static void restore(void) {
    tcsetattr(STDIN_FILENO, TCSAFLUSH, &cooked);
    printf("\033[0m\033[?25h\033[?1049l");
    fflush(stdout);
}

static int rows = 24, cols = 80;
static const char *colors(int what) { /* 0 base, 1 accent, 2 danger */
    static const char *t[2][3] = {
        {"\033[0m\033[48;5;255m\033[38;5;235m", "\033[38;5;29m", "\033[38;5;124m"},
        {"\033[0m\033[48;5;234m\033[38;5;253m", "\033[38;5;79m", "\033[38;5;167m"}};
    return t[dark][what];
}

static void line(const char *style, const char *text) {
    char safe[2048];
    clean(safe, sizeof safe, text);
    size_t end = 0;
    for (int width = 0; safe[end]; end++)
        if (((unsigned char)safe[end] & 0xC0) != 0x80 && ++width > cols - 2) break;
    printf("%s%s %.*s%s\033[K\n", colors(0), style, (int)end, safe, colors(0));
}

static void draw(void) {
    struct winsize w;
    if (!ioctl(STDOUT_FILENO, TIOCGWINSZ, &w) && w.ws_row && w.ws_col) { rows = w.ws_row; cols = w.ws_col; }
    char t[PATH_MAX + 64], id[17];
    size_t bad = 0, room = rows > 11 ? rows - 11 : 1;
    for (size_t i = 0; i < active.n; i++) bad += !strcmp(active.v[i].kind, "unreadable");
    baseline_id(id);
    printf("\033[H");
    snprintf(t, sizeof t, "FileSentry  |  %s  |  view: %s", running ? "Monitoring" : "Stopped", alerts_view ? "alerts" : "monitor");
    line(colors(1), t);
    line("", "");
    snprintf(t, sizeof t, "Files in baseline: %zu   Deviations: %zu   Unreadable: %zu   Last scan: %s",
             base.n, active.n - bad, bad, last_scan);
    line("", t);
    snprintf(t, sizeof t, "Baseline ID: %s   Full rescan every %ds", id, interval);
    line("", t);
    line("", "");
    line("\033[1m", alerts_view ? "Alerts (newest first)" : "Watched files and folders");
    if (alerts_view) {
        for (size_t i = 0; i < n_events && i < room; i++)
            line(strstr(events[i], "  critical  ") ? colors(2) : "", events[i]);
        if (!n_events) line("", "No alerts.");
    } else {
        for (size_t i = 0; i < n_targets && i < room; i++) {
            snprintf(t, sizeof t, "%zu. %s", i + 1, targets[i]);
            line("", t);
        }
        if (!n_targets) line("", "Nothing yet. Press a to add a file or folder.");
    }
    line("", "");
    line(colors(1), message);
    line(colors(1), "[a]dd [r]emove [b]aseline [s]tart/stop [i]nterval [t]heme [Tab] view [c]lear [q]uit");
    printf("\033[J");
    fflush(stdout);
}

static int ask(const char *prompt, char *out, size_t size) {
    tcsetattr(STDIN_FILENO, TCSAFLUSH, &cooked);
    printf("%s\n%s\033[K\033[?25h", colors(0), prompt);
    fflush(stdout);
    int ok = fgets(out, size, stdin) != NULL;
    if (ok) out[strcspn(out, "\n")] = 0;
    clearerr(stdin);
    tcsetattr(STDIN_FILENO, TCSAFLUSH, &raw);
    printf("\033[?25l\033[2J");
    return ok && out[0];
}

static void start_watch(void) {
    watch_fd = inotify_init1(IN_NONBLOCK | IN_CLOEXEC); /* -1 falls back to interval scans */
    running = 1;
}

/* Waits for input, a file event or the next rescan. Returns a key or 0; scans when due. */
static int tick(int input) {
    static time_t next, last;
    time_t now = time(NULL);
    if (running && (now >= next || !last)) {
        size_t fresh = scan();
        if (fresh) notify(fresh);
        last = time(NULL);
        next = last + interval;
        if (input < 0) for (size_t i = fresh; i-- > 0;) puts(events[i]);
        fflush(stdout);
    }
    if (input >= 0) draw();
    struct pollfd p[2] = {{input, POLLIN, 0}, {watch_fd, POLLIN, 0}};
    if (poll(p, 2, 1000) <= 0) return 0;
    if (p[1].revents & POLLIN) {
        char buf[4096];
        usleep(200000);
        while (read(watch_fd, buf, sizeof buf) > 0) {}
        next = last + 1; /* at most one event-driven scan per second */
    }
    char key = 0;
    if (p[0].revents & POLLIN && read(input, &key, 1) != 1) quit = 1;
    if (p[0].revents & (POLLHUP | POLLERR)) quit = 1;
    return key;
}

static void ui(void) {
    char in[PATH_MAX], *end;
    if (!isatty(STDIN_FILENO) || !isatty(STDOUT_FILENO)) die("the interface needs a terminal (use 'check' or 'watch')");
    tcgetattr(STDIN_FILENO, &cooked);
    raw = cooked;
    raw.c_lflag &= ~(ICANON | ECHO);
    raw.c_cc[VMIN] = 1;
    raw.c_cc[VTIME] = 0;
    atexit(restore);
    tcsetattr(STDIN_FILENO, TCSAFLUSH, &raw);
    printf("\033[?1049h\033[?25l%s\033[2J", colors(0));
    while (!quit) {
        switch (tick(STDIN_FILENO)) {
        case 'q': quit = 1; break;
        case 'a': if (ask("Path to add: ", in, sizeof in)) add_target(in); break;
        case 'r':
            if (ask("Number to remove: ", in, sizeof in)) {
                unsigned long n = strtoul(in, &end, 10);
                if (!*end && n >= 1 && n <= n_targets) remove_at(n - 1);
            }
            break;
        case 'b':
            if (!have_base || (ask("Trust current file states? [y/N] ", in, sizeof in) && tolower((unsigned char)*in) == 'y'))
                build_baseline();
            break;
        case 's':
            if (running) { stop_watch(); strcpy(message, "Stopped"); }
            else if (have_base) { message[0] = 0; start_watch(); }
            else strcpy(message, "Build a baseline first");
            break;
        case 'i':
            if (ask("Interval in seconds (1-9999): ", in, sizeof in)) {
                long n = strtol(in, &end, 10);
                if (!*end && n >= 1 && n <= 9999) save_setting("interval", interval = n);
            }
            break;
        case 't': save_setting("theme", dark = !dark); printf("%s\033[2J", colors(0)); break;
        case '\t': alerts_view = !alerts_view; break;
        case 'c': while (n_events) free(events[--n_events]); break;
        }
    }
    stop_watch();
}

int main(int argc, char **argv) {
    const char *custom = getenv("FILESENTRY_HOME"), *home = getenv("HOME");
    const char *cmd = argc > 1 ? argv[1] : "ui";
    umask(077);
    if (custom) snprintf(data_dir, sizeof data_dir, "%s", custom);
    else if (home) snprintf(data_dir, sizeof data_dir, "%s/.filesentry-c", home);
    else die("HOME is not set");
    if ((mkdir(data_dir, 0700) && errno != EEXIST) || stat(data_dir, &data_st)) die("cannot create data directory");

    struct sigaction sa = {.sa_handler = on_signal};
    sigaction(SIGINT, &sa, NULL);
    sigaction(SIGTERM, &sa, NULL);
    sigaction(SIGHUP, &sa, NULL);
    sigaction(SIGWINCH, &sa, NULL);
    signal(SIGCHLD, SIG_IGN);

    interval = load_setting("interval", 5, 1, 9999);
    dark = load_setting("theme", 0, 0, 1);
    load_targets();
    load_baseline();

    if (!strcmp(cmd, "ui")) ui();
    else if (!strcmp(cmd, "add")) {
        for (int i = 2; i < argc; i++) if (add_target(argv[i])) die(message);
    } else if (!strcmp(cmd, "remove")) {
        for (int i = 2; i < argc; i++) {
            char *p = absolute(argv[i]);
            size_t j = 0;
            while (j < n_targets && strcmp(targets[j], p)) j++;
            free(p);
            if (j == n_targets) die("not a watched target");
            remove_at(j);
        }
    } else if (!strcmp(cmd, "list")) {
        for (size_t i = 0; i < n_targets; i++) { char s[PATH_MAX]; clean(s, sizeof s, targets[i]); puts(s); }
    } else if (!strcmp(cmd, "baseline")) {
        char id[17];
        build_baseline();
        if (!have_base) die(message);
        baseline_id(id);
        printf("%s. ID: %s\n", message, id);
    } else if (!strcmp(cmd, "check")) {
        if (!have_base) die("build a baseline first");
        scan();
        for (size_t i = n_events; i-- > 0;) puts(events[i]);
        return active.n ? 1 : 0;
    } else if (!strcmp(cmd, "watch")) {
        if (!have_base) die("build a baseline first");
        if (argc > 2) {
            char *end;
            long n = strtol(argv[2], &end, 10);
            if (*end || n < 1 || n > 9999) die("invalid interval");
            interval = n;
        }
        start_watch();
        while (!quit) tick(-1);
    } else {
        puts("Usage: filesentry [ui | add PATH... | remove PATH... | list | baseline | check | watch [SECONDS]]");
        return strcmp(cmd, "help") ? 2 : 0;
    }
    return 0;
}
