/* rx3-frame.c - ritmo e fine dei fotogrammi, scritto da noi, linkato in fbshim.so.
 *
 * Il thread grafico del firmware (gui_task) a ogni giro chiede un FBIO_WAITFORVSYNC, disegna per ~2 ms e poi aspetta
 * ~9 ms (16 meno il disegno nell'originale; patch-player.py accorcia, cosi' arriva qui in anticipo). Qui:
 *  - il vsync finto dura quanto serve per avere 60 fotogrammi al secondo esatti (tempo vero, CLOCK_MONOTONIC_RAW): un
 *    ritmo diverso, su uno schermo a 60 Hz ogni tanto un fotogramma andrebbe perso (scatto);
 *  - in /tmp/rx3-frame si contano vsync e righe disegnate: il bridge (bridge/rx3rt.c) capisce quando il fotogramma e'
 *    finito e lo manda intero e subito, senza guardare lo schermo a caso.
 *
 * Compilato -nostdlib come il resto dello shim. */
struct ts { long s, ns; };
extern int clock_gettime(int, struct ts *);
extern int usleep(unsigned);
extern int open(const char *, int, ...);
extern int close(int);
extern int ftruncate(int, long);
extern void *mmap(void *, unsigned, int, int, int, long);
extern char *program_invocation_short_name;
extern int strcmp(const char *, const char *);
extern unsigned long pthread_self(void);

static unsigned spare[16];
volatile unsigned *rx3_frame = spare;      /* [0] sigla "RXF1", [1] vsync, [2] righe */

static long long now_us(void) { struct ts t; clock_gettime(4, &t); return (long long)t.s * 1000000 + t.ns / 1000; }

/* Ogni thread che chiede il vsync ha la sua scadenza: oltre a gui_task ogni tanto lo chiede anche un altro, e con una
 * scadenza sola gli ruberebbe un fotogramma. */
void rx3_vsync(void)
{
   static struct { unsigned long who; long long due; unsigned third; } turn[4];
   unsigned long me = pthread_self(); int i = 0;
   while (i < 3 && turn[i].who && turn[i].who != me) i++;
   turn[i].who = me;
   long long t = now_us(), due = turn[i].due + 16666 + (turn[i].third++ % 3 != 0);       /* 16,667 ms */
   if (due < t - 8000 || due > t + 40000) due = t;
   turn[i].due = due;
   while (due - t > 60) { usleep((unsigned)(due - t)); t = now_us(); }
   rx3_frame[1]++;
}

__attribute__((constructor)) static void rx3_frame_init(void)
{
   if (!program_invocation_short_name || strcmp(program_invocation_short_name, "rbp-pi")) return;
   int f = open("/tmp/rx3-frame", 02 | 0100, 0644);      /* O_RDWR | O_CREAT */
   if (f < 0) return;
   if (!ftruncate(f, 64)) {
      void *m = mmap(0, 64, 3, 1, f, 0);                 /* lettura e scrittura, condiviso */
      if (m != (void *)-1) { rx3_frame = m; rx3_frame[1] = rx3_frame[2] = 0; rx3_frame[0] = 0x31465852u; }
   }
   close(f);
}
