/* qemu-check.c - an ARM program that does a lot of float work and prints a number for each kind. Run with Ubuntu's qemu and with ours
 * (patch-qemu.py), it has to print the same: every bit of the results and every flag goes into the numbers. Built -nostdlib. */
#include <arm_neon.h>

typedef unsigned u;
static long sys(long n, long a, long b, long c)
{
   register long r7 __asm__("r7") = n, r0 __asm__("r0") = a, r1 __asm__("r1") = b, r2 __asm__("r2") = c;
   __asm__ volatile("svc 0" : "+r"(r0) : "r"(r7), "r"(r1), "r"(r2) : "memory");
   return r0;
}

static void print(const char *name, u v)
{
   char t[32]; int n = 0;
   while (name[n] && n < 20) { t[n] = name[n]; n++; }
   t[n++] = ' ';
   for (int i = 28; i >= 0; i -= 4) t[n++] = "0123456789abcdef"[v >> i & 15];
   t[n++] = '\n';
   sys(4, 1, (long)t, n);
}

static u seed, hash;
static u any(void) { seed ^= seed << 13; seed ^= seed >> 17; seed ^= seed << 5; return seed; }
static void add(u v) { hash = (hash ^ v) * 16777619u; hash ^= hash >> 15; }

/* An ordinary number, of the size of sound samples; or, when `odd`, often one of the special cases */
static u number(int odd)
{
   u v = any(), k = any() & 31, sign = v & 0x80000000u, digits = v & 0x807fffffu;
   if (!odd) return digits | (100 + (any() & 31)) << 23;
   switch (k) {
   case 0: return 0;
   case 1: return 0x80000000u;
   case 2: return digits;                                           /* too small to be normal */
   case 3: return v | 0x7f800000;                                   /* not a number */
   case 4: return digits | 0x00800000;                              /* the smallest ones */
   case 5: return sign | 0x7f7fffff;                                /* the largest */
   case 6: return digits | (60 + (any() & 7)) << 23;                /* two of these multiplied are around the smallest */
   case 7: return sign | 0x00800000;
   case 8: return sign | 0x7f800000;                                /* infinite */
   case 9: return sign | 0x3f7fffff;                                /* just less than 1: with the smallest, a product that rounds up to it */
   default: return v;
   }
}

static u flags(void) { u v; __asm__ volatile("vmrs %0, fpscr" : "=r"(v)); return v; }
static void set_flags(u v) { __asm__ volatile("vmsr fpscr, %0" : : "r"(v)); }

#define TRY(name, code) \
   seed = 2463534242u; hash = 2166136261u; \
   for (int i = 0; i < 40000; i++) { \
      u a[4], b[4], c[4], r[4]; int odd = i & 3; \
      if (!(i & 15)) set_flags(0); \
      if ((i & 255) == 37) set_flags(3u << 22); \
      for (int j = 0; j < 4; j++) { a[j] = number(odd); b[j] = number(odd); c[j] = number(odd); } \
      if ((i & 31) == 9) for (int j = 0; j < 4; j++) b[j] = a[j] ^ 0x80000000u; \
      if ((i & 31) == 11) for (int j = 0; j < 4; j++) b[j] = a[j]; \
      float32x4_t x = vld1q_f32((float *)a), y = vld1q_f32((float *)b), z = vld1q_f32((float *)c); \
      __asm__ volatile(code : "+w"(x), "+w"(z), "+x"(y)); \
      vst1q_f32((float *)r, x); \
      for (int j = 0; j < 4; j++) add(r[j]); \
      add(flags()); \
   } \
   set_flags(0); print(name, hash);

/* Into Thumb code with an if-then block, and back: the state of the processor changes at every jump */
__attribute__((noinline)) static u thumb_and_back(u number)
{
   register u v __asm__("r0") = number, to __asm__("r1");
   __asm__ volatile(".syntax unified\n adr %1, 1f\n orr %1, %1, #1\n blx %1\n b 2f\n .balign 4\n .thumb\n1: cmp %0, #0\n itte mi\n rsbmi %0, %0, #0\n"
                    " addmi %0, %0, #7\n eorpl %0, %0, #5\n bx lr\n .balign 4\n .arm\n2:" : "+r"(v), "=&r"(to) : : "lr", "cc");
   return v;
}

void check(void)
{
   TRY("add", "vadd.f32 %q0, %q0, %q2")
   TRY("sub", "vsub.f32 %q0, %q0, %q2")
   TRY("mul", "vmul.f32 %q0, %q0, %q2")
   TRY("max", "vmax.f32 %q0, %q0, %q2")
   TRY("min", "vmin.f32 %q0, %q0, %q2")
   TRY("mla", "vmla.f32 %q0, %q1, %q2")
   TRY("mls", "vmls.f32 %q0, %q1, %q2")
   TRY("mul by one", "vmul.f32 %q0, %q1, %e2[1]")
   TRY("add half", "vadd.f32 %e0, %e0, %e2")
   TRY("sub half", "vsub.f32 %f0, %e0, %f2")
   TRY("mul half", "vmul.f32 %f0, %f0, %e2")
   TRY("max half", "vmax.f32 %e0, %f0, %e2")
   TRY("min half", "vmin.f32 %e0, %e0, %f2")
   TRY("add in place", "vadd.f32 %q2, %q0, %q2\n vmov %q0, %q2\n vsub.f32 %q2, %q2, %q1")
   TRY("one by one", "vadd.f32 %q0, %q0, %q2\n vmul.f32 %e0, %e0, %e1\n vabd.f32 %f0, %e0, %e2")
   hash = 0;
   for (u i = 0; i < 64; i++) {
      u v = i << 26 | 0x10, r;
      __asm__ volatile("msr cpsr_f, %1\n mrs %0, cpsr" : "=r"(r) : "r"(v) : "cc"); add(r & 0xf8000000u);
      __asm__ volatile("msr cpsr_f, %1\n mov %0, #0\n addeq %0, #1\n addcs %0, #2\n addmi %0, #4\n addvs %0, #8\n addgt %0, #16" : "=&r"(r) : "r"(v) : "cc"); add(r);
   }
   print("flags", hash);
   hash = 0; seed = 1;
   for (int i = 0; i < 2000; i++) add(thumb_and_back(any()));
   print("states", hash);
   sys(1, 0, 0, 0);
}
__asm__(".globl _start\n_start: bic sp, sp, #15\n b check\n");
