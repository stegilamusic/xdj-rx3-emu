/* rx3-blit.c - fast screen copies for DirectFB, linked into fbshim.so.
 *
 * On every frame the firmware draws the interface again with IDirectFBSurface::Blit: RGB565 surfaces with a transparent colour (0xf81f), a
 * million pixels, onto the framebuffer, which is RGB565 too. On the console the GPU does it; here DirectFB falls back on its generic
 * function, Bop_16_Kto_Aop, one or two pixels at a time. Here it is 32 at a time with NEON, with exactly the same result.
 *
 * What is fast under qemu is not what is fast on the console:
 *  - the simple NEON operations on integers become one instruction of the computer; vzip, vuzp, vtbl, vmovl, vmovn and everything with
 *    floats become a call to a function. This is why the framebuffer has 16 bits, as the firmware wants: with 32 every pixel had to be
 *    widened here, and it alone took 10 of the 16.7 ms of a frame. The bridge does it, outside qemu, only for the rows that changed;
 *  - a jump to another page of 4 KB goes through a table: a loop that lies across two pages takes twice as long. Hence "aligned";
 *  - a jump taken or not costs more than the work it saves: the transparent pixels are not looked for, they are blended.
 *
 * The hook: the function is static, but DirectFB calls it through tables of pointers in .data.rel.ro. The pointer is replaced; the original
 * serves the other cases (backwards, or onto itself). The addresses are those of libdirectfb 1.4 in firmware 1.20: if the expected
 * instructions are not there, nothing is touched.
 *
 * Built -nostdlib like the rest of the shim. */
#include <arm_neon.h>

extern void *dlsym(void *, const char *);
extern volatile unsigned *rx3_frame;                                /* rx3-frame.c: [2] = rows drawn */
extern unsigned char *rx3_screen;                                   /* g2d-shim.c: where the framebuffer is */
extern unsigned long rx3_screen_len;

/* GenefxState, only the fields needed (positions read from libdirectfb's code) */
typedef struct state state;
typedef void (*op)(state *);
#define FIELD(g, off, type) (*(type *)((char *)(g) + (off)))
#define LENGTH(g) FIELD(g, 0x80, int)                               /* pixels in the row */
#define AOP(g)    FIELD(g, 0xd8, unsigned short *)                  /* destination */
#define BOP(g)    FIELD(g, 0xe4, const unsigned short *)            /* source */
#define SKEY(g)   FIELD(g, 0x114, unsigned)                         /* transparent colour */
#define SSTEP(g)  FIELD(g, 0x15c, int)

#define OFF_ANCHOR 0x318bcu   /* dfb_sort_triangle, the only exported one nearby: gives the library's base */
#define OFF_BOP    0x31970u   /* Bop_16_Kto_Aop */
#define OFF_TAB    0x81010u   /* .data.rel.ro */
#define OFF_TABEND 0x81d18u

static op real_bop;

#define KEEP(p, d, k) vbslq_u16(vceqq_u16(p, k), d, p)              /* where the source is transparent, what was there */

__attribute__((noinline, aligned(512))) static void row(unsigned short *d, const unsigned short *s, int n, unsigned short key)
{
   const uint16x8_t k = vdupq_n_u16(key);
   for (; n >= 32; s += 32, d += 32, n -= 32) {
      uint16x8_t a = vld1q_u16(s), b = vld1q_u16(s + 8), c = vld1q_u16(s + 16), e = vld1q_u16(s + 24);
      vst1q_u16(d, KEEP(a, vld1q_u16(d), k));
      vst1q_u16(d + 8, KEEP(b, vld1q_u16(d + 8), k));
      vst1q_u16(d + 16, KEEP(c, vld1q_u16(d + 16), k));
      vst1q_u16(d + 24, KEEP(e, vld1q_u16(d + 24), k));
   }
   for (; n >= 8; s += 8, d += 8, n -= 8) vst1q_u16(d, KEEP(vld1q_u16(s), vld1q_u16(d), k));
   for (; n > 0; n--, s++, d++) if (*s != key) *d = *s;
}

static void fast_bop(state *g)
{
   unsigned short *d = AOP(g); const unsigned short *s = BOP(g); int n = LENGTH(g);
   if ((unsigned long)d - (unsigned long)rx3_screen < rx3_screen_len) rx3_frame[2]++;
   if (SSTEP(g) == 1 && (d + n <= s || s + n <= d)) row(d, s, n, (unsigned short)SKEY(g)); else real_bop(g);
}

__attribute__((constructor)) static void rx3_blit_init(void)
{
   char *a = dlsym((void *)0, "dfb_sort_triangle");   /* 0 = RTLD_DEFAULT; missing in child processes (sh, blkid) */
   if (!a) return;
   char *base = a - OFF_ANCHOR;
   const unsigned *f = (const unsigned *)(base + OFF_BOP);
   if (((unsigned)base & 0xfff) || f[0] != 0xe92d0ff0u || f[2] != 0xe590615cu || f[7] != 0xe59010d8u) return;
   real_bop = (op)f;
   for (op *p = (op *)(base + OFF_TAB); p < (op *)(base + OFF_TABEND); p++)
      if (*p == real_bop) *p = fast_bop;
}
