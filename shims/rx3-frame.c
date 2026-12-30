/* rx3-frame.c - pace and end of the frames, linked into fbshim.so.
 *
 * On every turn the firmware's graphics thread (gui_task) asks for an FBIO_WAITFORVSYNC, draws for ~2 ms and then waits ~9 ms (16 minus the
 * drawing in the original; patch-player.py shortens it, so that it gets here early). Here:
 *  - the pretended vsync lasts what it takes to have exactly 60 frames a second (real time, CLOCK_MONOTONIC_RAW): with another pace, on a
 *    60 Hz screen a frame would be lost now and then (a jerk);
 *  - /tmp/rx3-frame counts vsyncs and rows drawn: the bridge (bridge/rx3rt.c) knows when the frame is finished and sends it whole and at
 *    once, instead of looking at the screen at random.
 *
 * Built -nostdlib like the rest of the shim. */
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
volatile unsigned *rx3_frame = spare;      /* [0] "RXF1", [1] vsyncs, [2] rows */

static long long now_us(void) { struct ts t; clock_gettime(4, &t); return (long long)t.s * 1000000 + t.ns / 1000; }

/* Each thread that asks for the vsync has its own deadline: now and then another one asks besides gui_task, and with a single deadline it
 * would steal a frame from it. */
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
   if (!program_invocation_short_name || strncmp(program_invocation_short_name, "rbp", 3)) return;
   int f = open("/tmp/rx3-frame", 02 | 0100, 0644);      /* O_RDWR | O_CREAT */
   if (f < 0) return;
   if (!ftruncate(f, 64)) {
      void *m = mmap(0, 64, 3, 1, f, 0);                 /* read and write, shared */
      if (m != (void *)-1) { rx3_frame = m; rx3_frame[1] = rx3_frame[2] = 0; rx3_frame[0] = 0x31465852u; }
   }
   close(f);
}
