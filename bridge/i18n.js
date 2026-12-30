// i18n.js - the interface is written in English; this file translates it.
//
// To add a language, copy the `it` block, translate the right-hand side and give the block the language's two-letter code.
//   html      whole paragraphs with their markup, as they are in the page
//   text      plain strings
//   pattern   strings with moving parts ($1, $2…); the parts are translated too
// The language is the system's one, or ?lang=xx. What the page adds or changes later is translated by the observer at the end,
// so slate.html and setup.html never have to think about it.
"use strict";
const DICT = {
it: {
html: {
"Hold the <kbd>Shift</kbd> key while you use the console, or click SHIFT: it stays on until you click it again. A <b>right click</b> on a button or a pad is SHIFT and the button at once.":
  "Tieni premuto <kbd>Maiusc</kbd> e usa la console, oppure fai clic su SHIFT: resta attivo finché non lo premi di nuovo. Con il <b>tasto destro</b> su un tasto o su un pad fai SHIFT e tasto in un colpo solo.",
"Knobs, faders and jogs. With <kbd>Ctrl</kbd> knobs move slowly":
  "Manopole, fader e jog. Con <kbd>Ctrl</kbd> le manopole vanno piano",
"Keeps a button down until you release <kbd>Ctrl</kbd>":
  "Tiene giù un tasto finché non lasci <kbd>Ctrl</kbd>",
"<kbd>Ctrl</kbd> + click":
  "<kbd>Ctrl</kbd> + clic",
"<kbd>↑</kbd> <kbd>↓</kbd> <kbd>Enter</kbd>":
  "<kbd>↑</kbd> <kbd>↓</kbd> <kbd>Invio</kbd>",
"One color for each hot cue<span>This is HOT CUE COLOR in the UTILITY menu. When off, new hot cues are all green.</span>":
  "Un colore per ogni hot cue<span>È l’opzione HOT CUE COLOR del menu UTILITY. Spenta, i nuovi hot cue sono tutti verdi.</span>",
"3-band waveform<span>Every USB drive you insert starts with the 3BAND waveform. SHORTCUT on the console changes it at any time. When off, the drive’s own setting is used.</span>":
  "Forma d’onda a 3 bande<span>Ogni unità USB che inserisci parte con le onde a 3 bande (3BAND). Con SHORTCUT sulla console scegli un altro colore quando vuoi. Spenta, vale quello salvato sull’unità.</span>",
"Hot cues without waiting<span>Turns QUANTIZE off on both decks at start-up. With QUANTIZE on, a hot cue pressed during playback starts on the next beat; the button on the console turns it back on at any time.</span>":
  "Hot cue senza attesa<span>All’avvio spegne QUANTIZE sui due deck. Con QUANTIZE acceso un hot cue premuto in play parte alla battuta seguente; il tasto sulla console lo riaccende quando vuoi.</span>",
"Direct sound<span>The lowest delay: the sound card belongs to the console alone and other apps are silent while its sound is on. When off, the card is shared and the delay is a little longer.</span><span id=\"o-di-now\"></span>":
  "Suono diretto<span>Il ritardo più basso: la scheda audio è solo della console e le altre app non si sentono finché il suono è acceso. Spento, la scheda resta condivisa e il ritardo cresce un po’.</span><span id=\"o-di-now\"></span>",
"Sound on at start-up<span>When off, it starts when you press the volume icon.</span>":
  "Suono acceso all’avvio<span>Se lo spegni, parte quando premi l’icona del volume.</span>",
"Hot cues, memory cues, history, settings and recordings are saved to the drive or to the folder, as on the real console. Before a file is changed, the original is kept in the <kbd>Backups</kbd> folder of the emulator. Unplug a drive only after ejecting it with USB STOP.":
  "Hot cue, memory cue, cronologia, impostazioni e registrazioni si salvano sulla chiavetta o nella cartella, come sulla console vera. Prima di cambiare un file, l’originale viene messo da parte in <kbd>work\\usb-copie</kbd>. Togli la chiavetta dal PC solo dopo averla espulsa con USB STOP.",
"Emulator of the console, running its original firmware 1.20.<br><br>Not affiliated with or endorsed by AlphaTheta. Trademarks belong to their owners. No firmware is included.":
  "Emulatore della console, con il firmware 1.20 originale.<br><br>Progetto personale: i marchi sono dei loro proprietari.",
},
text: {
"The music stops and the decks are emptied. The console is ready again in about 10 seconds, with the same USB drives.": "La musica si ferma e i deck si svuotano. In circa 10 secondi la console è di nuovo pronta, con le stesse USB inserite.",
"A dash before a label means “press and hold”, two dots “press twice”.": "Una lineetta davanti alla scritta vuol dire «tieni premuto», due punti «premi due volte».",
"The sound goes straight to the sound card: other apps are silent while the console plays": "Il suono va diretto alla scheda: le altre app non si sentono finché la console suona",
"Playing from this window. Direct sound needs the Windows app.": "Ora suona questa finestra. Il suono diretto c’è solo nell’applicazione per Windows.",
"The button on the rear edge, above MIC, switches the console on and off": "Il pulsante sul bordo posteriore, sopra MIC, accende e spegne la console",
"Hold until the port’s lamp goes out: the drive is ejected": "Tieni premuto finché la spia della porta si spegne: la chiavetta esce",
"Choose what to insert: a drive of the computer or the emulator’s folder": "Sceglie cosa inserire: un’unità del PC o la cartella dell’emulatore",
"Zooms the waveforms, scrolls the lists: like turning the selector": "Sulle onde fa lo zoom, nelle liste scorre: come girare il selettore",
"Changes are written while you play; ejecting writes the last ones.": "I cambiamenti si salvano mentre suoni; espellendo si salvano gli ultimi.",
"on the console it acts before the firmware: there is no microphone here": "sulla console agisce prima del firmware: qui non c'è un microfono",
"The music stops and the decks are emptied. The USB drives stay in.": "La musica si ferma e i deck si svuotano. Le USB restano inserite.",
"No USB drive connected to the computer. Plug one in and it will appear here.": "Nessuna unità USB collegata al PC. Collegane una e comparirà qui.",
"The console is off. The power button is at the back, above MIC": "La console è spenta. Si accende dal pulsante dietro, sopra MIC",
"The recording in progress stops and may be lost.": "La registrazione in corso si interrompe e può andare persa.",
"Off: press to switch on, ready in about 10 seconds": "Spenta: premi per accendere, è pronta dopo circa 10 secondi",
"Round trip of a command to the emulator": "Tempo di andata e ritorno di un comando fino all’emulatore",
"LOOP IN or LOOP OUT during a loop, then turn the jog": "LOOP IN o LOOP OUT con il loop attivo, poi gira il jog",
"Frames per second of the console’s screen": "Fotogrammi al secondo dello schermo della console",
"Sound delay, sound card included": "Ritardo del suono, scheda audio del PC compresa",
"AUTO: Beat FX follows the track’s BPM again": "AUTO: i BPM di Beat FX tornano quelli del brano",
"Hold BEAT SYNC, or press LOAD twice": "Tieni premuto BEAT SYNC, o premi due volte LOAD",
"Listening volume: drag or scroll": "Volume di ascolto: trascina o usa la rotella",
"Hold MENU; press MENU again to leave": "Tieni premuto MENU; MENU di nuovo per uscire",
"Where the sound goes: open the settings": "Da dove esce il suono: apri le impostazioni",
"Returns a knob or fader to its starting position": "Riporta manopola o fader al valore iniziale",
"The firmware has stopped: switch off and on again": "Il firmware si è chiuso: spegni e riaccendi",
"The CUE/LOOP CALL arrows during a loop": "Le frecce CUE/LOOP CALL con il loop attivo",
"The music stops and the console is switched off.": "La musica si ferma e la console si spegne.",
"Press F11 to leave full screen": "Premi F11 per uscire dallo schermo intero",
"Restart the emulator.": "Riavvia l’emulatore con lab.ps1 live.",
"The console is recording": "Registrazione in corso sulla console",
"Picture saved in the Downloads folder": "Foto salvata nella cartella Download",
"GATE CUE: plays while you hold the pad": "GATE CUE: suona finché tieni il pad",
"RELEASE FX: brake, spin, echo out": "RELEASE FX: freno, spin, echo out",
"Screen not available, trying again…": "Schermo non disponibile, riprovo…",
"Knobs, faders, selector and jogs": "Manopole, fader, selettore e jog",
" (direct use did not work)": " (l’uso diretto non è riuscito)",
"Deletes that pad’s hot cue": "Cancella l’hot cue di quel pad",
"In the emulator’s folder": "Nella cartella dell’emulatore",
"Save a picture of the screen": "Salva una foto dello schermo",
"BEAT LOOP 2, other lengths": "BEAT LOOP 2, altre lunghezze",
"Selector: scroll and confirm": "Selettore: scorri e conferma",
"Starting: press to switch off": "In avvio: premi per spegnere",
"Close and reopen the emulator.": "Chiudi e riapri l’emulatore.",
"Connecting to the emulator…": "Collegamento all’emulatore…",
"Other labels on the console": "Altre scritte sulla console",
"About the emulator": "Informazioni sull’emulatore",
"Enlarge the screen (Z)": "Ingrandisci lo schermo (Z)",
"shared with other apps": "condivisa con le altre app",
"PLAY/PAUSE of deck 1 and 2": "PLAY/PAUSE del deck 1 e 2",
"Straight to the sound card": "Diretto alla scheda audio",
"SHIFT and second functions": "SHIFT e seconde funzioni",
"BEAT JUMP 2, other jumps": "BEAT JUMP 2, altri salti",
"Console power": "Accensione della console",
"empty, click to insert": "vuota, clic per inserire",
"Enlarge the screen": "Ingrandisci lo schermo",
"Firmware log": "Registro del firmware",
"Hold LOOP IN": "Tieni premuto LOOP IN",
"Hold HOT CUE": "Tieni premuto HOT CUE",
"Click a USB port": "Clic su una porta USB",
"Wheel over the screen": "Rotella sullo schermo",
"Restart the console?": "Riavviare la console?",
"Close the emulator?": "Chiudere l’emulatore?",
"Firmware screen": "Schermo del firmware",
"Full screen (F11)": "Schermo intero (F11)",
"The console is starting…": "Avvio della console…",
"Switch the console off?": "Spegnere la console?",
"Restart the console…": "Riavvia la console…",
"Output to listen to": "Uscita da ascoltare",
"for the console alone": "solo per la console",
"Share the card": "Condividi la scheda",
"Restart the console": "Riavvia la console",
"CUE of deck 1 and 2": "CUE del deck 1 e 2",
"Switch the console on": "Accendi la console",
"Close the emulator": "Chiudi l’emulatore",
"Enlarged screen": "Schermo ingrandito",
"Drives to insert": "Unità da inserire",
"Listening volume": "Volume di ascolto",
"Switch the console off": "Spegni la console",
"Listen to the master": "Ascolta il master",
"Listen to the phones": "Ascolta le cuffie",
"Turn the sound on": "Accendi il suono",
"XDJ-RX3 console": "Console XDJ-RX3",
"Controls and SHIFT": "Comandi e SHIFT",
"Turn the sound off": "Spegni il suono",
"Full screen": "Schermo intero",
"Screen off": "Schermo spento",
"Connecting…": "Collegamento…",
"Settings": "Impostazioni",
"sharp cut": "taglio netto",
"Sound on": "Suono acceso",
"Sound off": "Suono spento",
"Double click": "Doppio clic",
"Switched off": "Spenta",
"TAP (with SHIFT: AUTO)": "TAP (con SHIFT: AUTO)",
"Running": "In funzione",
"View": "Visualizza",
"Disconnected": "Scollegata",
"USB drives": "Unità USB",
"Shared": "Condiviso",
"Drag": "Trascina",
"Keyboard": "Tastiera",
"Starting": "In avvio",
"Controls": "Comandi",
"Wheel": "Rotella",
"Cancel": "Annulla",
"Direct": "Diretto",
"Phones": "Cuffie",
"Close": "Chiudi",
"Help": "Aiuto",
"Stopped": "Ferma",
"Sound": "Suono",
"Muted": "Muto",
"Quit": "Esci",
"rekordbox changed it while it was inserted: nothing is written, to keep it safe. Eject it and insert it again": "rekordbox l’ha cambiata mentre era inserita: per non rovinarla non ci scrivo. Espellila e reinseriscila",
"error: unplugged before everything was saved. Insert it again to finish": "errore: tolta prima di finire di salvare. Reinseriscila e finisco",
"the computer did not hand over the drive in time": "il computer non ha dato l’unità in tempo",
"this drive is already in the other port": "questa unità è già nell’altra presa",
"a program on the computer is using it": "un programma del computer la sta usando",
"the drive is no longer there": "l’unità non c’è più",
"it is write-protected": "è protetta da scrittura",
"waiting for the console…": "aspetta la console…",
"starting the mod…": "avvio la mod…",
"Running with the mod": "In funzione con la mod",
"There is a mod on the USB drive: the console starts again with it": "Sulla chiavetta c’è una mod: la console riparte con la mod",
"The mod is on. It stays on until you switch the console off": "Mod attiva. Resta attiva finché non spegni la console",
"SHIFT was held down": "SHIFT era premuto",
"there is another drive in the other port": "c’è un’altra unità nell’altra presa. Toglila e reinserisci questa",
"the player has quit": "il programma della console si è chiuso",
"the program on the drive refused": "il programma sulla chiavetta si è rifiutato. Il motivo può essere nella cartella RX3_RUNTIME",
"it is not for this console": "non è per questa console",
"it is too large": "è troppo grande",
"saving to the drive…": "salvo sull’unità…",
"copying the tracks…": "copio i brani…",
"unplugged": "tolta prima",
"it does not answer": "non risponde",
"ejecting…": "espulsione…",
"reading it…": "la leggo…",
"queued…": "in coda…",
"inserted": "inserita",
"ejected": "espulsa",
"it is full": "è piena",
"Screen": "Schermo",
"Commands": "Comandi",
"Selector: scroll or drag to move through the lists and zoom the waveforms, click to confirm": "Selettore: rotella o trascina per scorrere le liste e fare lo zoom delle onde, clic per confermare",
"The computer’s USB drives cannot be reached. Close and reopen the emulator.": "Le unità USB del computer non sono raggiungibili. Chiudi e riapri l’emulatore.",
"The computer’s USB drives cannot be reached. Restart the emulator.": "Le unità USB del computer non sono raggiungibili. Riavvia l’emulatore.",
"shared with other apps (direct use did not work)": "condivisa con le altre app (l’uso diretto non è riuscito)",
"just now": "da meno di un minuto",
"another app is using the sound card exclusively": "un’altra app sta usando la scheda audio da sola",
"Windows does not allow exclusive use of this card": "Windows non permette l’uso esclusivo di questa scheda",
"ASIO driver not available": "driver ASIO non disponibile",
"the ASIO driver does not start": "il driver ASIO non parte",
"the sound card does not answer": "la scheda audio non risponde",
"the ASIO driver refuses a short buffer": "il driver ASIO non accetta un buffer corto",
"the ASIO driver uses an unknown format": "il driver ASIO ha un formato non previsto",
"the sound card does not open": "la scheda audio non si apre",
"the card refuses exclusive use": "la scheda non accetta l’uso esclusivo",
"exclusive use did not work": "uso esclusivo non riuscito",
"the sound card does not start": "la scheda audio non parte",
"the sound card has changed": "la scheda audio è cambiata",
"there is no sound output in Windows": "nessuna uscita audio in Windows",
"Set up the console": "Prepara la console",
"The emulator runs the console’s own firmware, which cannot be included. Choose the two files once: they are read on this computer and never leave it.": "L’emulatore fa girare il firmware originale della console, che non può essere incluso. Scegli i due file una volta sola: vengono letti su questo computer e non ne escono.",
"Firmware update 1.20": "Aggiornamento firmware 1.20",
"XDJRX3.UPD, or the .zip downloaded from the manufacturer’s support site": "XDJRX3.UPD, oppure lo .zip scaricato dal sito di assistenza del produttore",
"Firmware key": "Chiave del firmware",
"The text file with the key that opens the update, usually aes256.key": "Il file di testo con la chiave che apre l’aggiornamento, di solito aes256.key",
"Choose file": "Scegli il file",
"Prepare the console": "Prepara la console",
"Progress": "Avanzamento",
"This is not an XDJ-RX3 update. Choose XDJRX3.UPD or the .zip that contains it.": "Non è un aggiornamento dell’XDJ-RX3. Scegli XDJRX3.UPD o lo .zip che lo contiene.",
"The file is incomplete or damaged. Download it again.": "Il file è incompleto o rovinato. Scaricalo di nuovo.",
"The emulator works with version 1.20 of the firmware.": "L’emulatore funziona con la versione 1.20 del firmware.",
"This is not a key file. The key is a line of at least 31 characters.": "Non è un file di chiave. La chiave è una riga di almeno 31 caratteri.",
"This key does not open the update. Choose another key file.": "Questa chiave non apre l’aggiornamento. Scegli un altro file di chiave.",
"There is not enough free space on the disk.": "Non c’è abbastanza spazio libero sul disco.",
"Reading the update…": "Leggo l’aggiornamento…",
"Opening the update…": "Apro l’aggiornamento…",
"Unpacking the console…": "Estraggo la console…",
"Getting the console ready…": "Preparo la console…",
"Reading the file…": "Leggo il file…",
},
pattern: [
["SHIFT deck $1: click to lock or unlock it, hold to use it on the fly", "SHIFT deck $1: clic per bloccarlo o sbloccarlo, tieni premuto per usarlo al volo"],
["This is version $1. The emulator works with version 1.20.", "Questa è la versione $1. L’emulatore funziona con la versione 1.20."],
["$1: reads back different from what was written", "$1: riletto diverso da come l'ho scritto"],
["$1: $2 test tracks. Hold USB STOP to eject it", "$1: $2 brani di prova. Per toglierla tieni premuto USB STOP"],
["$1: $2 tracks, $3. Hold USB STOP to eject it", "$1: $2 brani, $3. Per toglierla tieni premuto USB STOP"],
["$1: $2 track, $3. Hold USB STOP to eject it", "$1: $2 brano, $3. Per toglierla tieni premuto USB STOP"],
["$1: $2 tracks. Hold USB STOP to eject it", "$1: $2 brani. Per toglierla tieni premuto USB STOP"],
["$1: $2 track. Hold USB STOP to eject it", "$1: $2 brano. Per toglierla tieni premuto USB STOP"],
["USB STOP $1: hold to eject the drive", "USB STOP $1: tieni premuto per togliere la chiavetta"],
["Listening volume $1%: drag or scroll", "Volume di ascolto $1%: trascina o usa la rotella"],
["error: not everything was saved: $1", "errore: non tutto è stato salvato: $1"],
["Switched on $1: press to switch off", "Accesa $1: premi per spegnere"],
["$1: hold USB STOP to eject it", "$1: per toglierla tieni premuto USB STOP"],
["Playing from this window: $1.", "Ora suona il browser: $1."],
["$1 connected to the computer", "$1 collegata al computer"],
["The mod was not started: $1", "La mod non è partita: $1"],
["$1 unplugged: USB $2 is empty", "$1 tolta dal PC: USB $2 è vuota"],
["Something went wrong: $1", "Qualcosa è andato storto: $1"],
["$1. Click to remove it", "$1. Clic per toglierla"],
["USB $1, cannot save: $2", "USB $1, non riesco a salvare: $2"],
["Insert into USB $1…", "Inserisci in USB $1…"],
["Insert into USB $1", "Inserisci in USB $1"],
["$1: not attached: $2", "$1: non agganciata: $2"],
["Channel $1 input", "Ingresso canale $1"],
["Channel $1 fader", "Fader canale $1"],
["Playing on $1, $2.", "Ora: $1, $2."],
["Eject USB $1 ($2)", "Espelli USB $1 ($2)"],
["attaching $1…", "aggancio $1…"],
["$1 h $2 min ago", "da $1 h e $2 min"],
["Folder USB$1", "Cartella usb$1"],
["$1 channel $2", "$1 canale $2"],
["$1 min ago", "da $1 min"],
["error: $1", "errore: $1"],
["USB $1: $2", "USB $1: $2"],
["$1 (0x$2)", "$1 (0x$2)"],
]}
};

