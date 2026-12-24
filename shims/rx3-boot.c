/* rx3-boot.c - il minimo per far girare qui /usr/bin/progressbar, la barra di accensione originale della console.
 *
 * Il programma (preso dal kernel da scripts/boot-screen.py, non modificato) apre /dev/fb0, chiede com'e' fatto lo schermo e
 * ci disegna la barra. Sulla console a quel punto lo schermo e' a 16 bit; qui /dev/fb0 e' gia' quello a 32 bit del player,
 * che intanto si avvia dietro. Quindi si apre /tmp/rx3-boot.565, dove il bridge ha gia' messo il logo del kernel, e si
 * risponde "1280x800 a 16 bit". Il bridge (rx3rt.c) mostra quel file finche' esiste.
 *
 * Caricato con LD_PRELOAD solo in progressbar. Compilato -nostdlib: niente versioni di glibc piu' nuove di quella del chroot. */
#include <linux/fb.h>

static long sys3(long n, long a, long b, long c)
{
   register long r0 asm("r0") = a, r1 asm("r1") = b, r2 asm("r2") = c, r7 asm("r7") = n;
   asm volatile("svc 0" : "+r"(r0) : "r"(r1), "r"(r2), "r"(r7) : "memory");
   return r0;
}

static int same(const char *a, const char *b) { while (*a && *a == *b) a++, b++; return *a == *b; }
static void clear(void *p, unsigned n) { volatile unsigned char *q = p; while (n--) *q++ = 0; }

int open(const char *path, int flags, ...)
{
   long fd = sys3(5, (long)(same(path, "/dev/fb0") ? "/tmp/rx3-boot.565" : path), flags, 0);
   return fd < 0 ? -1 : (int)fd;
}

int ioctl(int fd, unsigned long request, ...)
{
   __builtin_va_list ap; __builtin_va_start(ap, request); void *arg = __builtin_va_arg(ap, void *); __builtin_va_end(ap);
   (void)fd;
   if (request == FBIOGET_FSCREENINFO) {
      struct fb_fix_screeninfo *f = arg; clear(f, sizeof *f);
      f->smem_len = 1280 * 800 * 2; f->line_length = 1280 * 2; f->visual = FB_VISUAL_TRUECOLOR;
      return 0;
   }
   if (request == FBIOGET_VSCREENINFO) {
      struct fb_var_screeninfo *v = arg; clear(v, sizeof *v);
      v->xres = v->xres_virtual = 1280; v->yres = v->yres_virtual = 800; v->bits_per_pixel = 16;
      v->red.offset = 11; v->red.length = 5; v->green.offset = 5; v->green.length = 6; v->blue.length = 5;
      return 0;
   }
   return -1;
}
