/* rx3-sound.cpp - il suono dell'emulatore direttamente sulla scheda audio di Windows, con il minimo ritardo possibile.
 *
 * Il browser aggiunge 30-40 ms che da dentro la pagina non si possono togliere. Questo programma riceve gli stessi campioni
 * della pagina (WebSocket /ws/audio del bridge) e li suona da solo. Lo avvia lab.ps1 live; si ferma con l'emulatore.
 * Due modi, scelti dalla console (Impostazioni):
 *   diretto    la scheda e' tutta dell'emulatore: driver ASIO del costruttore se c'e' (pochi ms), se no WASAPI esclusivo.
 *              Finche' suona cosi' le altre app non si sentono.
 *   condiviso  insieme alle altre app, con il periodo piu' corto che il motore audio di Windows concede.
 * Tre thread: i comandi (WebSocket /ws/sound: righe "on=1 src=master vol=0.64 mode=direct"; indietro lo stato), i campioni
 * (un solo scrittore dell'anello) e la scheda (un solo lettore). La scorta si regola da sola come in bridge/audio-worklet.js:
 * si guarda il punto piu' basso a cui scende e si tiene quello a `margin`, cambiando la velocita' di pochissimo (max 0,4%).
 * I campioni in ritardo si coprono continuando la musica (vedi Reader); il margine sale solo se succede piu' di 12 volte al minuto.
 *
 * Uso: rx3-sound.exe [--port 4480] [--parent PID] [--no-asio]    il codice per il bridge sta nella variabile RX3_PC_TOKEN
 *      rx3-sound.exe --list                          dice che uscita userebbe, senza suonare
 * Compilato da scripts/build-sound.ps1 (g++ di MinGW, nessuna libreria esterna).
 */
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#define _USE_MATH_DEFINES
#include <winsock2.h>
#include <ws2tcpip.h>
#include <windows.h>
#include <initguid.h>
#include <objbase.h>
#include <mmdeviceapi.h>
#include <audioclient.h>
#include <avrt.h>
#include <functiondiscoverykeys_devpkey.h>
#include <ksmedia.h>
#include <algorithm>
#include <atomic>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <mutex>
#include <string>
#include <thread>

static int port_ = 4480;
static std::string token_;
static std::atomic<bool> quit_{false};
static bool useAsio_ = true;

// ------------------------------------------------------------------------------------------------ cosa vuole la console
struct Want { bool on = false, direct = true, cue = false; };
static std::mutex wantLock; static Want want_; static std::atomic<float> volume_{0.f};
static Want want() { std::lock_guard<std::mutex> g(wantLock); return want_; }

// ------------------------------------------------------------------------------------------------ stato da raccontare
static std::mutex infoLock; static std::string kind_, device_, error_;
static std::atomic<int> gaps_{0}, patched_{0}; static std::atomic<float> devDelay_{0.f}, ringDelay_{0.f};
static void tell(const std::string &kind, const std::string &device, const std::string &err) { std::lock_guard<std::mutex> g(infoLock); kind_ = kind; device_ = device; error_ = err; }

// ------------------------------------------------------------------------------------------------ anello e lettura
static const int FRAMES = 1 << 15, MASK = FRAMES - 1, TAPS = 16, PHASES = 256, HALF = TAPS / 2, RATE_IN = 44100;
static int16_t ring_[FRAMES][2]; static std::atomic<uint32_t> head_{0};
static double ms(double v) { return v * RATE_IN / 1000; }

/* Il lettore, nel thread della scheda. Quando Windows ha da fare toglie per qualche millisecondo un processore alla macchina
 * virtuale e i campioni arrivano in ritardo (fino a 15 ms), poi tutti insieme. Tenere una scorta per il caso peggiore vorrebbe dire 15 ms di ritardo sempre;
 * si tiene invece una scorta piccola e si coprono i vuoti: si cerca nell'ultimo quarto di secondo il punto che somiglia di piu'
 * agli ultimi 6 ms e si continua da li' (`back` campioni indietro), con una dissolvenza all'andata e una al ritorno. Il tempo
 * intanto scorre (`pos` va avanti), quindi quando i campioni arrivano si riprende al punto giusto, senza ritardo in piu'.
 * Se dopo 15 ms non si e' ancora in pari ma qualcosa e' arrivato, si riprende da quello, con piu' ritardo: quando si apre un
 * programma pesante (visto con Edge) i campioni vanno a singhiozzo per un secondo intero, e ad aspettare il punto giusto si
 * finirebbe in silenzio. Il ritardo in piu' si recupera appena torna la calma. Dopo 25 ms senza niente di nuovo si abbassa, a
 * 70 ms tace: a quel punto non e' un ritardo, si e' fermato il firmware. */
