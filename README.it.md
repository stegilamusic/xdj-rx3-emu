# XDJ-RX3 Emulator

Il firmware originale della Pioneer DJ XDJ-RX3 che gira sul computer: gli schermi veri, il browser vero, il motore audio vero, con tutta la console
disegnata intorno. Per Windows, Linux e macOS.

**Firmware e chiave non sono inclusi.** Serve la propria copia del file di aggiornamento, versione 1.20, e la chiave che lo apre.

*[Read in English](README.md)*

![La console, spenta](docs/console.png)

## Cosa funziona

- I due deck, il mixer, Beat FX, Sound Color FX, pad, loop, slip, sync, i jog e i loro display con le copertine
- Le chiavette preparate con rekordbox, direttamente dal computer; hot cue, memory cue, cronologia, impostazioni e registrazioni vengono riscritti
  sulla chiavetta, e di ogni file si tiene una copia prima di cambiarlo
- Lo schermo a 60 fotogrammi al secondo, con il tocco; doppio clic o `Z` per ingrandirlo
- Il suono: su Windows con ASIO o WASAPI, circa 10 ms; sugli altri sistemi dalla finestra
- La console si spegne e si accende, e parte con la sua schermata di avvio

Non ci sono: Serato, PRO DJ LINK, microfoni e ingressi, un'uscita separata per le cuffie (si sceglie se ascoltare il master o il cue), controller MIDI.

## Installazione

Scarica il file per il tuo sistema dalle [release](https://github.com/stegilamusic/xdj-rx3-emu/releases).

| Sistema | File | Note |
|---|---|---|
| Windows 10 (2004) o 11, x64 | `…-windows-x64.exe` | Serve WSL, che fa parte di Windows; se manca, l'emulatore lo dice. [Altro](docs/windows.md) |
| Ubuntu, Debian, Mint | `…-linux-amd64.deb`, `…-linux-arm64.deb` | Kernel 6.7 o successivo. Meglio con un browser della famiglia Chromium. [Altro](docs/linux.md) |
| Fedora, openSUSE | `…-linux-amd64.rpm`, `…-linux-arm64.rpm` | Come sopra |
| macOS 13 o successivo | `…-macos-arm64.dmg` (Apple silicon), `…-macos-x86_64.dmg` (Intel) | Sperimentale. [Altro](docs/macos.md) |

I programmi di installazione non sono firmati: la prima volta Windows e macOS chiedono conferma.

## Primo avvio

L'emulatore chiede due file, una volta sola:

1. **L'aggiornamento firmware 1.20**, `XDJRX3.UPD` o lo `.zip` che lo contiene, dal sito di assistenza del produttore.
2. **La chiave del firmware**, un file di testo che di solito si chiama `aes256.key`. Non è inclusa: per favore non chiederla e non pubblicarla qui.

Vengono letti sul tuo computer e non ne escono. Pochi secondi dopo la console si accende.

## Uso

Clic su una porta USB della console per inserire una chiavetta, oppure la cartella `USB1` o `USB2` in *Documenti/XDJ-RX3 Emulator*; per espellere si
tiene premuto **USB STOP**, come su quella vera. Il punto interrogativo nella barra elenca i comandi di mouse e tastiera. L'interfaccia è in inglese e
in italiano, secondo la lingua del computer.

## Note legali

Il nostro codice è sotto [licenza MIT](LICENSE); quello che lo accompagna è elencato in [NOTICE](NOTICE). Il progetto è indipendente: non è legato ad AlphaTheta né
approvato da essa. Pioneer DJ, rekordbox e XDJ sono marchi dei rispettivi proprietari.
