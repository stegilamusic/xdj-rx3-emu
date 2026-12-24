<p align="center"><img src="docs/cover-deck.webp" width="100%" alt="xdjrx3-emu, un progetto di emulazione della XDJ RX3: un deck della console smontato, con schermo, jog, pannello ed elettronica uno sopra l'altro"></p>

<p align="center">
<a href="https://github.com/stegilamusic/xdj-rx3-emu/releases/latest"><img src="https://img.shields.io/github/v/release/stegilamusic/xdj-rx3-emu?label=versione&color=1f62e6" alt="Ultima versione"></a>
<a href="https://github.com/stegilamusic/xdj-rx3-emu/actions/workflows/build.yml"><img src="https://img.shields.io/github/actions/workflow/status/stegilamusic/xdj-rx3-emu/build.yml?branch=main&label=build" alt="Build"></a>
<a href="LICENSE"><img src="https://img.shields.io/github/license/stegilamusic/xdj-rx3-emu?label=licenza&color=5b6673" alt="Licenza MIT"></a>
<img src="https://img.shields.io/badge/firmware-1.20-e08a00" alt="Firmware 1.20">
</p>

<p align="center">
<a href="https://github.com/stegilamusic/xdj-rx3-emu/releases/latest"><b>Scarica</b></a> &nbsp;|&nbsp;
<a href="#installazione">Installazione</a> &nbsp;|&nbsp;
<a href="#primo-avvio">Primo avvio</a> &nbsp;|&nbsp;
<a href="#come-funziona">Come funziona</a> &nbsp;|&nbsp;
<a href="README.md">English</a>
</p>

Questo programma fa girare sul computer il firmware originale della Pioneer DJ XDJ-RX3. Gli schermi, il browser e il motore audio sono quelli veri, e
intorno c'è tutta la console disegnata, da suonare: si caricano due brani, si mixa, si fanno loop, si usano i pad.

> [!IMPORTANT]
> **Firmware e chiave non sono inclusi.** Serve la propria copia del file di aggiornamento, versione 1.20, e la chiave che lo apre.

<p align="center"><img src="docs/playing.webp" width="100%" alt="La console suona due brani: le forme d'onda scorrono, i jog girano, il fader di un canale scende e risale"></p>

## Cosa funziona

- **Deck e mixer**: I due deck, equalizzatori, fader, Beat FX, Sound Color FX, pad, loop, slip e sync. I jog girano e mostrano le copertine.
- **Chiavette USB**: Quelle preparate con rekordbox, direttamente dal computer. Hot cue, memory cue, cronologia, impostazioni e registrazioni vengono riscritti sulla chiavetta, e di ogni file si tiene una copia prima di cambiarlo.
- **Schermo**: 60 fotogrammi al secondo, con il tocco. Doppio clic o `Z` per ingrandirlo.
- **Suono**: Su Windows con ASIO o WASAPI, con un ritardo di circa 10 ms. Su Linux e macOS dalla finestra dell'emulatore.
- **Accensione**: La console si spegne e si accende, e parte con la sua schermata di avvio.

Non ci sono: Serato, PRO DJ LINK, microfoni e ingressi, controller MIDI, e un'uscita separata per le cuffie (si sceglie se ascoltare il master o il cue).

<table>
<tr>
<td width="33%"><img src="docs/screen-waveforms.webp" alt="Due brani in riproduzione, con forme d'onda a tre bande e hot cue"></td>
<td width="33%"><img src="docs/screen-tracks.webp" alt="L'elenco dei brani, con anteprime e copertine"></td>
<td width="33%"><img src="docs/screen-source.webp" alt="La scelta della sorgente, con la chiavetta USB"></td>
</tr>
<tr>
<td align="center">Forme d'onda e hot cue</td>
<td align="center">I brani, con anteprime e copertine</td>
<td align="center">La scelta della chiavetta</td>
</tr>
</table>

<sub>Queste schermate le disegna il firmware stesso. Brani, artisti e copertine nelle immagini sono stati creati per questo progetto.</sub>

## Installazione

Il file per il proprio sistema è nell'**[ultima versione](https://github.com/stegilamusic/xdj-rx3-emu/releases/latest)**.