const LANG = [new URLSearchParams(location.search).get("lang"), ...navigator.languages].map(l => (l || "").slice(0, 2).toLowerCase()).find(l => l === "en" || DICT[l]) || "en";
const LOCALE = navigator.languages.find(l => l.slice(0, 2).toLowerCase() === LANG) || LANG;
const TR = (() => {
  const d = DICT[LANG];
  if (!d) return s => s;
  const rules = d.pattern.map(([from, to]) => [new RegExp("^" + from.replace(/[.*+?^()|[\]{}\\]/g, "\\$&").replace(/\$\d/g, "(.+?)") + "$", "s"), to]);
  const tr = (s, depth = 0) => {
    const key = s.trim();
    if (!key) return s;
    if (Object.hasOwn(d.text, key)) return s.replace(key, () => d.text[key]);
    if (depth < 3) for (const [re, to] of rules) { const m = re.exec(key); if (m) return s.replace(key, () => to.replace(/\$(\d)/g, (_, n) => tr(m[n], depth + 1))); }
    return s;
  };
  const ATTRS = ["data-tip", "aria-label", "title", "placeholder"], SKIP = "#log, script, style, svg text, [translate=no]";      // the labels printed on the console stay as they are
  const attr = (e, a) => { const v = e.getAttribute(a); if (!v) return; const t = tr(v); if (t !== v) e.setAttribute(a, t); };
  const text = n => { if (n.parentElement?.closest(SKIP)) return; const t = tr(n.data); if (t !== n.data) n.data = t; };
  const tree = root => {
    if (root.nodeType === 3) return text(root);
    if (root.nodeType !== 1) return;
    for (const e of [root, ...root.querySelectorAll("*")]) {
      if (e.matches("p, div, dt, dd") && Object.hasOwn(d.html, e.innerHTML)) e.innerHTML = d.html[e.innerHTML];
      for (const a of ATTRS) attr(e, a);
    }
    for (let w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT), n; n = w.nextNode();) text(n);
  };
  document.documentElement.lang = LANG;
  tree(document.documentElement);
  new MutationObserver(list => {
    for (const m of list) if (m.type === "childList") m.addedNodes.forEach(tree); else if (m.type === "characterData") text(m.target); else attr(m.target, m.attributeName);
  }).observe(document.documentElement, { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: ATTRS });
  return tr;
})();
