/* rx3-pcm.c - the mixer's sound card. Part of rx3shim.so (LD_PRELOAD).
 *
 * There is no card. The firmware's two outputs, master and headphones, open two ALSA "null" devices (rx3out and rx3cue in the
 * chroot's asound.conf), so all the negotiation goes through the firmware's own alsa-lib; the samples never reach them. Each
 * write goes to wsl_capture() instead (third_party/nanocodium/wsl-shim.c), which hands it to the bridge and keeps the audio
 * thread at real time. The inputs are silent.
 *
 * Built with -nostdlib, see rx3-dev.c. */
#include <string.h>

#define NEXT ((void *)-1)
#define ABI "ALSA_0.9.0rc4"        /* the *_near and get_* calls exist twice in alsa-lib; this is the current pair */
#define REAL(name, type, args) static type (*real) args; if (!real) real = dlsym(NEXT, #name)
#define REAL_ABI(name, type, args) static type (*real) args; if (!real) real = dlvsym(NEXT, #name, ABI)
extern void *dlsym(void *, const char *);
extern void *dlvsym(void *, const char *, const char *);
extern void wsl_capture(const char *target, const void *buf, unsigned long frames, unsigned channels, int format, unsigned rate);

enum { PLAYBACK = 0, INTERLEAVED = 3, PLANAR = 4, S16 = 2, NO_DEVICE = -19 };

static struct output { void *pcm; const char *target; int format; unsigned channels, rate; } outputs[4];

static struct output *find(const void *pcm)
{
   for (int i = 0; pcm && i < 4; i++) if (outputs[i].pcm == pcm) return &outputs[i];
   return 0;
}

int snd_pcm_open(void **pcm, const char *name, int stream, int mode)
{
   REAL(snd_pcm_open, int, (void **, const char *, int, int));
   /* "...,0" is the master, "...,1" the headphones */
   unsigned n = strlen(name);
   const char *target = 0;
   if (stream == PLAYBACK && n) target = name[n - 1] == '0' ? "rx3out" : name[n - 1] == '1' ? "rx3cue" : 0;
   int r = real(pcm, target ? target : "null", stream, mode);
   if (r >= 0 && target)
      for (int i = 0; i < 4; i++)
         if (!outputs[i].pcm) { outputs[i] = (struct output){ *pcm, target, S16, 2, 44100 }; break; }
   return r;
}

int snd_pcm_close(void *pcm)
{
   REAL(snd_pcm_close, int, (void *));
   struct output *o = find(pcm);
   if (o) o->pcm = 0;
   return real(pcm);
}

int snd_pcm_hw_params_set_access(void *pcm, void *p, int access)
{
   REAL(snd_pcm_hw_params_set_access, int, (void *, void *, int));
   return real(pcm, p, access == PLANAR ? INTERLEAVED : access);
}

int snd_pcm_hw_params_set_format(void *pcm, void *p, int format)
{
   REAL(snd_pcm_hw_params_set_format, int, (void *, void *, int));
   int r = real(pcm, p, format);
   struct output *o = find(pcm);
   if (r >= 0 && o) o->format = format;
   return r;
}

int snd_pcm_hw_params_set_channels(void *pcm, void *p, unsigned channels)
{
   REAL(snd_pcm_hw_params_set_channels, int, (void *, void *, unsigned));
   if (!channels) channels = 2;                     /* what the firmware makes of a card that is not there */
   int r = real(pcm, p, channels);
   struct output *o = find(pcm);
   if (r >= 0 && o) o->channels = channels;
   return r;
}

int snd_pcm_hw_params_get_channels_max(const void *p, unsigned *channels)
{
   REAL_ABI(snd_pcm_hw_params_get_channels_max, int, (const void *, unsigned *));
   int r = real(p, channels);
   if (r >= 0 && *channels > 2) *channels = 2;      /* a null device takes any number, the console's card is stereo */
   return r;
}

int snd_pcm_hw_params_set_rate_near(void *pcm, void *p, unsigned *rate, int *dir)
{
   REAL_ABI(snd_pcm_hw_params_set_rate_near, int, (void *, void *, unsigned *, int *));
   int r = real(pcm, p, rate, dir);
   struct output *o = find(pcm);
   if (r >= 0 && o && rate) o->rate = *rate;
   return r;
}

long snd_pcm_writei(void *pcm, const void *buf, unsigned long frames)
{
   struct output *o = find(pcm);
   if (o) { wsl_capture(o->target, buf, frames, o->channels, o->format, o->rate); return (long)frames; }
   REAL(snd_pcm_writei, long, (void *, const void *, unsigned long));
   return real(pcm, buf, frames);
}

/* The card's control device: absent. The firmware goes on without its hardware volume. */
int snd_ctl_open(void **ctl, const char *name, int mode)
{
   (void)name; (void)mode;
   if (ctl) *ctl = 0;
   return NO_DEVICE;
}
