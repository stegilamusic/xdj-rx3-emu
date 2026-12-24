/* rx3-perf.c - interposer LD_PRELOAD scritti da noi, linkati in fbshim.so.
 *
 * Affinita' dei thread: sull'i.MX6 quad il firmware fissa i thread su core precisi
 * con pthread_setaffinity_np (es. il thread audio "JuceALSA" e la grafica
 * "gui_task" entrambi sul core 3, molti altri sul core 0). Sotto qemu-user ogni
 * thread guest e' un thread dell'host, quindi quei vincoli finiscono sui core del
 * PC: audio e grafica si dividono un solo core (misurato: 47% in esecuzione, 47% in
 * coda) e l'audio va al ~75% del tempo reale. Qui i vincoli vengono accettati e
 * ignorati: il kernel dell'host distribuisce i thread su tutti i core.
 *
 * Compilato -nostdlib come il resto dello shim: niente header, tipi minimi. */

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

/* Attesa di JUCE: il thread "MessageLoop" aspetta i messaggi con select() e un tempo di {0 s, 2000000 us}. Il
 * kernel ARM lo accetta (riporta i secondi), qemu-user lo passa a pselect6 cosi' com'e' e il kernel del PC risponde
 * EINVAL: il thread non dormiva mai e teneva un core del PC al 100%. Qui il tempo viene normalizzato. */
extern void *dlsym(void *, const char *);
struct rx3_timeval { long s, us; };
int select(int n, void *r, void *w, void *e, struct rx3_timeval *t)
{
   static int (*real)(int, void *, void *, void *, struct rx3_timeval *);
   if (!real) real = dlsym((void *)-1, "select");
   if (t && t->us >= 1000000) { t->s += (long)((unsigned long)t->us / 1000000u); t->us = (long)((unsigned long)t->us % 1000000u); }
   return real(n, r, w, e, t);
}

/* Debug con gdb: il bridge, se riceve RX3_GDB=porta, avvia il player con QEMU_GDB=porta e
 * qemu-user apre il suo gdbstub. La variabile resterebbe nell'ambiente del firmware e la
 * erediterebbero i suoi processi figli (blkid, sh...), che si fermerebbero ad aspettare gdb
 * sulla stessa porta: la togliamo appena lo shim viene caricato. */
extern int unsetenv(const char *name);
__attribute__((constructor)) static void rx3_perf_init(void)
{
   unsetenv("QEMU_GDB");
}
