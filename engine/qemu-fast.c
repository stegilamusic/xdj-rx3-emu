/* qemu-fast.c - a few of qemu-arm's functions, faster and with the same result, for x86-64. engine/patch-qemu.py puts them inside Ubuntu's
 * qemu-arm-static 8.2.2.
 *
 * With both decks playing, three quarters of the audio thread's time went into qemu itself, not into the firmware, and with the computer busy
 * the music slowed down. The firmware works on stereo samples with NEON, and for each of those instructions qemu calls a function that does one
 * number at a time and asks each one whether it is a special case. Here:
 *  - vadd, vsub, vmul, vmax and vmin on floats do two or four numbers with one instruction of the computer, then look at all of them together. If
 *    there is anything special (infinite, not a number, too small, a rounding not seen before) qemu's own function does the work, from the
 *    beginning: results and flags are always its own, bit by bit. engine/qemu-check.c compares them at every build;
 *  - msr cpsr_f, which only sets the flags of the comparisons, no longer works out again the state of the whole processor;
 *  - the search for the code to go on with, at every return from a function, is all in one place.
 *
 * SSE2 only: every 64-bit PC has it. No data of its own, no calls to anything but the functions below: it has to work from inside another
 * program. The positions in qemu's structures are those of that one binary, read from its code.
 *
 * MIT, like the rest of the project; together with qemu, which is under the GNU GPL version 2, it is under that licence. */
#include <emmintrin.h>
#include <stdint.h>
#pragma GCC visibility push(hidden)

#define FIELD(p, off, type) (*(type volatile *)((char *)(p) + (off)))
#define likely(x) __builtin_expect(!!(x), 1)

/* ---- floats: (result, first, second, float_status, description of the vector) */
typedef void binary(void *, const void *, const void *, void *, uint32_t);
extern binary qemu_add, qemu_sub, qemu_mul, qemu_max, qemu_min;     /* the originals */

#define SMALLEST _mm_set1_ps(1.17549435e-38f)                       /* normal numbers, from here... */
#define LARGEST _mm_set1_ps(3.40282347e+38f)                        /* ...to here */
#define PLAIN(desc) (((desc) & 0x3fe) == 0x200)                     /* one register of 8 bytes, or of 16: bit 0 */

static inline __m128 size(__m128 x) { return _mm_and_ps(x, _mm_castsi128_ps(_mm_set1_epi32(0x7fffffff))); }
static inline __m128 zero(__m128 x) { return _mm_cmpeq_ps(x, _mm_setzero_ps()); }
static inline int all(__m128 x) { return _mm_movemask_ps(x) == 15; }

/* Eight bytes are read twice, so that the two halves say the same */
static inline __m128 load(const void *p, uint32_t desc)
{
   if (desc & 1) return _mm_loadu_ps(p);
   __m128i x = _mm_loadl_epi64(p);
   return _mm_castsi128_ps(_mm_unpacklo_epi64(x, x));
}

static inline void store(void *p, __m128 x, uint32_t desc)
{
   if (desc & 1) _mm_storeu_ps(p, x); else _mm_storel_epi64(p, _mm_castps_si128(x));
}

/* The result is good if there are only normal numbers... A result of SMALLEST may come from rounding a smaller one, which ARM would have made
 * zero: not good. minps gives its second operand when one is not a number: the result, which is not one either. */
static inline __m128 fits(__m128 r) { return _mm_cmple_ps(size(r), LARGEST); }
static inline int good(__m128 a, __m128 b, __m128 r)
{
   return all(_mm_and_ps(_mm_cmpgt_ps(_mm_min_ps(_mm_min_ps(size(a), size(b)), size(r)), SMALLEST), fits(r)));
}

/* ...or zeros too, with an exact result: silence. In a product, `factor` tells which of its zeros come from a zero */
static __attribute__((noinline)) int good_with_zeros(__m128 a, __m128 b, __m128 r, __m128 factor)
{
   __m128 inputs = _mm_and_ps(_mm_or_ps(zero(a), _mm_cmpge_ps(size(a), SMALLEST)), _mm_or_ps(zero(b), _mm_cmpge_ps(size(b), SMALLEST)));
   return all(_mm_and_ps(inputs, _mm_or_ps(_mm_and_ps(zero(r), factor), _mm_and_ps(_mm_cmpgt_ps(size(r), SMALLEST), fits(r)))));
}

/* float_status: the "inexact" flag, bit 4, must be there already, or it would have to be found out; the rounding, byte 2, to the nearest */
#define ARITHMETIC(name, original, op, factor) \
   void name(void *d, const void *n, const void *m, void *status, uint32_t desc) \
   { \
      if (likely((FIELD(status, 0, uint16_t) & 0x10) && !FIELD(status, 2, uint8_t) && PLAIN(desc))) { \
         __m128 a = load(n, desc), b = load(m, desc), r = op(a, b); \
         if (likely(good(a, b, r)) || good_with_zeros(a, b, r, factor)) { store(d, r, desc); return; } \
      } \
      original(d, n, m, status, desc); \
   }