struct Reader {
   static const int FADE = 96, MATCH = 256, OFTEN = 12, EVENTS = 24;
   float fir[PHASES + 1][TAPS]; double step = 1, speed = 0, frac = 0; uint32_t pos = 0; bool on = false;
   double margin = ms(1.6), low = 1e9, left = 0, calm = 0, age = 0, rate = RATE_IN; int jump = 0;
   float gain = 0, vol = 0, volK = 0, lastL = 0, lastR = 0, avg = 0;
   int back = 0, was = 0, fade = 0, fadeLen = 1, loop = 0; double hidden = 0, deep = 0; uint32_t hole = 0; float offL = 0, offR = 0;   // la copertura
   struct { double at, deep; } events[EVENTS]; int nEvents = 0;
   void start(double out) {
      rate = out; step = RATE_IN / out; volK = (float)(1 - std::exp(-1 / (.008 * out)));
      double cut = std::min(1., 1 / step) * .96;
      for (int p = 0; p <= PHASES; p++) {
         double sum = 0, v[TAPS];
         for (int k = 0; k < TAPS; k++) {
            double x = k - HALF + 1 - (double)p / PHASES, a = M_PI * x * cut;
            double w = std::fabs(x) >= HALF ? 0 : .42 + .5 * std::cos(M_PI * x / HALF) + .08 * std::cos(2 * M_PI * x / HALF);
            sum += v[k] = (x == 0 ? 1 : std::sin(a) / a) * w; }
         for (int k = 0; k < TAPS; k++) fir[p][k] = (float)(v[k] / sum);
      }
      pos = head_.load(); stop(); frac = age = 0; lastL = lastR = 0; vol = volume_.load(); margin = ms(1.6); nEvents = 0;
   }
   void stop() { on = false; gain = 0; speed = 0; low = 1e9; jump = 0; back = was = fade = 0; hidden = deep = 0; offL = offR = 0; }
   void tail(float *out, int n) { for (int i = 0; i < n; i++) { lastL *= .97f; lastR *= .97f; out[2 * i] = lastL; out[2 * i + 1] = lastR; } }
   static float mono(uint32_t i) { const int16_t *s = ring_[i & MASK]; return (float)(s[0] + s[1]); }
   // quanto tornare indietro da `p` per trovare la musica piu' simile a quella appena suonata, almeno `least` campioni
   static int alike(uint32_t p, int least) {
      float t[MATCH / 2]; double et = 1; for (int k = 0; k < MATCH / 2; k++) { t[k] = mono(p - MATCH + 2 * k); et += t[k] * t[k]; }
      int best = least; double top = -1e9;
      auto score = [&](int lag, int by) { float c = 0, e = 1; for (int k = 0; k < MATCH / 2; k += by) { float x = mono(p - lag - MATCH + 2 * k); c += x * t[k]; e += x * x; } return c / std::sqrt((double)e * et); };
      for (int lag = least; lag < least + 1100; lag += 3) { double v = score(lag, 2); if (v > top) { top = v; best = lag; } }
      int c = best; top = -1e9; for (int lag = std::max(least, c - 2); lag <= c + 2; lag++) { double v = score(lag, 1); if (v > top) { top = v; best = lag; } }
      return best;
   }
   void turn(int to, int len) { was = back; back = to; fade = fadeLen = std::max(1, len); }        // dissolvenza da un punto di lettura all'altro
   void event(double d) {                   // finito un vuoto: se sono piu' di 12 al minuto la scorta sale quanto basta a evitare i piu' corti
      double now = age / rate; int k = 0; for (int i = 0; i < nEvents; i++) if (now - events[i].at < 60) events[k++] = events[i];
      if (k == EVENTS) { for (int i = 1; i < k; i++) events[i - 1] = events[i]; k--; }
      calm = 0; nEvents = k;
      if (k && now - events[k - 1].at < 1.5) { events[k - 1].at = now; events[k - 1].deep = std::max(events[k - 1].deep, d); return; }      // un singhiozzo solo
      events[k].at = now; events[k++].deep = d; nEvents = k;
      if (k > OFTEN) { double v[EVENTS]; for (int i = 0; i < k; i++) v[i] = events[i].deep; std::sort(v, v + k, [](double a, double b) { return a > b; });
         double up = std::max(0., std::min(ms(40) - margin, v[OFTEN] + ms(.2))); margin += up; k = 0; for (int i = 0; i < nEvents; i++) if (events[i].deep > up) { events[k] = events[i]; events[k++].deep -= up; } nEvents = k; }
   }
   void render(float *out, int n) {         // n campioni stereo, da -1 a 1
      double need = n * step * 1.01 + TAPS; int fill = (int)(head_.load(std::memory_order_acquire) - pos); age += n;
      if (fill > ms(250) || fill < -ms(100) || (!on && fill < 0)) { int keep = (int)std::ceil(need + margin); pos += fill - keep; fill = keep; stop(); }
      if (!on) {
         if (fill < need + margin) { tail(out, n); return; }
         if (fill > need + margin + ms(2)) pos += fill - (int)std::ceil(need + margin);
         stop(); on = true; left = ms(250);
      }
      if (back) {                                                  // si sta coprendo un vuoto
         hidden += n; deep = std::max(deep, need - fill);
         if (hidden > rate * .07) { gaps_++; stop(); pos = head_.load(std::memory_order_acquire); tail(out, n); return; }
         if (fade) ;                                               // prima si finisce la dissolvenza in corso
         else if (fill >= need) { event(deep); patched_++; turn(0, std::min(FADE, fill - TAPS)); hidden = deep = 0; }      // arrivati: si torna ai campioni veri
         else if (int keep = (int)std::ceil(need) + FADE + (int)ms(2); hidden > rate * .015 && (int)(head_.load(std::memory_order_acquire) - hole) >= keep) {
            uint32_t from = pos - back; event(deep); patched_++; pos += fill - keep; fill = keep;                            // si riprende da quel che c'e'
            turn(0, FADE); was = (int)(pos - from); hidden = deep = 0; }
         else if (fill + back < need + 2 * FADE) turn(back + loop, std::min(FADE, fill + back - TAPS));                    // sta finendo anche quel pezzo: da capo
      } else if (fill < need) {
         if (fade) { std::swap(back, was); fade = fadeLen + 1 - fade; }                      // si stava tornando, ma non bastano: indietro
         else { loop = alike(pos + std::max(0, fill), (int)std::ceil(need) + 2 * FADE + 64); turn(loop, std::max(0, std::min(FADE, fill - TAPS))); }
         hidden = n; deep = need - fill; hole = pos + std::max(0, fill);
      }
      if (!back && !fade) low = std::min(low, fill - need);
      int jmp = back || fade ? 0 : jump; jump = 0; double inc = step * (1 + speed); float target = volume_.load(std::memory_order_relaxed), k0 = back ? (float)std::max(0., std::min(1., (rate * .07 - hidden) / (rate * .045))) : 1;
      auto at = [&](uint32_t base, const float *a, const float *b, float m, float &l, float &r) { l = r = 0;
         for (int k = 0; k < TAPS; k++) { float c = a[k] + (b[k] - a[k]) * m; const int16_t *s = ring_[(base + k) & MASK]; l += s[0] * c; r += s[1] * c; } };
      for (int i = 0; i < n; i++) {
         double ph = frac * PHASES; int p0 = (int)ph; float m = (float)(ph - p0), l, r; at(pos - back, fir[p0], fir[p0 + 1], m, l, r);
         if (fade) {
            if (fadeLen < 8) { if (fade == fadeLen) { offL = rawL - l; offR = rawR - r; } fade = 1; }                 // niente da sfumare: si toglie il gradino
            else { float l2, r2, t = .5f - .5f * std::cos((float)M_PI * fade / (fadeLen + 1)); at(pos - was, fir[p0], fir[p0 + 1], m, l2, r2); l += (l2 - l) * t; r += (r2 - r) * t; }
            fade--;
         }
         l += offL; r += offR; offL *= .96f; offR *= .96f; rawL = l; rawR = r;
         if (jmp) { float l2, r2, t = (float)(i + 1) / n; at(pos + jmp, fir[p0], fir[p0 + 1], m, l2, r2); l += (l2 - l) * t; r += (r2 - r) * t; }
         float want = k0; if (gain < want) gain = std::min(want, gain + 1 / 128.f); else if (gain > want) gain = std::max(want, gain - 1 / 128.f);
         vol += (target - vol) * volK; float g = gain * vol / 32768.f;
         out[2 * i] = l * g; out[2 * i + 1] = r * g; frac += inc; int w = (int)frac; pos += w; frac -= w;
      }
      pos += jmp; lastL = out[2 * n - 2]; lastR = out[2 * n - 1];
      if (!back) avg += ((float)(fill - n * step) - avg) * .02f; ringDelay_ = (float)((avg - HALF + 1 + (TAPS - HALF)) * 1000. / RATE_IN);
      left -= n * step;
      if (left <= 0) {
         left = ms(250); if (low > 1e8) return;                   // per tutto il tempo si e' coperto: niente da misurare
         if (low - margin > ms(5)) jump = (int)(low - margin);
         speed = std::max(-.004, std::min(.004, (low - margin) / RATE_IN)); low = 1e9;
         calm += .25; if (calm > 30) { calm = 25; margin = std::max(ms(1.2), margin - std::max(ms(.25), margin * .15)); }
      }
   }
   float rawL = 0, rawR = 0;
};
static Reader reader_;

