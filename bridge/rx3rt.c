/* rx3rt.c - the real-time part of the bridge: screen and audio to the browser, over WebSocket.
 *
 * A native library that rx3_web.py loads with ctypes: the bridge does the WebSocket handshake and then calls
 * rt_screen() or rt_audio() with the socket; ctypes lets go of the GIL, so in the meantime Python is all for the
 * commands. The two functions return when the browser closes. Built by engine/build-shims.sh.
 *
 * SCREEN. The shim (shims/rx3-frame.c) writes into /tmp/rx3-frame a counter of the vsyncs and one of the rows drawn:
 * after each vsync the firmware draws for ~2 ms and then waits. As soon as the rows stop growing the frame is
 * whole: it is compared with the last one sent and only the rows that changed leave, without loss.
 *   message:  u32 frames skipped so far, u32 rows, then for each changed row:
 *     u16 y, u16 x0, u16 n, u16 mode   (mode 0: difference from the previous frame; 1: from the row above)
 *     u32 words: (same << 16 | different) followed by `different` values to XOR with the reference, until
 *     the n pixels are covered. RGBA pixels (A = 255), the format of ImageData.
 * The browser answers with a message for each frame shown: at most WINDOW are on their way, so if the page falls
 * behind, frames are skipped instead of piling up delay.
 * At switch-on, as long as /tmp/rx3-boot.565 (16 bits) exists, that is shown: the kernel's logo with the bar that
 * the original program draws over it (see engine/boot-screen.py). The player starts behind it.
 *
 * AUDIO. wsl-shim.c adds the samples to /tmp/rx3-master.raw (or rx3-cue.raw) 64 at a time; here the file is looked at every
 * half millisecond and whatever is new is sent at once: PCM S16LE stereo at 44.1 kHz.
 */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <sched.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/prctl.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

#define W 1280
#define H 800
#define FRAME (W * H * 4)
#define WINDOW 3

struct frame_info { uint32_t magic, vsync, rows, pad[13]; };      /* written by shims/rx3-frame.c */

static double now_ms(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC_RAW, &t); return t.tv_sec * 1e3 + t.tv_nsec / 1e6; }
static void nap_us(long us) { struct timespec t = { 0, us * 1000 }; nanosleep(&t, 0); }

static int send_all(int s, const uint8_t *p, size_t n)
{
   while (n) {
      ssize_t k = send(s, p, n, MSG_NOSIGNAL);
      if (k < 0 && errno == EINTR) continue;
      if (k < 0 && (errno == EAGAIN || errno == EWOULDBLOCK)) { struct pollfd f = { s, POLLOUT, 0 }; if (poll(&f, 1, 5000) <= 0) return -1; continue; }
      if (k <= 0) return -1;
      p += k; n -= (size_t)k;
   }
   return 0;
}

/* sends a binary message; before `body` there are at least 10 free bytes for the header */
static int ws_send(int s, uint8_t *body, size_t n)
{
   uint8_t *h;
   if (n < 126) { h = body - 2; h[1] = (uint8_t)n; }
   else if (n < 65536) { h = body - 4; h[1] = 126; h[2] = (uint8_t)(n >> 8); h[3] = (uint8_t)n; }
   else { h = body - 10; h[1] = 127; for (int i = 0; i < 8; i++) h[2 + i] = (uint8_t)((uint64_t)n >> (56 - 8 * i)); }
   h[0] = 0x82;
   return send_all(s, h, n + (size_t)(body - h));
}

/* reads what the browser sends (short masked messages). Gives back how many data messages, -1 if it has closed. */
struct reader { uint8_t b[4096]; size_t have; };
static int ws_drain(int s, struct reader *r)
{
   int msgs = 0;
   for (;;) {
      ssize_t k = recv(s, r->b + r->have, sizeof r->b - r->have, MSG_DONTWAIT);
      if (k == 0) return -1;
      if (k < 0) { if (errno == EAGAIN || errno == EWOULDBLOCK) return msgs; if (errno == EINTR) continue; return -1; }
      r->have += (size_t)k;
      size_t i = 0;
      while (r->have - i >= 6) {
         unsigned op = r->b[i] & 15, len = r->b[i + 1] & 127;
         if (len > 125) return -1;                    /* here the browser only sends acknowledgements of a few bytes */
         if (r->have - i < 6 + len) break;
         if (op == 8) return -1;
         if (op == 1 || op == 2) msgs++;
         i += 6 + len;
      }
      memmove(r->b, r->b + i, r->have - i); r->have -= i;
   }
}

