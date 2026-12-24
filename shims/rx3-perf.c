/* rx3-perf.c - LD_PRELOAD interposers, linked into fbshim.so.
 *
 * Thread affinity: on the quad i.MX6 the firmware ties its threads to given cores with pthread_setaffinity_np (the audio thread "JuceALSA"
 * and the graphics one "gui_task" both to core 3, many others to core 0). Under qemu-user each guest thread is a host thread, so those ties
 * land on the computer's cores: audio and graphics share a single one (measured: 47% running, 47% queued) and the audio runs at ~75% of real
 * time. Here the requests are accepted and ignored: the host's kernel spreads the threads over all the cores.
 *
 * Built -nostdlib like the rest of the shim: no headers, minimal types. */

int pthread_setaffinity_np(unsigned long thread, unsigned long size, const void *set)
{
   (void)thread; (void)size; (void)set;
   return 0;
}

int sched_setaffinity(int pid, unsigned long size, const void *set)
{
   (void)pid; (void)size; (void)set;
   return 0;
}

/* JUCE's wait: the "MessageLoop" thread waits for messages with select() and a time of {0 s, 2000000 us}. The ARM kernel accepts it (it
 * carries the seconds), qemu-user passes it to pselect6 as it is and the computer's kernel answers EINVAL: the thread never slept and kept
 * a core at 100%. Here the time is normalised. */
extern void *dlsym(void *, const char *);
struct rx3_timeval { long s, us; };
int select(int n, void *r, void *w, void *e, struct rx3_timeval *t)
{
   static int (*real)(int, void *, void *, void *, struct rx3_timeval *);
   if (!real) real = dlsym((void *)-1, "select");
   if (t && t->us >= 1000000) { t->s += (long)((unsigned long)t->us / 1000000u); t->us = (long)((unsigned long)t->us % 1000000u); }
   return real(n, r, w, e, t);
}

/* Debugging with gdb: given RX3_GDB=port, the bridge starts the player with QEMU_GDB=port and qemu-user opens its gdbstub. The variable
 * would stay in the firmware's environment and its child processes (blkid, sh...) would inherit it and stop, waiting for gdb on the same
 * port: it is removed as soon as the shim is loaded. */
extern int unsetenv(const char *name);
__attribute__((constructor)) static void rx3_perf_init(void)
{
   unsetenv("QEMU_GDB");
}