ARITHMETIC(fast_add, qemu_add, _mm_add_ps, zero(r))
ARITHMETIC(fast_sub, qemu_sub, _mm_sub_ps, zero(r))
ARITHMETIC(fast_mul, qemu_mul, _mm_mul_ps, _mm_or_ps(zero(a), zero(b)))

/* The larger or the smaller: normal numbers and zeros, but not +0 with -0, for which the computer does not answer as ARM does */
static __attribute__((noinline)) int comparable(__m128 a, __m128 b)
{
   __m128 fine = _mm_and_ps(_mm_cmple_ps(size(a), LARGEST), _mm_cmple_ps(size(b), LARGEST));
   __m128 same = _mm_castsi128_ps(_mm_cmpeq_epi32(_mm_castps_si128(a), _mm_castps_si128(b)));
   fine = _mm_and_ps(fine, _mm_and_ps(_mm_or_ps(zero(a), _mm_cmpge_ps(size(a), SMALLEST)), _mm_or_ps(zero(b), _mm_cmpge_ps(size(b), SMALLEST))));
   return all(_mm_and_ps(fine, _mm_or_ps(_mm_cmpneq_ps(a, b), same)));
}
#define CHOICE(name, original, op) \
   void name(void *d, const void *n, const void *m, void *status, uint32_t desc) \
   { \
      if (likely(PLAIN(desc))) { \
         __m128 a = load(n, desc), b = load(m, desc); \
         if (likely(comparable(a, b))) { store(d, op(a, b), desc); return; } \
      } \
      original(d, n, m, status, desc); \
   }
CHOICE(fast_max, qemu_max, _mm_max_ps)
CHOICE(fast_min, qemu_min, _mm_min_ps)

/* ---- the processor: `env` is CPUARMState, what is before it is the rest of ArmCPU */
extern void qemu_cpsr_write(void *, uint32_t, uint32_t);
void fast_cpsr_write(void *env, uint32_t value, uint32_t mask)
{
   if (mask >> 28 != 15 || (mask & 0x07ffffff)) { qemu_cpsr_write(env, value, mask); return; }
   FIELD(env, 0x208, uint32_t) = value >> 29 & 1;                   /* C */
   FIELD(env, 0x20c, uint32_t) = value << 3 & 0x80000000u;          /* V */
   FIELD(env, 0x210, uint32_t) = value;                             /* N, in bit 31 */
   FIELD(env, 0x214, uint32_t) = ~value & 0x40000000;               /* Z, when this is zero */
   if (mask & 0x08000000) FIELD(env, 0x218, uint32_t) = value >> 27 & 1;   /* Q */
}

/* The translated code for where the program is now: from the table of the last ones used, or from the original function. A block is the right one
 * if the address and the state of the processor it was translated for are the present ones; `state` holds what is not in `flags`. */
struct block { uint64_t pc, state; uint32_t flags, compiled; uint64_t unused; const void *code; };
extern const void *qemu_lookup(void *);
extern volatile uint32_t qemu_loglevel;
extern volatile uint8_t qemu_one_insn;
const void *fast_lookup(void *env)
{
   uint32_t flags = FIELD(env, 0x150, uint32_t), pc = FIELD(env, 0x3c, uint32_t), compiled = FIELD(env, -0x24e8, uint32_t);
   if ((flags & 3) || (FIELD(env, 0x1188, uint64_t) & 0x202)        /* 64 bits, or one step at a time; microcontrollers, XScale */
       || FIELD(env, -0x26d4, uint32_t) || FIELD(env, -0x2568, uint64_t)      /* a debugger; its breakpoints */
       || qemu_one_insn || (qemu_loglevel & 0x2120)) return qemu_lookup(env);
   uint32_t state = (FIELD(env, 0x154, uint32_t) & 0x7fffe0) | (FIELD(env, 0xec0, uint32_t) & 7) | (FIELD(env, 0xec4, uint32_t) & 3) << 3;
   if (FIELD(env, 0xeeb, uint8_t) & 0x40) state |= 0x80;            /* floats turned on */
   state |= (FIELD(env, 0x14d, uint8_t) & 1u) << 23 | FIELD(env, 0x220, uint32_t) << 24;               /* Thumb; if-then */
   char *entry = FIELD(env, -0x27b0 + 0x220, char *) + 16 + ((pc >> 12 ^ pc) & 0xfff) * 16;
   struct block *b = FIELD(entry, 0, struct block *);               /* read before the address next to it: another thread may be writing */
   if (likely(b && (compiled & 0x20000 ? FIELD(entry, 8, uint64_t) : b->pc) == pc && b->state == state && b->flags == flags
              && b->compiled == compiled)) return b->code;
   return qemu_lookup(env);
}
