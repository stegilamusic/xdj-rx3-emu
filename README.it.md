<p align="center"><img src="bridge/icon.svg" width="112" alt=""></p>

<h1 align="center">XDJ-RX3 Emulator</h1>

<p align="center">Il firmware originale della Pioneer DJ XDJ-RX3, sul tuo computer.</p>

<p align="center"><img src="docs/cover-3d.webp" width="100%" alt="xdjrx3-emu, un progetto di emulazione della XDJ RX3: un deck della console in 3D, smontato, con la jog, il pannello con tasti e pad, l'elettronica e la base uno sopra l'altro"></p>

<p align="center">
<a href="https://github.com/stegilamusic/xdj-rx3-emu/releases/latest"><img src="https://img.shields.io/github/v/release/stegilamusic/xdj-rx3-emu?label=versione&color=1f62e6" alt="Ultima versione"></a>
<a href="https://github.com/stegilamusic/xdj-rx3-emu/actions/workflows/build.yml"><img src="https://img.shields.io/github/actions/workflow/status/stegilamusic/xdj-rx3-emu/build.yml?branch=main&label=build" alt="Build"></a>
<a href="LICENSE"><img src="https://img.shields.io/github/license/stegilamusic/xdj-rx3-emu?label=licenza&color=5b6673" alt="Licenza MIT"></a>
<img src="https://img.shields.io/badge/firmware-1.20-e08a00" alt="Firmware 1.20">
</p>

<p align="center">
<a href="https://github.com/stegilamusic/xdj-rx3-emu/releases/latest"><b>Scarica</b></a> &nbsp;|&nbsp;
<a href="#installazione">Installazione</a> &nbsp;|&nbsp;
<a href="#firmware-e-chiave">Firmware e chiave</a> &nbsp;|&nbsp;
<a href="#primo-avvio">Primo avvio</a> &nbsp;|&nbsp;
<a href="#come-funziona">Come funziona</a> &nbsp;|&nbsp;
<a href="README.md">English</a>
</p>

Questo programma fa girare sul computer il firmware originale della Pioneer DJ XDJ-RX3. Gli schermi, il browser e il motore audio sono quelli veri, e
intorno c'è tutta la console disegnata, da suonare: si caricano due brani, si mixa, si fanno loop, si usano i pad.