// ------------------------------------------------------------------------------------------------ WebSocket, il minimo
struct Socket {
   SOCKET s = INVALID_SOCKET; std::string rest; int wait = 1000;
   ~Socket() { shut(); }
   void shut() { if (s != INVALID_SOCKET) { closesocket(s); s = INVALID_SOCKET; } }
   bool send_all(const char *p, int n) { while (n > 0) { int k = ::send(s, p, n, 0); if (k <= 0) return false; p += k; n -= k; } return true; }
   bool readable() { fd_set f; FD_ZERO(&f); FD_SET(s, &f); timeval t{wait / 1000, wait % 1000 * 1000}; return select(0, &f, 0, 0, &t) == 1; }
   bool open(const std::string &path, int timeoutMs) {
      shut(); rest.clear(); s = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP); if (s == INVALID_SOCKET) return false;
      int one = 1; setsockopt(s, IPPROTO_TCP, TCP_NODELAY, (char *)&one, sizeof one);
      wait = timeoutMs;
      sockaddr_in a{}; a.sin_family = AF_INET; a.sin_port = htons((u_short)port_); a.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
      if (connect(s, (sockaddr *)&a, sizeof a)) return false;
      std::string h = "127.0.0.1:" + std::to_string(port_);
      std::string q = "GET " + path + " HTTP/1.1\r\nHost: " + h + "\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Version: 13\r\nSec-WebSocket-Key: cngzLXNvdW5kLWxhYi0xMg==\r\nX-Rx3-Token: " + token_ + "\r\n\r\n";
      if (!send_all(q.data(), (int)q.size())) return false;
      char b[2048]; size_t end;
      while ((end = rest.find("\r\n\r\n")) == std::string::npos) { if (!readable()) return false; int k = recv(s, b, sizeof b, 0); if (k <= 0 || rest.size() > 16384) return false; rest.append(b, k); }
      bool ok = rest.compare(0, 12, "HTTP/1.1 101") == 0; rest.erase(0, end + 4); return ok;
   }
   // il prossimo messaggio intero in `body`; ritorna il tipo, 0 se e' solo scaduto il tempo, -1 se e' chiuso
   int next(std::string &body) {
      for (;;) {
         if (rest.size() >= 2) {
            const unsigned char *d = (const unsigned char *)rest.data(); size_t n = d[1] & 127, h = 2;
            if (n == 126 && rest.size() >= 4) { n = d[2] << 8 | d[3]; h = 4; } else if (n == 126) n = 1 << 20; else if (n == 127) return -1;
            if (rest.size() >= h + n) { int op = d[0] & 15; body.assign(rest, h, n); rest.erase(0, h + n); return op == 8 ? -1 : op ? op : 1; }
         }
         if (!readable()) return 0;
         char b[16384]; int k = recv(s, b, sizeof b, 0); if (k <= 0) return -1; rest.append(b, k);
      }
   }
   bool say(const std::string &t) {          // testo mascherato (con maschera zero), sempre sotto i 64 KB
      std::string m; m += (char)0x81; if (t.size() < 126) m += (char)(0x80 | t.size()); else { m += (char)0xFE; m += (char)(t.size() >> 8); m += (char)t.size(); }
      m.append(4, '\0'); m += t; return send_all(m.data(), (int)m.size());
   }
};

