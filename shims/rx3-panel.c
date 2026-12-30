/* rx3-panel.c - the console's front panel. Part of rx3shim.so (LD_PRELOAD); works on firmware 1.20 only (rx3-fw120.h).
 *
 * On the real unit two small processors read the buttons and drive the lamps, over SPI. Here the bridge takes their place:
 *   /dev/rx3-control   bridge -> player: 24-byte records, `struct record`. Keys go into the queue the processors feed.
 *   /tmp/rx3-leds      player -> bridge: the state of every lamp and the level meters, rewritten when something changes.
 *   /tmp/rx3-art1.jpg  player -> bridge: the picture in the middle of each jog (rx3-art2.jpg for deck 2), empty = none.
 *   /tmp/rx3-query.txt player -> bridge: a few settings and engine values, on request.
 *
 * Built with -nostdlib, see rx3-dev.c. */
#include <fcntl.h>
#include <string.h>
#include "rx3-fw120.h"

extern int close(int), usleep(unsigned), rename(const char *, const char *), dprintf(int, const char *, ...);
extern long read(int, void *, unsigned), write(int, const void *, unsigned), pwrite(int, const void *, unsigned, long);
extern int pthread_create(unsigned long *, const void *, void *(*)(void *), void *);
extern char *program_invocation_short_name;

#define MS 1000
typedef unsigned char u8;
typedef unsigned short u16;

static void say(const char *text) { dprintf(2, "rx3 panel: %s\n", text); }

/* ------------------------------------------------------------------------------------------------ lamps
 * Every 20 ms the firmware rebuilds the table of its lamps, for processors that never answer. Its LedManager hangs from an object
 * on the heap that nothing global points to, so it is looked for once, in the process's own memory map. */
struct led { u8 head[8]; u8 follow_id; u8 _a[3]; u8 follow_ch; u8 _b[3]; u8 state; u8 _c[3]; u8 dim; u8 _d[7]; unsigned period; u8 _e[8]; u8 r, g, b, _f; };
struct led_table { unsigned head; u16 used, _a; const struct led *leds; u16 ids, decks; const u16 *index; };   /* index: 0 = off, else lamp + 1 */
typedef char led_is_44_bytes[sizeof(struct led) == 44 ? 1 : -1];
enum { FOLLOW = 3 };

static struct { unsigned from, to; int heap; } areas[1024];
static int area_count;

static unsigned hex(const char **p)
{
   unsigned v = 0;
   for (;; (*p)++) {
      unsigned c = (u8)**p, d = c - '0' < 10 ? c - '0' : (c | 32) - 'a' < 6 ? (c | 32) - 'a' + 10 : 16;
      if (d > 15) return v;
      v = v << 4 | d;
   }
}

/* "00008000-0050a000 r-xp ..." for each area. The chroot's /proc is a stand-in, but qemu answers this path itself, with the addresses as
 * the player sees them; the real file has the computer's, which are others when the emulator runs without root. */
static void read_areas(void)
{
   static char text[128 << 10];
   int f = open("/proc/self/maps", O_RDONLY), n = 0;
   area_count = 0;
   if (f < 0) return;
   for (long got; n < (int)sizeof text - 1 && (got = read(f, text + n, sizeof text - 1 - n)) > 0; ) n += got;
   close(f);
   text[n] = 0;
   for (const char *p = text; *p && area_count < 1024; ) {
      unsigned from = hex(&p), to = *p == '-' ? (p++, hex(&p)) : 0;
      if (*p == ' ' && p[1] == 'r') {
         areas[area_count].from = from; areas[area_count].to = to;
         areas[area_count++].heap = p[2] == 'w' && p[4] == 'p' && to - from <= 256u << 20;
      }
      while (*p && *p++ != '\n') ;
   }
}

static int readable(const void *at, unsigned size)
{
   unsigned a = (unsigned)at;
   for (int i = 0; i < area_count; i++) if (a >= areas[i].from && a < areas[i].to) return areas[i].to - a >= size;
   return 0;
}

static const struct led_table *find_lamps(void)
{
   read_areas();
   for (int i = 0; i < area_count; i++) {
      if (!areas[i].heap) continue;
      for (const unsigned *w = (const unsigned *)areas[i].from, *end = (const unsigned *)areas[i].to; w + 23 <= end; w++) {
         if (w[0] != FW_PANEL_VTABLE) continue;
         const unsigned *manager = (const unsigned *)w[22];
         if ((unsigned)manager & 3 || !readable(manager, 48 + sizeof(struct led_table)) || manager[0] != FW_LEDS_VTABLE) continue;
         const struct led_table *t = (const struct led_table *)(manager + 12);
         if (t->ids && t->ids <= 256 && t->decks && t->decks <= 4 && readable(t->leds, sizeof(struct led)) && readable(t->index, t->ids * t->decks * 2))
            return t;
      }
   }
   return 0;
}

/* What the bridge reads: a counter, the lamps by id and deck, the meters (channel 1, channel 2, master left, master right). */
enum { IDS = 64, NO_LEVEL = 0x80000000u };
struct lamp { u8 on, state, dim, r, g, b, lo, hi; };                       /* lo, hi: blink half period in ms, or the lamp to follow */
struct board { char magic[4]; unsigned count; unsigned ids, spare; struct lamp lamps[IDS][2]; long levels[4]; };

