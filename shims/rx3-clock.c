/* rx3-clock.c - software stand-in for the i.MX hardware timer that rbp reads.
 *
 * In the firmware, user_space_rtc_init maps a hardware timer's register, and v2_get_cycles / sched_clock read from it a free-running 32-bit
 * counter at 1e9/333 Hz (~3.003 MHz; sched_clock multiplies it by 333 = ns). Under emulation that register does not exist. This function
 * returns the same counter computed from CLOCK_MONOTONIC; patch-player.py writes it over user_space_rtc_init (0x4234c, 0x88 bytes
 * available) and makes the two reading functions jump to it. Position-independent, without libraries.
 *
 * Returns 64 bits with the high part 0, like the original v2_get_cycles (mov r1,#0). */
unsigned long long rx3_clock(void)
{
   struct { long s, ns; } t;
   register long r0 asm("r0") = 1;          /* CLOCK_MONOTONIC */
   register void *r1 asm("r1") = &t;
   register long r7 asm("r7") = 263;        /* __NR_clock_gettime (ARM EABI) */
   asm volatile("svc 0" : "+r"(r0) : "r"(r1), "r"(r7) : "memory");
   unsigned ticks = (unsigned)t.s * 3003003u + (unsigned)t.ns / 333u;
   return ticks;
}