static std::string status() {
   std::lock_guard<std::mutex> g(infoLock); char b[160];
   snprintf(b, sizeof b, "kind=%s delay=%.2f card=%.2f gaps=%d patched=%d\n", kind_.c_str(), kind_.empty() ? 0. : ringDelay_ + devDelay_, devDelay_.load(), gaps_.load(), patched_.load());
   return b + device_ + "\n" + error_;
}
static void control_thread() {
   while (!quit_) {
      Socket w; std::string m;
      if (w.open("/ws/sound", 400) && w.say(status())) {
         for (int k; !quit_ && (k = w.next(m)) >= 0;) {
            if (k == 1) { Want n; char src[16] = "", mode[16] = ""; int on = 0; float v = 0;
               if (sscanf(m.c_str(), "on=%d src=%15s vol=%f mode=%15s", &on, src, &v, mode) == 4) {
                  n.on = on; n.cue = !strcmp(src, "cue"); n.direct = !strcmp(mode, "direct"); volume_ = std::max(0.f, std::min(1.f, v)); std::lock_guard<std::mutex> g(wantLock); want_ = n; } }
            if (!w.say(status())) break;
         }
      }
      { std::lock_guard<std::mutex> g(wantLock); want_.on = false; }    // senza la console non si suona
      if (!quit_) Sleep(700);
   }
}
static void samples_thread() {
   DWORD idx = 0; AvSetMmThreadCharacteristicsW(L"Pro Audio", &idx); SetThreadPriority(GetCurrentThread(), THREAD_PRIORITY_TIME_CRITICAL);
   while (!quit_) {
      Want w = want(); if (!w.on) { Sleep(15); continue; }
      Socket s; if (!s.open(w.cue ? "/ws/audio?src=cue" : "/ws/audio?src=master", 1500)) { Sleep(300); continue; }
      std::string m; uint32_t h = head_.load();
      for (;;) {
         int k = s.next(m); if (k <= 0) break;
         for (size_t i = 0; i + 4 <= m.size(); i += 4, h++) memcpy(ring_[h & MASK], m.data() + i, 4);
         head_.store(h, std::memory_order_release);
         Want n = want(); if (!n.on || n.cue != w.cue || quit_) break;
      }
   }
}

// ------------------------------------------------------------------------------------------------ uscita ASIO
// La tabella delle funzioni di un driver ASIO, quanto basta per suonare (interfaccia COM fissa, uguale per tutti).
#pragma pack(push, 4)
struct AsioChannel { long channel, input, active, group, type; char name[32]; };
struct AsioBuffer { long input, channel; void *buf[2]; };
struct AsioCallbacks { void (*swap)(long, long); void (*rate)(double); long (*message)(long, long, void *, double *); void *(*swapTime)(void *, long, long); };
#pragma pack(pop)
struct Asio : public IUnknown {
   virtual long init(void *) = 0; virtual void driverName(char *) = 0; virtual long version() = 0; virtual void errorText(char *) = 0;
   virtual long start() = 0; virtual long stop() = 0; virtual long channels(long *, long *) = 0; virtual long latencies(long *, long *) = 0;
   virtual long bufferSize(long *, long *, long *, long *) = 0; virtual long canRate(double) = 0; virtual long getRate(double *) = 0; virtual long setRate(double) = 0;
   virtual long clocks(void *, long *) = 0; virtual long setClock(long) = 0; virtual long position(void *, void *) = 0; virtual long channelInfo(AsioChannel *) = 0;
   virtual long createBuffers(AsioBuffer *, long, long, AsioCallbacks *) = 0; virtual long disposeBuffers() = 0; virtual long panel() = 0; virtual long future(long, void *) = 0; virtual long ready() = 0;
};
static Asio *asio_; static AsioBuffer ab_[2]; static long an_, atype_; static std::atomic<bool> areset_{false}; static std::atomic<uint32_t> acalls_{0};
static void put(void *dst, long type, const float *src, int n) {      // un canale (passo 2 in src) nel formato della scheda
   for (int i = 0; i < n; i++) {
      double v = std::max(-1.f, std::min(1.f, src[2 * i]));
      switch (type) {
         case 16: ((int16_t *)dst)[i] = (int16_t)std::lrint(v * 32767); break;
         case 17: { int x = (int)std::lrint(v * 8388607); unsigned char *d = (unsigned char *)dst + 3 * i; d[0] = x; d[1] = x >> 8; d[2] = x >> 16; break; }
         case 18: ((int32_t *)dst)[i] = (int32_t)std::llrint(v * 2147483392.); break;
         case 19: ((float *)dst)[i] = (float)v; break;
         case 20: ((double *)dst)[i] = v; break;
      }
   }
}
static void asio_swap(long i, long) {
   static thread_local bool first = true; if (first) { first = false; DWORD idx = 0; AvSetMmThreadCharacteristicsW(L"Pro Audio", &idx); }
   static float f[2 * 4096]; reader_.render(f, (int)an_);
   for (int c = 0; c < 2; c++) put(ab_[c].buf[i], atype_, f + c, (int)an_);
   asio_->ready(); acalls_++;
}
static void *asio_swap_time(void *p, long i, long d) { asio_swap(i, d); return p; }
static void asio_rate(double) { areset_ = true; }
static long asio_message(long what, long value, void *, double *) {
   if (what == 1) return value == 1 || value == 2 || value == 3 || value == 5 || value == 6;     // quali domande capiamo
   if (what == 2) return 2;
   if (what == 3 || what == 5) { areset_ = true; return 1; }           // il driver chiede di ripartire
   return what == 6;
}