| Sistema | File | Note |
|---|---|---|
| **Windows** 10 (2004) o 11, x64 | `windows-x64.exe` | Serve WSL, che fa parte di Windows; se manca, l'emulatore lo dice. [Guida](docs/windows.md) |
| **Ubuntu, Debian, Mint** | `linux-amd64.deb`, `linux-arm64.deb` | Kernel 6.7 o successivo. Meglio con un browser della famiglia Chromium. [Guida](docs/linux.md) |
| **Fedora, openSUSE** | `linux-amd64.rpm`, `linux-arm64.rpm` | Come sopra |
| **macOS** 13 o successivo | `macos-arm64.dmg` (Apple silicon), `macos-x86_64.dmg` (Intel) | Sperimentale. [Guida](docs/macos.md) |

I programmi di installazione non sono firmati: la prima volta Windows e macOS chiedono conferma. Si possono controllare con `SHA256SUMS.txt`. Le guide sono in inglese.

## Primo avvio

<img src="docs/setup.it.webp" width="420" align="right" alt="La prima pagina: chiede l'aggiornamento del firmware e la chiave">

L'emulatore chiede due file, una volta sola:

1. **L'aggiornamento firmware 1.20**, `XDJRX3.UPD` o lo `.zip` che lo contiene, dal sito di assistenza del produttore.
2. **La chiave del firmware**, un file di testo che di solito si chiama `aes256.key`. Non è inclusa: per favore non chiederla e non pubblicarla qui.

Vengono letti sul tuo computer e non ne escono. Pochi secondi dopo la console si accende.

<br clear="right">

## Uso

<p align="center"><img src="docs/window.it.webp" width="100%" alt="La finestra dell'emulatore: menu e strumenti in alto, la console, e a destra l'elenco dei comandi"></p>

- **Inserire una chiavetta**: clic su una porta USB della console, poi si sceglie una delle chiavette del computer o la cartella `USB1` o `USB2` in *Documenti/XDJ-RX3 Emulator*.
- **Espellerla**: si tiene premuto **USB STOP**, come su quella vera.
- **Mouse e tastiera**: il punto interrogativo nella barra elenca tutti i comandi.
- **Lingua**: inglese e italiano, secondo quella del computer. [Una lingua nuova è una tabella](bridge/i18n.js).

## Come funziona

Il lettore del firmware è un programma Linux per ARM. Il *motore*, un piccolo Ubuntu, lo esegue con QEMU in un file system ricavato dal tuo file di
aggiornamento, e gli dà dei sostituti per i dispositivi che un computer non ha. Un ponte porta schermo, suono e luci alla pagina, e i comandi indietro.

```mermaid
flowchart TB
  usb[("Chiavette USB")] <--> bridge
  subgraph engine["Motore: un piccolo Ubuntu"]
    player["Il lettore del firmware,<br>sotto QEMU"] <--> bridge["Ponte"]
  end
  bridge -- "schermo, suono, luci" --> console["La console disegnata"]
  console -- "tasti, fader, jog, tocco" --> bridge
```

Windows, Linux e macOS hanno ciascuno un programma sottile intorno allo stesso motore. I dettagli, e come si costruisce tutto, sono in
[docs/architecture.md](docs/architecture.md) (in inglese).

## Partecipare

Segnalazioni, traduzioni e correzioni sono benvenute: [CONTRIBUTING.md](CONTRIBUTING.md) spiega come, in inglese; si può scrivere anche in italiano.
Sono utili soprattutto le esperienze di chi lo usa su un Mac.

## Ringraziamenti

- [nanocodium/xdj-rx3-emu](https://github.com/nanocodium/xdj-rx3-emu), che ha mostrato che il lettore gira sotto QEMU e ha scritto i primi shim
- [NTSR-Division/cdj3k-emu](https://github.com/NTSR-Division/cdj3k-emu), il modello di come offrire alle persone un progetto così

## Note legali

Il nostro codice è sotto [licenza MIT](LICENSE); quello che lo accompagna è elencato in [NOTICE](NOTICE). Il progetto è indipendente: non è legato ad AlphaTheta né
approvato da essa. Pioneer DJ, rekordbox e XDJ sono marchi dei rispettivi proprietari.