/* one row: control words and differences from `ref` */
static uint32_t *encode(uint32_t *o, const uint32_t *a, const uint32_t *ref, int n)
{
   int x = 0;
   while (x < n) {
      int z = x; while (z < n && a[z] == ref[z]) z++;
      uint32_t *ctl = o++; int e = z, last = z;
      /* a run of different ones goes on until at least two equal ones in a row are found */
      while (e < n) { if (a[e] != ref[e]) { e++; last = e; } else { if (e + 1 >= n || a[e + 1] == ref[e + 1]) break; e++; } }
      for (int i = z; i < last; i++) *o++ = a[i] ^ ref[i];
      *ctl = (uint32_t)(z - x) << 16 | (uint32_t)(last - z);
      x = last;
      if (last == z) break;                           /* all the same to the end */
   }
   return o;
}

static int differ(const uint32_t *a, const uint32_t *b, int n) { int c = 0; for (int i = 0; i < n; i++) c += a[i] != b[i]; return c; }

#define BOOT (W * H * 2)
static uint32_t rgba565(uint16_t p)        /* from 16 bits to the page's format */
{
   uint32_t r = p >> 11, g = p >> 5 & 63, b = p & 31;
   return 0xff000000u | (b << 3 | b >> 2) << 16 | (g << 2 | g >> 4) << 8 | (r << 3 | r >> 2);
}

int rt_screen(int s, const char *fbpath, const char *infopath, const char *bootpath, volatile uint32_t *frames)
{
   int fd = open(fbpath, O_RDONLY | O_CLOEXEC);
   if (fd < 0) return -1;
   const uint32_t *fb = mmap(0, FRAME, PROT_READ, MAP_SHARED, fd, 0); close(fd);
   if (fb == MAP_FAILED) return -1;
   prctl(PR_SET_TIMERSLACK, 1000);
   const struct frame_info *fi = 0; double look = -1e9; ino_t ino = 0;
   const uint8_t *boot = 0; double peek = -1e9; ino_t bino = 0;
   uint32_t *raw = calloc(1, FRAME), *rgb = calloc(1, FRAME), *line = malloc(W * 4);
   uint8_t *buf = malloc(64 + FRAME * 2 + H * 16);
   struct reader rd = { .have = 0 };
   uint32_t lost = 0, vs = 0, lastvs = 0, rows = 0; int first = 1, turned = 0, flying = 0, rc = 0, done = 1; double sent = now_ms(), tvs = 0, seen = 0;
   if (!raw || !rgb || !line || !buf) { rc = -1; goto out; }
   for (;;) {
      int k = ws_drain(s, &rd); if (k < 0) break;
      flying -= k; if (flying < 0) flying = 0;
      double t = now_ms();
      if (flying >= WINDOW) {                         /* the page is behind: wait for its acknowledgements */
         struct pollfd f = { s, POLLIN, 0 }; poll(&f, 1, 100);
         if (now_ms() - sent > 3000) flying = 0;
         continue;
      }
      if (t - look > 1000) {                          /* the counters' file is new at each start of the player */
         struct stat st; look = t;
         int f = open(infopath, O_RDONLY | O_CLOEXEC), ok = f >= 0 && !fstat(f, &st) && st.st_size >= (off_t)sizeof *fi;
         if (fi && (!ok || st.st_ino != ino)) { munmap((void *)fi, sizeof *fi); fi = 0; }
         if (ok && !fi) { fi = mmap(0, sizeof *fi, PROT_READ, MAP_SHARED, f, 0); if (fi == MAP_FAILED) fi = 0; ino = st.st_ino; }
         if (f >= 0) close(f);
      }
      if (t - peek > 15) {                            /* switch-on: the original screen appears and disappears with its file */
         struct stat st; peek = t;
         int there = !stat(bootpath, &st) && st.st_size >= BOOT;
         if (boot && (!there || st.st_ino != bino)) { munmap((void *)boot, BOOT); boot = 0; turned = 1; }
         if (there && !boot) {
            int f = open(bootpath, O_RDONLY | O_CLOEXEC);
            if (f >= 0) { boot = mmap(0, BOOT, PROT_READ, MAP_SHARED, f, 0); close(f); if (boot == MAP_FAILED) boot = 0; else { bino = st.st_ino; turned = 1; } }
         }
      }
      if (boot || turned) { if (!turned) nap_us(8000); lastvs = 0; }
      else if (fi && fi->magic == 0x31465852 && !first) {
         volatile const struct frame_info *v = fi;
         if (v->rows != rows) {                       /* it is drawing: wait until it stops for 0.4 ms (at most 6) */
            double quiet = t; uint32_t r = v->rows;
            for (;;) { nap_us(80); double n = now_ms(); if (v->rows != r) { r = v->rows; quiet = n; } else if (n - quiet > .4) break; if (n - t > 6) break; }
            rows = r; vs = v->vsync; done = 1;
         } else if (v->vsync != vs) { vs = v->vsync; tvs = t; done = 0; continue; }
         else if (!done && t - tvs > 4) done = 1;     /* no rows counted: a look for drawings that go other ways */
         else if (t - seen < 250) { nap_us(200); continue; }
         if (lastvs && vs - lastvs > 1 && vs - lastvs < 600) lost += vs - lastvs - 1;      /* gone by while waiting for the page */
         lastvs = vs;
      } else if (!first) nap_us(4000);
      seen = t;
      uint32_t *o = (uint32_t *)(buf + 16), *head = o; o += 2; uint32_t n = 0;
      for (int y = 0; y < H; y++) {
         const void *src = boot ? (const void *)(boot + y * W * 2) : (const void *)(fb + y * W);
         uint32_t *old = raw + y * W, *dst = rgb + y * W; size_t len = boot ? W * 2 : W * 4;
         if (!first && !turned && !memcmp(src, old, len)) continue;
         memcpy(old, src, len);
         if (boot) for (int x = 0; x < W; x++) line[x] = rgba565(((const uint16_t *)src)[x]);
         else
         for (int x = 0; x < W; x++) { uint32_t p = old[x]; line[x] = 0xff000000u | (p & 0xff00) | (p >> 16 & 0xff) | (p & 0xff) << 16; }
         int x0 = 0, x1 = W;
         if (!first) { while (x0 < W && line[x0] == dst[x0]) x0++; if (x0 == W) continue; while (line[x1 - 1] == dst[x1 - 1]) x1--; }
         int w = x1 - x0, up = y && differ(line + x0, dst - W + x0, w) < differ(line + x0, dst + x0, w);
         *o++ = (uint32_t)y | (uint32_t)x0 << 16; *o++ = (uint32_t)w | (uint32_t)up << 16;
         o = encode(o, line + x0, up ? dst - W + x0 : dst + x0, w);   /* the row above is already the new one, as in the browser */
         memcpy(dst + x0, line + x0, (size_t)w * 4); n++;
      }
      first = turned = 0;
      t = now_ms();
      if (!n && t - sent < 1000) continue;            /* an empty message every second keeps the connection alive */
      head[0] = lost; head[1] = n;
      if (ws_send(s, (uint8_t *)head, (size_t)((uint8_t *)o - (uint8_t *)head))) break;
      if (n && frames) ++*frames;
      flying++; sent = t;
   }
out:
   if (fi) munmap((void *)fi, sizeof *fi);
   if (boot) munmap((void *)boot, BOOT);
   munmap((void *)fb, FRAME); free(raw); free(rgb); free(line); free(buf);
   return rc;
}

