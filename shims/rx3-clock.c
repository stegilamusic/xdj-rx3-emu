/* rx3-clock.c - sostituto software del timer hardware i.MX letto da rbp.
 *
 * Nel firmware, user_space_rtc_init mappa il registro di un timer hardware e
 * v2_get_cycles / sched_clock leggono da li' un contatore libero a 32 bit che
 * avanza a 1e9/333 Hz (~3.003 MHz; sched_clock lo moltiplica per 333 = ns).
 * In emulazione quel registro non esiste. Questa funzione restituisce lo stesso
 * contatore calcolato da CLOCK_MONOTONIC; patch-player.py la scrive al posto di
 * user_space_rtc_init (0x4234c, 0x88 byte disponibili) e ci fa saltare le due
 * funzioni di lettura. Scritta da zero (equivalente funzionale del pi-clock di
 * Rx3-flx4), compilata come codice position-independent senza librerie.
 *
 * Ritorno a 64 bit con parte alta 0, come v2_get_cycles originale (mov r1,#0). */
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