static void read_lamps(const struct led_table *t, struct lamp out[IDS][2])
{
   memset(out, 0, sizeof(struct lamp) * IDS * 2);
   for (unsigned id = 0; id < IDS && id < t->ids; id++)
      for (unsigned deck = 0; deck < 2 && deck < t->decks; deck++) {
         unsigned n = t->index[id * t->decks + deck];
         if (!n) continue;
         const struct led *l = &t->leds[n - 1];
         struct lamp *o = &out[id][deck];
         *o = (struct lamp){ 1, l->state, l->dim, l->r, l->g, l->b, l->period & 255, l->period >> 8 & 255 };
         if (l->state == FOLLOW) { o->lo = l->follow_id; o->hi = l->follow_ch; }
      }
}

static void read_levels(long level[4])
{
   memset(level, 0, 4 * sizeof *level);
   if (!fw_engine) return;
   level[0] = fw_input_level(0, 0);
   level[1] = fw_input_level(0, 1);
   level[2] = level[3] = (long)NO_LEVEL;
   fw_master_levels(0, &level[2], &level[3]);
}

/* ------------------------------------------------------------------------------------------------ jog pictures
 * The picture in the middle of each jog is a small LCD. For every loaded track the firmware cuts its artwork, a JPEG, into 64-byte
 * SPI packets. The first has the number of packets at +4, the size at +6 (24 bits) and 55 bytes of picture; the others 58, at +6. */
static void save_picture(int deck, const u8 *packet, unsigned size)
{
   char part[] = "/tmp/rx3-art1.tmp", whole[] = "/tmp/rx3-art1.jpg";
   part[12] = whole[12] = '1' + deck;
   int f = open(part, O_WRONLY | O_CREAT | O_TRUNC, 0644);
   if (f < 0) return;
   for (unsigned skip = 9; size; packet += 64, skip = 6) {
      unsigned n = 64 - skip;
      if (n > size) n = size;
      write(f, packet + skip, n);
      size -= n;
   }
   close(f);
   rename(part, whole);
}

static void watch_pictures(void)
{
   static unsigned shown[2] = { ~0u, ~0u }, before[2];
   for (int deck = 0; deck < 2; deck++) {
      const u8 *b = (const u8 *)(FW_ART + deck * FW_ART_BYTES);
      unsigned size = 0, sum = 0;
      if (fw_track_loading(deck)) continue;
      if (fw_track_loaded(deck) & 255) {
         unsigned packets = b[4] | b[5] << 8;
         size = b[6] | b[7] << 8 | (unsigned)b[8] << 16;
         if (packets * 64 > FW_ART_BYTES || size < 4 || size > packets * 58 || b[9] != 0xff || b[10] != 0xd8) size = 0;    /* not a JPEG */
         for (unsigned i = 0; size && i < packets; i++) {
            const unsigned *w = (const unsigned *)(b + i * 64);
            sum = sum * 31 + w[2] + w[7] + w[15];
         }
      }
      sum = size ? (sum ^ size) | 1 : 0;
      if (sum == before[deck] && sum != shown[deck]) { save_picture(deck, b, size); shown[deck] = sum; }   /* the same twice: complete */
      before[deck] = sum;
   }
}

/* ------------------------------------------------------------------------------------------------ waveform colour
 * SHORTCUT > WAVEFORM COLOR belongs to each stick, and one that never chose starts BLUE. The bridge can ask for another start: it
 * is set once, a moment after the stick's settings become valid, with the call the SHORTCUT screen makes. */
static volatile int wave_wanted, wave_restart;

static void watch_wave(void)
{
   static u8 rounds[5];
   if (wave_restart) { wave_restart = 0; memset(rounds, 0, sizeof rounds); }
   for (int medium = 2; medium <= 4; medium++) {
      if (fw_wave_valid(0, medium) != 1) { rounds[medium] = 0; continue; }
      if (rounds[medium] == 8 || ++rounds[medium] < 8) continue;
      if (wave_wanted && fw_get_wave(0, medium) != wave_wanted) fw_set_wave(0, medium, wave_wanted, 0);
   }
}

/* ------------------------------------------------------------------------------------------------ from the player to the bridge */
static void *report(void *unused)
{
   static struct board now, again, last;
   const struct led_table *table = 0;
   (void)unused;
   for (int i = 0; !table; i++) {
      usleep(2000 * MS);
      table = find_lamps();
      if (!table && i == 30) { say("the lamp table was not found: no lamps, meters or jog pictures"); return 0; }
   }
   int f = open("/tmp/rx3-leds", O_WRONLY | O_CREAT | O_TRUNC, 0644);
   if (f < 0) return 0;
   memcpy(now.magic, "RXL1", 4);
   now.ids = IDS;
   for (unsigned turn = 0; ; turn++) {
      usleep(5 * MS);
      if (turn % 8 == 0) watch_pictures();
      if (turn % 8 == 4) watch_wave();
      read_lamps(table, now.lamps);
      usleep(3 * MS / 2);
      read_lamps(table, again.lamps);
      if (memcmp(now.lamps, again.lamps, sizeof now.lamps)) continue;       /* caught while the firmware was refilling the table */
      if (turn % 4 == 0) read_levels(now.levels);
      if (!memcmp(now.lamps, last.lamps, sizeof now.lamps) && !memcmp(now.levels, last.levels, sizeof now.levels)) continue;
      now.count++;
      pwrite(f, &now, sizeof now, 0);
      last = now;
   }
}