static std::string utf8(const wchar_t *w) { if (!w) return ""; char b[512]; int n = WideCharToMultiByte(CP_UTF8, 0, w, -1, b, sizeof b, 0, 0); return n > 0 ? b : ""; }
static std::string lower(std::string s) { for (char &c : s) c = (char)tolower((unsigned char)c); return s; }

/* Il driver ASIO della scheda che Windows usa come uscita: quello che ha il produttore o il modello della scheda nel nome o nel
   percorso della sua DLL (es. "LOUD Technologies Inc." -> C:\Program Files\LOUD Technologies Inc\...). I driver generici e
   quelli di altre schede non vanno. */
static std::string manufacturer(IMMDevice *d);
static bool find_asio(IMMDevice *dev, const std::string &model, CLSID &id, std::string &name) {
   std::string maker = lower(manufacturer(dev)), mod = lower(model); maker = maker.substr(0, maker.find_first_of(" ,.(")); mod = mod.substr(0, mod.find(' '));
   if (maker.size() < 4 || maker == "microsoft" || maker[0] == '(' || maker == "generic") maker.clear();
   if (mod.size() < 4) mod.clear();
   HKEY k; if (RegOpenKeyExA(HKEY_LOCAL_MACHINE, "SOFTWARE\\ASIO", 0, KEY_READ, &k)) return false;
   bool found = false; char sub[128];
   for (DWORD i = 0; !found; i++) { DWORD n = sizeof sub; if (RegEnumKeyExA(k, i, sub, &n, 0, 0, 0, 0)) break;
      wchar_t c[64], dll[MAX_PATH] = L""; DWORD cn = sizeof c, dn = sizeof dll; std::wstring ws(sub, sub + strlen(sub));
      if (RegGetValueW(k, ws.c_str(), L"CLSID", RRF_RT_REG_SZ, 0, c, &cn) || CLSIDFromString(c, &id)) continue;
      RegGetValueW(HKEY_CLASSES_ROOT, (std::wstring(L"CLSID\\") + c + L"\\InprocServer32").c_str(), nullptr, RRF_RT_REG_SZ, 0, dll, &dn);
      std::string s = lower(std::string(sub) + "|" + utf8(dll));
      if ((!maker.empty() && s.find(maker) != std::string::npos) || (!mod.empty() && s.find(mod) != std::string::npos)) { found = true; name = sub; } }
   RegCloseKey(k); return found;
}

// ------------------------------------------------------------------------------------------------ uscite di Windows
static const PROPERTYKEY KEY_MODEL = {{0x026e516e, 0xb814, 0x414b, {0x83, 0xcd, 0x85, 0x6d, 0x6f, 0xef, 0x48, 0x22}}, 2};    // DeviceInterface_FriendlyName
static const PROPERTYKEY KEY_INSTANCE = {{0xb3f8fa53, 0x0004, 0x438e, {0x90, 0x03, 0x51, 0xa4, 0x6e, 0x13, 0x9b, 0xfc}}, 2}; // "{1}.USB\VID_...": il dispositivo
static std::string prop(IMMDevice *d, const PROPERTYKEY &key) {
   IPropertyStore *p; std::string r; PROPVARIANT v; PropVariantInit(&v);
   if (SUCCEEDED(d->OpenPropertyStore(STGM_READ, &p))) { if (SUCCEEDED(p->GetValue(key, &v)) && v.vt == VT_LPWSTR) r = utf8(v.pwszVal); PropVariantClear(&v); p->Release(); } return r;
}
static std::string manufacturer(IMMDevice *d) {      // dal registro del dispositivo: ...\Enum\<istanza>\Mfg = "@oem12.inf,%x%;Mackie"
   std::string i = prop(d, KEY_INSTANCE); size_t dot = i.find("}."); if (dot == std::string::npos) return "";
   std::string path = "SYSTEM\\CurrentControlSet\\Enum\\" + i.substr(dot + 2); char b[256]; DWORD n = sizeof b;
   if (RegGetValueA(HKEY_LOCAL_MACHINE, path.c_str(), "Mfg", RRF_RT_REG_SZ, 0, b, &n)) return "";
   std::string m = b; size_t semi = m.rfind(';'); return semi == std::string::npos ? m : m.substr(semi + 1);
}