int rt_audio(int s, const char *path)
{
   uint8_t *buf = malloc(16 + 32768); if (!buf) return -1;
   struct reader rd = { .have = 0 }; int fd = -1; off_t pos = -1; double look = -1e9, live = now_ms();
   struct sched_param urgent = { .sched_priority = 40 };
   sched_setscheduler(0, SCHED_FIFO, &urgent);          /* this thread, which ends with the page: right after the one that makes the audio */
   prctl(PR_SET_TIMERSLACK, 1000);
   for (;;) {
      if (ws_drain(s, &rd) < 0) break;
      double t = now_ms(); struct stat st;
      if (fd < 0 || t - look > 500) {                 /* file made again by a restart of the player? */
         struct stat now; look = t;
         if (stat(path, &now)) { if (fd >= 0) close(fd); fd = -1; pos = -1; }
         else if (fd < 0 || fstat(fd, &st) || st.st_ino != now.st_ino) { if (fd >= 0) close(fd); fd = open(path, O_RDONLY | O_CLOEXEC); pos = -1; }
      }
      if (fd >= 0 && !fstat(fd, &st)) {
         off_t size = st.st_size & ~(off_t)3;
         if (pos < 0) pos = size;                     /* start live */
         else if (size < pos) pos = 0;                /* truncated at 32 MB: starts over */
         if (size - pos > 44100 * 4 / 5) pos = size - 1764;      /* still for more than 0.2 s: jump to the present */
         if (size > pos) {
            size_t n = (size_t)(size - pos); if (n > 32768) n = 32768;
            ssize_t k = pread(fd, buf + 16, n, pos);
            if (k > 0) { k &= ~3; pos += k; if (ws_send(s, buf + 16, (size_t)k)) break; live = t; }
         }
      }
      if (t - live > 1000) { live = t; if (ws_send(s, buf + 16, 0)) break; }
      nap_us(400);
   }
   if (fd >= 0) close(fd);
   free(buf);
   return 0;
}