> [!IMPORTANT]
> **Firmware e chiave non sono inclusi.** Si prendono tutti e due dalle pagine del produttore: [ecco come](#firmware-e-chiave).

<p align="center"><img src="docs/playing.webp" width="100%" alt="La console suona due brani: le forme d'onda scorrono, i jog girano, il fader di un canale scende e risale"></p>

## Cosa funziona

- **Deck e mixer**: I due deck, equalizzatori, fader, Beat FX, Sound Color FX, pad, loop, slip e sync. I jog girano e mostrano le copertine.
- **Chiavette USB**: Quelle preparate con rekordbox, direttamente dal computer. Hot cue, memory cue, cronologia, impostazioni e registrazioni vengono riscritti sulla chiavetta, e di ogni file si tiene una copia prima di cambiarlo.
- **Mod**: Una chiavetta con un file `autoexec.bin` lo avvia quando la si inserisce, come sulla console vera, e la mod resta attiva finché non si spegne la console. Per non avviarla si tiene premuto **SHIFT** mentre si inserisce la chiavetta. È un programma: inserire solo chiavette di cui ci si fida.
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
| **Windows** 10 (2004) o 11, x64 | `windows-x64.exe` | Gira su WSL, che fa parte di Windows: se manca, ce lo mette l'installer. [Guida](docs/windows.md) |
| **Ubuntu, Debian, Mint** | `linux-amd64.deb`, `linux-arm64.deb` | Kernel 6.7 o successivo. Meglio con un browser della famiglia Chromium. [Guida](docs/linux.md) |
| **Fedora, openSUSE** | `linux-amd64.rpm`, `linux-arm64.rpm` | Come sopra |
| **macOS** 13 o successivo | `macos-arm64.dmg` (Apple silicon), `macos-x86_64.dmg` (Intel) | Sperimentale. [Guida](docs/macos.md) |

I programmi di installazione non sono firmati: la prima volta Windows e macOS chiedono conferma. Si possono controllare con `SHA256SUMS.txt`. Le guide sono in inglese.

## Firmware e chiave

Servono due file, e tutti e due si trovano sulle pagine del produttore. Sono circa 320 MB da scaricare e 1 GB di spazio libero, una volta sola.

### 1. Il firmware

1. Apri **[XDJ-RX3 Firmware](https://support.alphatheta.com/en-US/articles/4562999179673)** sul sito di assistenza di AlphaTheta (in inglese).
2. Sotto *Downloads* scegli il link della **Ver 1.20** (65,9 MB). Ottieni `XDJ-RX3_v120.zip`.
3. Lascialo com'è: l'emulatore legge lo `.zip`.

Funziona solo la versione 1.20. L'emulatore la controlla, e rifiuta quelle più vecchie e più nuove.

### 2. La chiave

L'aggiornamento è cifrato. La console lo apre con una chiave che sta tra i suoi file di avvio, e il produttore pubblica quei file insieme alla parte open
source del software della console. È da lì che si prende.

1. Apri **[GNU Open Source License & GPL/LGPL Source Code](https://www.pioneerdj.com/it/support/open-source-code-distribution/gnu-open-source-license/)** e scendi fino a **XDJ-RX3**.
2. Scarica solo `pioneerdj_xdj_rx3.tar.bz2.00` (209 MB) e `pioneerdj_xdj_rx3.tar.bz2.01` (43 MB). Arrivano come due file `.zip` con nomi lunghi fatti di
   lettere e numeri.
3. Estraili tutti e due nella stessa cartella, e apri lì un terminale. Su Windows 11: clic destro nella cartella, *Apri nel terminale*.
4. Unisci le due parti ed estrai la chiave. Il secondo comando impiega fino a mezzo minuto.

   **Windows** (PowerShell)

   ```powershell
   cmd /c copy /b pioneerdj_xdj_rx3.tar.bz2.00+pioneerdj_xdj_rx3.tar.bz2.01 rx3.tar.bz2
   tar -xf rx3.tar.bz2 pioneerdj_xdj_rx3/initramfs.tar.gz
   tar -xf pioneerdj_xdj_rx3/initramfs.tar.gz initramfs/usr/local/pdj/aes256.key
   ```

   **Linux e macOS**

   ```sh
   cat pioneerdj_xdj_rx3.tar.bz2.00 pioneerdj_xdj_rx3.tar.bz2.01 > rx3.tar.bz2
   tar -xf rx3.tar.bz2 pioneerdj_xdj_rx3/initramfs.tar.gz
   tar -xf pioneerdj_xdj_rx3/initramfs.tar.gz initramfs/usr/local/pdj/aes256.key
   ```

5. La chiave è il piccolo file `aes256.key` (90 byte) in `initramfs/usr/local/pdj`. Conservala insieme al firmware; tutto il resto si può cancellare.

Se `tar` non riesce a leggere l'archivio, apri `rx3.tar.bz2` con [7-Zip](https://www.7-zip.org) e scendi nelle stesse cartelle.

> [!NOTE]
> I due file appartengono ai loro proprietari, e sei responsabile di avere il diritto di usarli. Per favore non pubblicarli qui e non chiederne copie.

## Primo avvio

<img src="docs/setup.it.webp" width="420" align="right" alt="La prima pagina: chiede l'aggiornamento del firmware e la chiave">

L'emulatore chiede i due file, una volta sola:

1. **Aggiornamento firmware 1.20**: `XDJ-RX3_v120.zip`, o il file `XDJRX3.UPD` che contiene.
2. **Chiave del firmware**: `aes256.key`.

In [Firmware e chiave](#firmware-e-chiave) c'è scritto dove prenderli. Vengono letti sul tuo computer e non ne escono. Pochi secondi dopo la console si accende.

<br clear="right">

## Uso

<p align="center"><img src="docs/window.it.webp" width="100%" alt="La finestra dell'emulatore: menu e strumenti in alto, la console, e a destra l'elenco dei comandi"></p>

- **Inserire una chiavetta**: clic su una porta USB della console, poi si sceglie una delle chiavette del computer o la cartella `USB1` o `USB2` in *Documenti/XDJ-RX3 Emulator*.
- **Espellerla**: si tiene premuto **USB STOP**, come su quella vera.
- **Mouse e tastiera**: il punto interrogativo nella barra elenca tutti i comandi.
- **Lingua**: inglese e italiano, secondo quella del computer. [Una lingua nuova è una tabella](bridge/i18n.js).

## Come funziona

Gli schermi e il suono non sono un'imitazione. Il programma che gira dentro la console vera, il *lettore* del firmware, gira anche qui, e da solo disegna, mixa
e legge le chiavette. Il compito dell'emulatore è fargli credere di essere dentro una XDJ-RX3.

<p align="center"><img src="docs/how-it-works.it.webp" width="100%" alt="L'aggiornamento e la chiave si aprono una volta e diventano il lettore del firmware, che gira nel motore, un piccolo Ubuntu. Dei sostituti di schermo, suono e pannello lo collegano al ponte. Il ponte manda schermo, suono e luci alla console disegnata, riceve tasti, fader, jog e tocco, e legge e scrive le chiavette USB."></p>

1. **Il primo avvio prepara la console.** Il file di aggiornamento viene controllato, aperto con la chiave e scompattato nella cartella dei dati dell'emulatore.
   Una dozzina di istruzioni del lettore viene cambiata, perché ha senso solo sull'hardware vero.
2. **Il motore esegue il lettore.** È un piccolo Ubuntu, uguale su ogni sistema. Il lettore è un programma Linux per processori ARM, e QEMU lo traduce per il
   processore del computer mentre gira.
3. **Dei sostituti prendono il posto delle parti che mancano.** Quando il lettore cerca un pezzo della console, trova qualcosa che risponde allo stesso modo.
4. **Il ponte lo collega a te.** Porta schermo, suono e luci alla finestra, e riporta al lettore quello che fai con il mouse e la tastiera.

| Che cosa cerca il lettore | Che cosa trova qui |
|---|---|
| **Schermo a tocco**, 1280 × 800 | Un'immagine in memoria. Il ponte manda le righe cambiate, fino a 60 volte al secondo, e riporta i tocchi. |
| **Scheda audio** | Un file che si riempie al ritmo di un orologio vero. Da lì il suono va alla scheda audio del computer. |
| **Tasti, fader, jog, luci** | La coda che riempirebbero i due microcontrollori del pannello. Qui la riempie la console disegnata, che mostra anche le luci. |
| **Porte USB** | Le tue chiavette, dietro uno strato di protezione. Il ponte copia sulla chiavetta ogni file finito e conserva l'originale, così non resta mai un file a metà. |

Intorno al motore, ogni sistema ha un programma sottile che apre la finestra e trova le chiavette:

| Sistema | Dove gira il motore |
|---|---|
| **Windows** | In WSL, come distribuzione a sé, separata dalle altre che hai |
| **Linux** | Direttamente, in un namespace suo e senza root |
| **macOS** | In una piccola macchina virtuale senza rete |

I dettagli, e come si costruisce tutto, sono in [docs/architecture.md](docs/architecture.md) (in inglese).

## Gli altri progetti

| | |
|---|---|
| **[RX3 Toolkit](https://github.com/stegilamusic/xdj-rx3-toolkit)** | Un'app per computer per la libreria musicale, gli stems e la mod, pronti su una chiavetta USB |
| **[XDJ-RX3 Mods](https://github.com/stegilamusic/xdj-rx3-mods)** | Una mod che parte dalla chiavetta: stems, lista dei brani a colonne, mix in tonalità e tema chiaro. Le sue schermate vengono da questo emulatore |

## Partecipare

Segnalazioni, traduzioni e correzioni sono benvenute: [CONTRIBUTING.md](CONTRIBUTING.md) spiega come, in inglese; si può scrivere anche in italiano.
Sono utili soprattutto le esperienze di chi lo usa su un Mac.

## Ringraziamenti

- [nanocodium/xdj-rx3-emu](https://github.com/nanocodium/xdj-rx3-emu), che ha mostrato che il lettore gira sotto QEMU e ha scritto i primi shim
- [NTSR-Division/cdj3k-emu](https://github.com/NTSR-Division/cdj3k-emu), il modello di come offrire alle persone un progetto così

## Note legali

Il nostro codice è sotto [licenza MIT](LICENSE); quello che lo accompagna è elencato in [NOTICE](NOTICE). Il progetto è indipendente: non è legato ad AlphaTheta né
approvato da essa. Pioneer DJ, rekordbox e XDJ sono marchi dei rispettivi proprietari.
