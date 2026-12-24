/* rx3-blit.c - fast screen copies for DirectFB, linked into fbshim.so.
 *
 * The firmware redraws the interface about 50 times a second with IDirectFBSurface::Blit, from RGB565 surfaces with a transparent colour
 * (0xf81f) to the 32-bit framebuffer. On the console the GPU does it; here DirectFB falls back on its generic functions, one pixel at a
 * time and in two passes:
 *   Sop_rgb16_Kto_Dacc (RGB565 -> 64-bit accumulator)  and  Sacc_to_Aop_rgb32 (accumulator -> 32 bits)
 * Measured: 67% of a core of the computer, even with the console idle. Here the two passes become one, 8 pixels at a time with NEON (which
 * qemu turns into the computer's vector instructions), with exactly the same result.
 *
 * The hook: the functions are static, but DirectFB calls them through tables of pointers in .data.rel.ro. The pointer to the first one is
 * replaced; the originals stay as they are and serve all the other cases. The addresses are those of libdirectfb 1.4 in firmware 1.20: if
 * the expected instructions are not there, nothing is touched.
 *
 * Built -nostdlib like the rest of the shim. */
#include <arm_neon.h>

extern void *dlsym(void *, const char *);
extern volatile unsigned *rx3_frame;                                /* rx3-frame.c: [2] = rows drawn */

/* GenefxState, only the fields needed (positions read from libdirectfb's code) */
typedef struct state state;
typedef void (*op)(state *);
#define FUNCS(g)  ((op *)(g))                                       /* pipeline: a row of functions, ended by 0 */
#define FIELD(g, off, type) (*(type *)((char *)(g) + (off)))
#define LENGTH(g) FIELD(g, 0x80, int)                               /* pixels in the row */
#define AOP(g)    FIELD(g, 0xd8, unsigned *)                        /* destination */
#define ASTEP(g)  FIELD(g, 0xf4, int)
#define SKEY(g)   FIELD(g, 0x114, unsigned)                         /* transparent colour */
#define SOP(g)    (*FIELD(g, 0x154, const unsigned short **))       /* source */
#define SSTEP(g)  FIELD(g, 0x15c, int)

#define OFF_ANCHOR 0x318bcu   /* dfb_sort_triangle, the only exported one nearby: gives the library's base */
#define OFF_SOP    0x33a44u   /* Sop_rgb16_Kto_Dacc */
#define OFF_SACC   0x39a44u   /* Sacc_to_Aop_rgb32 */
#define OFF_TAB    0x81010u   /* .data.rel.ro */
#define OFF_TABEND 0x81d18u

static op real_sop, real_sacc;

static void row(unsigned *d, const unsigned short *s, int n, unsigned short key)
{
   const uint16x8_t k = vdupq_n_u16(key), m5 = vdupq_n_u16(0x00f8), m3 = vdupq_n_u16(0x0007);
   const uint16x8_t mg = vdupq_n_u16(0xfc00), mg2 = vdupq_n_u16(0x0300);
   const unsigned kk = (unsigned)key << 16 | key;
   while (n >= 8) {
      const unsigned *w = (const unsigned *)s;
      if (w[0] == kk && w[1] == kk && w[2] == kk && w[3] == kk) { s += 8; d += 8; n -= 8; continue; }   /* all transparent */
      uint16x8_t p = vld1q_u16(s);
      uint16x8_t r = vorrq_u16(vandq_u16(vshrq_n_u16(p, 8), m5), vshrq_n_u16(p, 13));
      uint16x8_t b = vorrq_u16(vandq_u16(vshlq_n_u16(p, 3), m5), vandq_u16(vshrq_n_u16(p, 2), m3));
      uint16x8_t g = vorrq_u16(vandq_u16(vshlq_n_u16(p, 5), mg), vandq_u16(vshrq_n_u16(p, 1), mg2));
      uint16x8x2_t o = vzipq_u16(vorrq_u16(g, b), r);
      uint16x8_t t = vceqq_u16(p, k);
      uint64x2_t any = vreinterpretq_u64_u16(t);
      if (vgetq_lane_u64(any, 0) | vgetq_lane_u64(any, 1)) {   /* some transparent pixels: the background stays there */
         uint16x8x2_t z = vzipq_u16(t, t);
         o.val[0] = vbslq_u16(z.val[0], vreinterpretq_u16_u32(vld1q_u32(d)), o.val[0]);
         o.val[1] = vbslq_u16(z.val[1], vreinterpretq_u16_u32(vld1q_u32(d + 4)), o.val[1]);
      }
      vst1q_u32(d, vreinterpretq_u32_u16(o.val[0]));
      vst1q_u32(d + 4, vreinterpretq_u32_u16(o.val[1]));
      s += 8; d += 8; n -= 8;
   }
   for (; n > 0; n--, s++, d++) {
      unsigned p = *s;
      if (p != key) *d = ((p >> 8 & 0xf8) | p >> 13) << 16 | ((p << 5 & 0xfc00) | (p >> 1 & 0x300)) | ((p << 3 & 0xf8) | (p >> 2 & 7));
   }
}

static void fast_sop(state *g)
{
   op *f = FUNCS(g);
   rx3_frame[2]++;
   /* The second pass is taken out of this operation's pipeline: DirectFB writes it again for each operation (gAcquire), and a
      pipeline with only the first step, without an output, exists only because we shortened it on the row before. */
   if (f[0] == fast_sop && (!f[1] || (f[1] == real_sacc && !f[2])) && SSTEP(g) == 1 && ASTEP(g) == 1) {
      f[1] = 0;
      row(AOP(g), SOP(g), LENGTH(g), (unsigned short)SKEY(g));
      return;
   }
   if (!f[1]) { f[1] = real_sacc; f[2] = 0; }
   real_sop(g);
}

__attribute__((constructor)) static void rx3_blit_init(void)
{
   char *a = dlsym((void *)0, "dfb_sort_triangle");   /* 0 = RTLD_DEFAULT; missing in child processes (sh, blkid) */
   if (!a) return;
   char *base = a - OFF_ANCHOR;
   if (((unsigned)base & 0xfff) || *(unsigned *)(base + OFF_SOP) != 0xe92d0ff0u || *(unsigned *)(base + OFF_SACC) != 0xe92d0070u) return;
   real_sop = (op)(base + OFF_SOP);
   real_sacc = (op)(base + OFF_SACC);
   for (op *p = (op *)(base + OFF_TAB); p < (op *)(base + OFF_TABEND); p++)
      if (*p == real_sop) *p = fast_sop;
}