struct Card { IMMDevice *dev = nullptr; std::wstring id; std::string name, model; };
static IMMDeviceEnumerator *enum_;
static bool default_card(Card &c) {
   IMMDevice *d; if (FAILED(enum_->GetDefaultAudioEndpoint(eRender, eMultimedia, &d))) return false;
   wchar_t *id; if (FAILED(d->GetId(&id))) { d->Release(); return false; } c.id = id; CoTaskMemFree(id); c.dev = d; c.model = prop(d, KEY_MODEL); c.name = c.model.empty() ? prop(d, PKEY_Device_FriendlyName) : c.model; return true;
}
static std::string hr(const char *what, HRESULT h) {
   if (h == AUDCLNT_E_DEVICE_IN_USE) return "another app is using the sound card exclusively";
   if (h == AUDCLNT_E_EXCLUSIVE_MODE_NOT_ALLOWED) return "Windows does not allow exclusive use of this card";
   char b[96]; snprintf(b, sizeof b, "%s (0x%08lx)", what, (unsigned long)h); return b;
}
static bool still_wanted(const Want &w, const Card &c, ULONGLONG &look) {      // da chiedere spesso: guarda la scheda una volta al secondo
   Want n = want(); if (quit_ || !n.on || n.direct != w.direct) return false;
   if (GetTickCount64() - look < 1000) return true; look = GetTickCount64();
   Card now; if (!default_card(now)) return false; now.dev->Release(); return now.id == c.id;
}

/* Il driver ASIO si ricorda l'ultima misura del buffer e la propone agli altri programmi: quando si smette si rimette la sua.
   Intanto la si tiene in un file accanto al programma, cosi' la si ritrova anche se questo viene chiuso di forza. */
static std::string pref_file() { return "rx3-sound.buffer"; }      // in the folder it is started from: the program's data
static long saved_pref(const std::string &driver) { char d[128] = ""; long v = 0; if (FILE *f = fopen(pref_file().c_str(), "r")) { if (fscanf(f, "%ld %127[^\n]", &v, d) != 2 || driver != d) v = 0; fclose(f); } return v; }
static void save_pref(const std::string &driver, long v) { if (FILE *f = fopen(pref_file().c_str(), "w")) { fprintf(f, "%ld %s\n", v, driver.c_str()); fclose(f); } }

/* ASIO: ritorna false se non si puo' usare (si prova altro), true se ha suonato e qualcosa e' cambiato. */
static bool play_asio(const Want &w, const Card &c, std::string &err, bool listOnly = false) {
   CLSID id; std::string name; if (!find_asio(c.dev, c.model, id, name)) return false;
   if (listOnly) { printf("  driver ASIO: %s\n", name.c_str()); return true; }
   Asio *a = nullptr; if (FAILED(CoCreateInstance(id, 0, CLSCTX_INPROC_SERVER, id, (void **)&a)) || !a) { err = "ASIO driver not available"; return false; }
   bool played = false; long in = 0, out = 0, mn = 0, mx = 0, pref = 0, gran = 0, li = 0, lo = 0; double rate = 0;
   if (!a->init(GetDesktopWindow())) { err = "the ASIO driver does not start"; a->Release(); return false; }
   AsioChannel ch{};
   if (!a->channels(&in, &out) && out >= 2 && !a->bufferSize(&mn, &mx, &pref, &gran) && !a->getRate(&rate) && rate >= 8000 && !a->channelInfo(&ch) && ch.type >= 16 && ch.type <= 20) {
      asio_ = a; atype_ = ch.type; static AsioCallbacks cb = {asio_swap, asio_rate, asio_message, asio_swap_time};
      for (int k = 0; k < 2; k++) ab_[k] = {0, k, {nullptr, nullptr}};
      if (long v = saved_pref(name)) { if (v >= mn && v <= mx) pref = v; } else save_pref(name, pref);
      long n = std::max(mn, 32L), top = std::min(mx, 2048L); bool ok = false;
      if (gran > 0) n = mn + (n - mn + gran - 1) / gran * gran;
      for (; n <= top; n *= 2) { an_ = n; if (!a->createBuffers(ab_, 2, n, &cb)) { ok = true; break; } }
      if (ok) {
         a->latencies(&li, &lo); devDelay_ = (float)(lo * 1000. / rate); areset_ = false; acalls_ = 0; reader_.start(rate);
         for (int k = 0; k < 2; k++) for (int j = 0; j < 2; j++) memset(ab_[k].buf[j], 0, n * (atype_ == 20 ? 8 : atype_ == 17 ? 3 : atype_ == 16 ? 2 : 4));
         if (!a->start()) {
            tell("asio", c.name, ""); ULONGLONG look = 0, seen = GetTickCount64(); uint32_t last = 0;
            while (still_wanted(w, c, look) && !areset_) {
               MsgWaitForMultipleObjects(0, nullptr, FALSE, 20, QS_ALLINPUT); MSG m; while (PeekMessageW(&m, 0, 0, 0, PM_REMOVE)) DispatchMessageW(&m);
               if (acalls_ != last) { last = acalls_; seen = GetTickCount64(); } else if (GetTickCount64() - seen > 1500) { err = "the sound card does not answer"; break; }
            }
            played = last > 0; a->stop();
         } else err = "the ASIO driver does not start";
         a->disposeBuffers();
         if (n == pref || !a->createBuffers(ab_, 2, pref, &cb)) { if (n != pref) a->disposeBuffers(); remove(pref_file().c_str()); }
      } else err = "the ASIO driver refuses a short buffer";
      asio_ = nullptr;
   } else err = "the ASIO driver uses an unknown format";
   a->Release(); return played;
}