static void answer_query(void)
{
   int f = open("/tmp/rx3-query.txt", O_WRONLY | O_CREAT | O_TRUNC, 0644);
   if (f < 0) return;
   for (int i = 0; fw_engine && i < 2; i++)
      dprintf(f, "deck%d playing=%d tempo=%.3f looping=%d input%d route=%d fader=%.3f\n", i + 1, fw_is_playing(fw_engine, i),
              (double)fw_tempo(fw_engine, i), fw_is_looping(fw_engine, i) & 255, i + 1, fw_get_route(fw_engine, i), (double)fw_get_fader(fw_engine, i));
   dprintf(f, "hotcuecolor=%d\n", fw_get_cue_color());
   close(f);
}

/* ------------------------------------------------------------------------------------------------ from the bridge to the player */
struct record { int key, op, channel, value; float analog; int extra; };
enum { PRESS = 0, RELEASE = 2, ANALOG = 4, ASK = 0xffff, CUE_COLOR = 0xfffd, QUANTIZE = 0xfffc, WAVE = 0xfffb };

/* A setting of the emulator rather than a key of the console. */
static int own_command(const struct record *c)
{
   switch (c->key) {
   case ASK: answer_query(); return 1;
   case CUE_COLOR: fw_set_cue_color(c->value != 0); return 1;
   case QUANTIZE: fw_set_quantize(0, c->value != 0); fw_set_quantize(1, c->value != 0); return 1;
   case WAVE: wave_wanted = c->value == 1 || c->value == 3 || c->value == 4 ? c->value : 0; wave_restart = 1; return 1;
   }
   return 0;
}

/* The selectors above the channels (INPUT SELECT, CROSS FADER ASSIGN) are read by the panel processors: put them where a DJ has them. */
static void *selectors(void *unused)
{
   (void)unused;
   while (!fw_engine) usleep(1000 * MS);
   fw_set_xf_assign(0, 0, 1);
   fw_set_xf_assign(0, 1, 2);
   usleep(5000 * MS);
   fw_set_route(0, 0, 0);
   fw_set_route(0, 1, 1);
   say("deck 1 on channel 1, deck 2 on channel 2");
   return 0;
}

static void *listen(void *unused)
{
   /* Until the bridge sends the real positions: trims, EQ and filter centred, faders up, headphones low */
   static const struct { u16 key; u8 channels; float at; } rest[] = {
      { 0x5019, 2, .5f }, { 0x501a, 2, .5f }, { 0x501b, 2, .5f }, { 0x501c, 2, .5f }, { 0x509d, 2, .5f }, { 0x501e, 2, 1.f },
      { 0x6017, 0, .5f }, { 0x4403, 0, .6f }, { 0x4406, 0, .5f }, { 0x4405, 0, 0.f },
   };
   unsigned long id;
   (void)unused;
   usleep(3000 * MS);
   int f = open("/dev/rx3-control", O_RDWR);
   if (f < 0) { say("no /dev/rx3-control: the keys will not work"); return 0; }
   void *keys = 0;
   for (; !keys; usleep(100 * MS)) if (fw_root) keys = *(void *volatile *)((char *)fw_root + 0x64);
   fw_open_input(keys, 3);
   for (unsigned i = 0; i < sizeof rest / sizeof *rest; i++)
      for (int ch = rest[i].channels ? 1 : 0; ch <= rest[i].channels; ch++) fw_send_key(keys, rest[i].key, ANALOG, ch, 0, rest[i].at, 0);
   fw_send_key(keys, 0x5020, PRESS, 1, 0, 0, 0);               /* headphone CUE of channel 1 */
   fw_send_key(keys, 0x5020, RELEASE, 1, 0, 0, 0);
   pthread_create(&id, 0, selectors, 0);
   pthread_create(&id, 0, report, 0);
   say("ready");
   struct record c;
   for (unsigned have = 0; ; ) {
      long n = read(f, (char *)&c + have, sizeof c - have);
      if (n <= 0) { usleep(100 * MS); continue; }
      if ((have += n) < sizeof c) continue;
      have = 0;
      if (own_command(&c) || c.key & ~0xffff || c.op & ~15 || c.channel < 0 || c.channel > 2) continue;
      fw_send_key(keys, c.key, c.op, c.channel, c.value, c.analog, c.extra);
   }
}

__attribute__((constructor)) static void start(void)
{
   unsigned long id;
   if (program_invocation_short_name && !strncmp(program_invocation_short_name, "rbp", 3)) pthread_create(&id, 0, listen, 0);
}
