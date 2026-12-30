/* rx3-guest.c - for the player started by the program of a USB drive (bridge/autoexec.py). Part of rx3shim.so (LD_PRELOAD).
 *
 * The bridge starts /root/pdj/rbp-pi, which engine/patch-player.py has already adapted to the emulator. A mod starts the console's own
 * /root/pdj/rbp instead, after changing some of its instructions: here the same adaptations are written into its memory, before it runs.
 * They come from /root/pdj/rbp-pi.words, triples of 32 bits: address, original word, new word. A word that the mod has changed is the mod's.
 *
 * Its output goes to the descriptor RX3_LOG_FD, open in whoever started it: the script on the drive sends it elsewhere. */
#include <fcntl.h>
#include <string.h>

extern int close(int), dup2(int, int), atoi(const char *), unsetenv(const char *), mprotect(void *, unsigned, int), dprintf(int, const char *, ...);
extern long read(int, void *, unsigned);
extern char *getenv(const char *), *program_invocation_short_name;

__attribute__((constructor)) static void rx3_guest_init(void)
{
   if (!program_invocation_short_name || strcmp(program_invocation_short_name, "rbp")) return;
   const char *log = getenv("RX3_LOG_FD");
   int fd = log ? atoi(log) : 0;
   if (fd > 2) { dup2(fd, 1); dup2(fd, 2); close(fd); }
   unsetenv("RX3_LOG_FD");                                     /* not for the programs that the player starts */

   unsigned w[3], done = 0, left = 0;
   int f = open("/root/pdj/rbp-pi.words", O_RDONLY);
   if (f < 0) { dprintf(2, "rx3 guest: no rbp-pi.words\n"); return; }
   while (read(f, w, sizeof w) == sizeof w) {
      unsigned *at = (unsigned *)w[0];
      void *page = (void *)(w[0] & ~4095u);
      if (mprotect(page, 4096, 7)) { left++; continue; }       /* read, write, execute; the change stays in this process */
      if (*at == w[1]) { *at = w[2]; done++; } else if (*at != w[2]) left++;
      mprotect(page, 4096, 5);
   }
   close(f);
   dprintf(2, "rx3 guest: %u words adapted, %u left as they are\n", done, left);
}