static void set_format(WAVEFORMATEXTENSIBLE &f, int rate, int bits, int valid, bool flt) {
   memset(&f, 0, sizeof f); f.Format.wFormatTag = WAVE_FORMAT_EXTENSIBLE; f.Format.nChannels = 2; f.Format.nSamplesPerSec = rate; f.Format.wBitsPerSample = (WORD)bits;
   f.Format.nBlockAlign = (WORD)(bits / 4); f.Format.nAvgBytesPerSec = rate * f.Format.nBlockAlign; f.Format.cbSize = 22; f.Samples.wValidBitsPerSample = (WORD)valid; f.dwChannelMask = 3;
   f.SubFormat = flt ? KSDATAFORMAT_SUBTYPE_IEEE_FLOAT : KSDATAFORMAT_SUBTYPE_PCM;
}
static bool play_windows(const Want &w, const Card &c, bool exclusive, std::string &err) {
   IAudioClient *ac = nullptr; IAudioRenderClient *rc = nullptr; IAudioClock *clk = nullptr; WAVEFORMATEX *mix = nullptr; HRESULT h; UINT32 size = 0, period = 0; long type = 19; int rate = 0, chans = 2; bool played = false;
   HANDLE ev = CreateEventW(0, FALSE, FALSE, 0);
   auto open = [&] { if (ac) { ac->Release(); ac = nullptr; } return h = c.dev->Activate(__uuidof(IAudioClient), CLSCTX_ALL, 0, (void **)&ac); };
   if (FAILED(open()) || FAILED(h = ac->GetMixFormat(&mix))) { err = hr("the sound card does not open", h); goto done; }
   rate = mix->nSamplesPerSec;
   if (exclusive) {
      REFERENCE_TIME def = 0, min = 0; ac->GetDevicePeriod(&def, &min); WAVEFORMATEXTENSIBLE f; bool ok = false;
      static const struct { int bits, valid; long type; bool flt; } T[] = {{32, 32, 18, false}, {32, 24, 18, false}, {24, 24, 17, false}, {16, 16, 16, false}, {32, 32, 19, true}};
      for (int r : {rate, 44100, 48000}) { for (auto &t : T) { set_format(f, r, t.bits, t.valid, t.flt); if (ac->IsFormatSupported(AUDCLNT_SHAREMODE_EXCLUSIVE, &f.Format, 0) == S_OK) { ok = true; rate = r; type = t.type; break; } } if (ok) break; }
      if (!ok) { err = "the card refuses exclusive use"; goto done; }
      REFERENCE_TIME p = std::max<REFERENCE_TIME>(min, 26667);
      h = ac->Initialize(AUDCLNT_SHAREMODE_EXCLUSIVE, AUDCLNT_STREAMFLAGS_EVENTCALLBACK, p, p, &f.Format, 0);
      if (h == AUDCLNT_E_BUFFER_SIZE_NOT_ALIGNED && SUCCEEDED(ac->GetBufferSize(&size))) { p = (REFERENCE_TIME)(1e7 * size / rate + .5); if (SUCCEEDED(open())) h = ac->Initialize(AUDCLNT_SHAREMODE_EXCLUSIVE, AUDCLNT_STREAMFLAGS_EVENTCALLBACK, p, p, &f.Format, 0); }
      if (FAILED(h)) { err = hr("exclusive use did not work", h); goto done; }
   } else {
      IAudioClient3 *a3 = nullptr; UINT32 d = 0, fu = 0, mn = 0, mx = 0; h = E_FAIL; chans = mix->nChannels;
      type = mix->wBitsPerSample == 32 ? (mix->wFormatTag == WAVE_FORMAT_IEEE_FLOAT || (mix->wFormatTag == WAVE_FORMAT_EXTENSIBLE && ((WAVEFORMATEXTENSIBLE *)mix)->SubFormat == KSDATAFORMAT_SUBTYPE_IEEE_FLOAT) ? 19 : 18) : mix->wBitsPerSample == 24 ? 17 : 16;
      if (SUCCEEDED(ac->QueryInterface(__uuidof(IAudioClient3), (void **)&a3))) {
         if (SUCCEEDED(a3->GetSharedModeEnginePeriod(mix, &d, &fu, &mn, &mx)) && SUCCEEDED(h = a3->InitializeSharedAudioStream(AUDCLNT_STREAMFLAGS_EVENTCALLBACK, mn, mix, 0))) period = mn;
         a3->Release(); }
      if (FAILED(h) && (FAILED(open()) || FAILED(h = ac->Initialize(AUDCLNT_SHAREMODE_SHARED, AUDCLNT_STREAMFLAGS_EVENTCALLBACK, 0, 0, mix, 0)))) { err = hr("the sound card does not open", h); goto done; }
   }
   if (FAILED(h = ac->GetBufferSize(&size)) || FAILED(h = ac->SetEventHandle(ev)) || FAILED(h = ac->GetService(__uuidof(IAudioRenderClient), (void **)&rc)) || FAILED(h = ac->GetService(__uuidof(IAudioClock), (void **)&clk))) { err = hr("the sound card does not start", h); goto done; }
   if (!period) { REFERENCE_TIME def = 0; ac->GetDevicePeriod(&def, 0); period = exclusive ? size : (UINT32)(def * rate / 10000000); }
   {
      static float f[2 * 16384]; BYTE *b; UINT64 freq = 1, at = 0, qpc = 0, written = 0; clk->GetFrequency(&freq); size = std::min(size, 16384u); reader_.start(rate);
      if (SUCCEEDED(rc->GetBuffer(size, &b))) { rc->ReleaseBuffer(size, AUDCLNT_BUFFERFLAGS_SILENT); written += size; }
      DWORD idx = 0; HANDLE mm = AvSetMmThreadCharacteristicsW(L"Pro Audio", &idx);
      if (FAILED(h = ac->Start())) err = hr("the sound card does not start", h);
      else {
         // quando arriva l'evento la scheda comincia l'altro pezzo: il nostro si sente un periodo dopo, piu' quello che dichiara lei.
         // Chiederle la posizione no: in uso esclusivo certi driver ci mettono 15 ms a rispondere.
         if (exclusive) { REFERENCE_TIME l = 0; ac->GetStreamLatency(&l); devDelay_ = (float)(size * 1e3 / rate + l / 1e4); }
         tell(exclusive ? "exclusive" : "shared", c.name, ""); ULONGLONG look = 0; float card = 0; int quiet = 0;
         while (still_wanted(w, c, look)) {
            if (WaitForSingleObject(ev, 200) != WAIT_OBJECT_0) { if (++quiet > 8) { err = "the sound card does not answer"; break; } continue; }
            quiet = 0; UINT32 pad = 0, n = size;
            if (!exclusive) { if (FAILED(h = ac->GetCurrentPadding(&pad))) { err = hr("the sound card has changed", h); break; } UINT32 keep = std::min(size, period + period / 8); n = pad < keep ? keep - pad : 0; if (!n) continue; }
            if (FAILED(h = rc->GetBuffer(n, &b))) { err = hr("the sound card has changed", h); break; }
            reader_.render(f, (int)n); int bytes = type == 16 ? 2 : type == 17 ? 3 : 4;
            if (chans == 2 && type != 19) { static unsigned char one[4 * 16384]; for (int k = 0; k < 2; k++) { put(one, type, f + k, (int)n); for (UINT32 i = 0; i < n; i++) memcpy(b + (2 * i + k) * bytes, one + i * bytes, bytes); } }
            else if (type == 19) { float *o = (float *)b; for (UINT32 i = 0; i < n; i++) for (int k = 0; k < chans; k++) o[i * chans + k] = k < 2 ? f[2 * i + k] : 0; }
            else memset(b, 0, (size_t)n * mix->nBlockAlign);
            rc->ReleaseBuffer(n, 0); written += n; played = true;
            LARGE_INTEGER q, qf; if (!exclusive && SUCCEEDED(clk->GetPosition(&at, &qpc)) && at) { QueryPerformanceCounter(&q); QueryPerformanceFrequency(&qf);
               double late = q.QuadPart * 1e3 / qf.QuadPart - qpc / 1e4, ms = written * 1e3 / rate - at * 1e3 / freq - late - n * 1e3 / rate; card += ((float)ms - card) * (card ? .01f : 1.f); devDelay_ = card; }
         }
         ac->Stop();
      }
      if (mm) AvRevertMmThreadCharacteristics(mm);
   }
done:
   if (clk) clk->Release();
   if (rc) rc->Release();
   if (ac) ac->Release();
   if (mix) CoTaskMemFree(mix);
   CloseHandle(ev); return played;
}

