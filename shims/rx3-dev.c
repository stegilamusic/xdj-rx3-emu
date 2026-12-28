/* rx3-dev.c - the devices the XDJ-RX3 player looks for and a PC does not have. Part of rx3shim.so (LD_PRELOAD).
 *
 *  - Frame buffer: /dev/fb0 is a plain file of 1280x800 pixels, 16 bits each (RGB565), as the firmware wants it. The frame buffer requests are
 *    answered here, with a fixed mode. The vertical sync is the clock in rx3-frame.c.
 *  - Board peripherals (touch controller, GPIO, supply monitor): their requests succeed and read as "all quiet".
 *  - Unmounting a stick that is already gone is not an error: the firmware would keep retrying for a minute.
 *
 * Built with -nostdlib: only what the firmware's own libc (glibc 2.13) offers at run time. */
#include <asm/ioctl.h>
#include <errno.h>
#include <linux/fb.h>
#include <stdarg.h>
#include <string.h>

#define NEXT ((void *)-1)                         /* RTLD_NEXT */
extern void *dlsym(void *, const char *);
extern long syscall(long, ...);
extern void rx3_vsync(void);

enum { WIDTH = 1280, HEIGHT = 800, DEPTH = 2, SYS_IOCTL = 54, DEEPBIND = 8 };

static void screen_layout(struct fb_fix_screeninfo *f)
{
   memset(f, 0, sizeof *f);
   strcpy(f->id, "RX3");
   f->type = FB_TYPE_PACKED_PIXELS;
   f->visual = FB_VISUAL_TRUECOLOR;
   f->line_length = WIDTH * DEPTH;
   f->smem_len = WIDTH * HEIGHT * DEPTH;
}

static void screen_mode(struct fb_var_screeninfo *v)
{
   memset(v, 0, sizeof *v);
   v->xres = v->xres_virtual = WIDTH;
   v->yres = v->yres_virtual = HEIGHT;
   v->bits_per_pixel = 8 * DEPTH;
   v->red.offset = 11;
   v->green.offset = 5;
   v->red.length = v->blue.length = 5;
   v->green.length = 6;
   v->width = 216;                                 /* mm: the console's 10.1 inch panel */
   v->height = 135;
   v->pixclock = 20000;                            /* ps; any plausible timing will do, nothing is scanned out */
   v->left_margin = v->right_margin = 40;
   v->upper_margin = v->lower_margin = 10;
   v->hsync_len = 20;
   v->vsync_len = 3;
}

/* Requests of the frame buffer. 1 = answered here, with the result in *r. */
static int screen_request(unsigned long what, void *arg, int *r)
{
   *r = 0;
   switch (what) {
   case FBIOGET_FSCREENINFO: screen_layout(arg); return 1;
   case FBIOGET_VSCREENINFO: screen_mode(arg); return 1;
   case FBIOPUT_VSCREENINFO:
      if (((struct fb_var_screeninfo *)arg)->bits_per_pixel != 8 * DEPTH) { errno = EINVAL; *r = -1; }
      return 1;
   case FBIO_WAITFORVSYNC: rx3_vsync(); return 1;
   case FBIOPAN_DISPLAY: case FBIOGETCMAP: case FBIOPUTCMAP: case FBIOBLANK: return 1;
   }
   return 0;
}

/* Requests of the board's own drivers, told apart by their type byte. */
static int board_request(unsigned long what, void *arg)
{
   unsigned type = _IOC_TYPE(what), size = _IOC_SIZE(what), read = _IOC_DIR(what) & _IOC_READ;
   if (type == 'p') {                              /* touch, GPIO, panel processors: nothing pressed, nothing wrong */
      if (read && arg && size <= 64) memset(arg, 0, size);
      return 1;
   }
   if (type == 'k' && _IOC_NR(what) <= 1) {        /* the SPI drivers: mode, then speed */
      if (read) { if (size == 4) *(unsigned *)arg = 3; else if (size == 2) *(unsigned short *)arg = 3900; }
      return 1;
   }
   return 0;
}

int ioctl(int fd, unsigned long what, ...)
{
   va_list rest;
   va_start(rest, what);
   void *arg = va_arg(rest, void *);
   va_end(rest);
   int r;
   if (screen_request(what, arg, &r)) return r;
   if (board_request(what, arg)) return 0;
   return (int)syscall(SYS_IOCTL, fd, what, arg);
}

/* The firmware loads its DirectFB modules with RTLD_DEEPBIND, which would put the libraries' own functions before these. */
void *dlopen(const char *name, int flags)
{
   static void *(*real)(const char *, int);
   if (!real) real = dlsym(NEXT, "dlopen");
   return real(name, flags & ~DEEPBIND);
}

int umount2(const char *where, int flags)
{
   static int (*real)(const char *, int);
   if (!real) real = dlsym(NEXT, "umount2");
   int r = real(where, flags);
   if (r < 0 && (errno == EINVAL || errno == ENOENT) && where && !strncmp(where, "/media/usb", 10)) return 0;
   return r;
}

int umount(const char *where) { return umount2(where, 0); }