int main(int argc, char **argv) {
   DWORD parent = 0; bool list = false; if (const char *t = getenv("RX3_PC_TOKEN")) token_ = t;
   for (int i = 1; i < argc; i++) { std::string a = argv[i]; if (a == "--port" && i + 1 < argc) port_ = atoi(argv[++i]); else if (a == "--parent" && i + 1 < argc) parent = strtoul(argv[++i], 0, 10); else if (a == "--list") list = true; else if (a == "--no-asio") useAsio_ = false; }
   CoInitializeEx(0, COINIT_APARTMENTTHREADED); WSADATA wsa; WSAStartup(MAKEWORD(2, 2), &wsa); SetPriorityClass(GetCurrentProcess(), HIGH_PRIORITY_CLASS);
   if (FAILED(CoCreateInstance(__uuidof(MMDeviceEnumerator), 0, CLSCTX_ALL, __uuidof(IMMDeviceEnumerator), (void **)&enum_))) return 1;
   if (list) { Card c; std::string e; if (default_card(c)) { printf("%s (maker: %s)\n", c.name.c_str(), manufacturer(c.dev).c_str()); if (!play_asio({}, c, e, true)) printf("  no ASIO driver of its own: WASAPI is used\n"); } return 0; }
   std::thread(control_thread).detach(); std::thread(samples_thread).detach();
   if (parent) std::thread([parent] { HANDLE p = OpenProcess(SYNCHRONIZE, FALSE, parent); if (p) WaitForSingleObject(p, INFINITE); quit_ = true; Sleep(1500); TerminateProcess(GetCurrentProcess(), 0); }).detach();
   std::string last; bool noAsio = false; std::wstring noAsioFor;
   while (!quit_) {
      Want w = want(); if (!w.on) { tell("", "", ""); last.clear(); noAsio = false; Sleep(15); continue; }
      Card c; if (!default_card(c)) { tell("", "", "there is no sound output in Windows"); Sleep(500); continue; }
      std::string err, first; bool ok = false; if (c.id != noAsioFor) noAsio = false;
      if (w.direct) { if (useAsio_ && !noAsio) { ok = play_asio(w, c, err); if (!ok) { noAsio = true; noAsioFor = c.id; } } if (!ok) ok = play_windows(w, c, true, err); first = err; }
      if (!ok && !quit_ && want().on && want().direct == w.direct) ok = play_windows(w, c, false, err);
      c.dev->Release(); if (!ok) { tell("", c.name, err.empty() ? first : err); for (int i = 0; i < 40 && !quit_ && want().on; i++) Sleep(25); }
   }
   return 0;
}
