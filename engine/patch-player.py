#!/usr/bin/env python3
"""patch-player.py - crea rbp-pi (player patchato per l'emulazione) dal rbp 1.20.

Stesse modifiche del patch-player.py di Rx3-flx4 (1.19), verificate sul 1.20: il
binario ha lo stesso layout in tutti i siti. Prima di scrivere controlla l'hash
del rbp e l'istruzione originale in ogni sito: se qualcosa non torna si ferma
senza produrre nulla. Il rbp originale non viene toccato.

  0x10284   bl user_space_rtc_init      -> nop  (niente mappatura timer hw)
  0x4234c   user_space_rtc_init         -> rx3_clock (shims/rx3-clock.c)
  0x42318   v2_get_cycles               -> b rx3_clock
  0x42330   sched_clock                 -> rx3_clock * 333 (ns, 64 bit)
  0x443454  opzione DirectFB "quiet"    -> "debug" (log DirectFB verboso)
  0x1a3ab8  layer DSPF_RGB16 (0x00200801) -> DSPF_RGB32 (0x00400c03)
  0x28ac8   common::GpioManager::run()  -> bx lr (niente interrupt GPIO)
  0x3c6654  bl SystemStats::board_is_rev -> mov r0,#1 (profilo audio esistente)
  0x1a6844, 0x1a6918  DS_HW_UpdateScreen: pausa tra i fotogrammi da 16,0 a 12,3 ms. Il conto parte da quando il fotogramma
            prima e' gia' sullo schermo: qui, con la copia fatta dal processore, il giro durava ~17,1 ms (58,5 fps). Il ritmo
            esatto lo da' il vsync finto di shims/rx3-frame.c, che deve trovare il firmware gia' in attesa.
  0x81c6c   SyncInfoMgr::updateMasterState: errore del firmware originale. Quando nessun deck e' MASTER (succede a ogni accensione)
            azzera la voce -1 della tabella BEAT SYNC, cioe' scrive tre -1 nella memoria che la precede (112, 72 e 36 byte prima).
            Qui i thread partono in ordine variabile e ogni tanto li' c'e' un pezzo di DirectFB: il player si chiudeva all'avvio.
            Il salto va ora dritto all'uscita della funzione: quella scrittura non serviva a niente.
  0x2be24c  Reception::notifyCueFrameInfo: gara fra due thread. Premuto un tasto HOT CUE vuoto, il motore audio salva l'hot cue
            leggendone il colore dal tasto, ma quel colore lo scrive il thread dell'interfaccia: se arriva dopo, nel file va un
            hot cue senza colore (dopo l'accensione circa 1 su 3) e al ricarico del brano torna verde. La lettura passa ora da
            HOTCUE_COLOR (messa in GpioManager::run, che non gira piu'): se il tasto e' nuovo, prima fa assegnare il colore alla
            funzione del firmware, la stessa che l'interfaccia chiama subito dopo. I colori degli hot cue gia' nel brano non cambiano.

Uso: patch-player.py <rbp> <rx3-clock.bin> <rbp-pi>
"""
import hashlib, pathlib, struct, sys

RBP_120_SHA256 = "3f0a1a9c4d107fcb856eb59bd77b39139b239b111f431d40d11b5c7e66dffddb"
BASE = 0x8000          # primo PT_LOAD: vaddr 0x8000 a offset 0
CLOCK_ROOM = 0x88      # dimensione di user_space_rtc_init
HOTCUE_COLOR = 0x28ad0 # dentro GpioManager::run (0x28ac8..0x28b70), che ora esce subito

src, clk, dst = (pathlib.Path(a) for a in sys.argv[1:4])
b = bytearray(src.read_bytes())
h = hashlib.sha256(b).hexdigest()
if h != RBP_120_SHA256:
    sys.exit(f"rbp inatteso (sha256 {h}): questa patch vale solo per il rbp 1.20")

def word(a): return struct.unpack_from("<I", b, a - BASE)[0]
def put(a, data): b[a - BASE:a - BASE + len(data)] = data
def words(a, *v): put(a, struct.pack("<" + "I" * len(v), *v))
def branch(a, t, link=False): return (0xeb000000 if link else 0xea000000) | (((t - a - 8) // 4) & 0xffffff)

expect = {
    0x10284:  branch(0x10284, 0x4234c, True),    # bl user_space_rtc_init
    0x4234c:  0xe92d4010,                        # push {r4, lr}
    0x42318:  0xe30932d0,                        # movw r3, #0x92d0 (_rtc_addr)
    0x42330:  0xe30932d0,                        # movw r3, #0x92d0 (_rtc_addr)
    0x1a3ab8: 0xe3003801,                        # movw r3, #0x0801
    0x1a3ac0: 0xe3403020,                        # movt r3, #0x0020  -> DSPF_RGB16
    0x28ac8:  0xe92d4030,                        # push {r4, r5, lr}
    0x3c6654: branch(0x3c6654, 0x3c3134, True),  # bl board_is_rev
    0x1a6844: 0xe3530dfa,                        # cmp r3, #16000
    0x1a6918: 0xe2630dfa,                        # rsb r0, r3, #16000
    0x81c58:  0xe5902024,                        # ldr r2, [r0, #36]   (nessun MASTER: deck = -1)
    0x81c6c:  branch(0x81c6c, 0x81a24),          # b 81a24             -> scrive nella voce -1
    0x81a4c:  0xe28dd014,                        # add sp, sp, #20     (uscita della funzione)
    0x2be24c: branch(0x2be24c, 0x2f37dc, True),  # bl Player::getHotCueColorRgb
    0x2f37dc: 0xe2511001,                        # subs r1, r1, #1
    0x2fbdd4: 0xe92d4038,                        # push {r3, r4, r5, lr}  (Player::updateOwnSavingHotCueLedColor)
    0x28b70:  0xe2400014,                        # sub r0, r0, #20     (la funzione dopo GpioManager::run)
}
bad = [f"{a:#x}: trovato {word(a):#010x}, atteso {v:#010x}" for a, v in expect.items() if word(a) != v]
if bytes(b[0x443454 - BASE:0x443454 - BASE + 6]) != b"quiet\0":
    bad.append("0x443454: stringa 'quiet' assente")
if bad:
    sys.exit("istruzioni originali diverse, patch annullata:\n  " + "\n  ".join(bad))

code = clk.read_bytes()
if len(code) > CLOCK_ROOM:
    sys.exit(f"rx3-clock.bin troppo grande ({len(code)} > {CLOCK_ROOM} byte)")

words(0x10284, 0xe320f000)                                   # nop
put(0x4234c, code + b"\0" * (CLOCK_ROOM - len(code)))        # rx3_clock
words(0x42318, branch(0x42318, 0x4234c))                     # b rx3_clock
words(0x42330, 0xe92d4010, branch(0x42334, 0x4234c, True),   # push {r4,lr}; bl rx3_clock
      0xe300314d, 0xe0810390, 0xe8bd8010)                    # movw r3,#333; umull r0,r1,r0,r3; pop {r4,pc}
put(0x443454, b"debug\0")
words(0x1a3ab8, 0xe3003c03)                                  # movw r3, #0x0c03
words(0x1a3ac0, 0xe3403040)                                  # movt r3, #0x0040 -> DSPF_RGB32
words(0x28ac8, 0xe12fff1e)                                   # bx lr
words(0x3c6654, 0xe3a00001)                                  # mov r0, #1
words(0x1a6844, 0xe3530a03)                                  # cmp r3, #12288
words(0x1a6918, 0xe2630a03)                                  # rsb r0, r3, #12288
words(0x81c6c, branch(0x81c6c, 0x81a4c))                     # b 81a4c: niente voce -1

GET, OWN, T = 0x2f37dc, 0x2fbdd4, HOTCUE_COLOR               # r0 = Player, r1 = hot cue 1..8 -> colore in r0
words(T, 0xe59034b4,                                         # ldr r3, [r0, #1204]    quanti tasti
      0xe1510003,                                            # cmp r1, r3
      0xca000000 | branch(T + 8, GET) & 0xffffff,            # bgt GET
      0xe59034ac,                                            # ldr r3, [r0, #1196]    tabella dei tasti
      0xe0833101,                                            # add r3, r3, r1, lsl #2
      0xe5133004,                                            # ldr r3, [r3, #-4]      il tasto
      0xe5d3202e,                                            # ldrb r2, [r3, #46]     1 = colore preso dal brano
      0xe3520000,                                            # cmp r2, #0
      0x1a000000 | branch(T + 32, GET) & 0xffffff,           # bne GET
      0xe5932024,                                            # ldr r2, [r3, #36]      0 = tasto ancora vuoto
      0xe3520000,                                            # cmp r2, #0
      0x0a000000 | branch(T + 44, T + 72) & 0xffffff,        # beq nuovo
      0xe5d32035, 0xe5d3c036, 0xe5d33037,                    # ldrb r2, ip, r3 = [r3, #53..55]   colore del tasto
      0xe182200c, 0xe1922003,                                # orr r2, r2, ip; orrs r2, r2, r3
      0x1a000000 | branch(T + 68, GET) & 0xffffff,           # bne GET
      0xe92d4013,                                            # nuovo: push {r0, r1, r4, lr}
      0xe5d0221d, 0xe7e02352,                                # ldrb r2, [r0, #541]; ubfx r2, r2, #6, #1
      branch(T + 84, OWN, True),                             # bl OWN
      0xe8bd4013,                                            # pop {r0, r1, r4, lr}
      branch(T + 92, GET))                                   # b GET
words(0x2be24c, branch(0x2be24c, T, True))                   # bl HOTCUE_COLOR

dst.write_bytes(b)
dst.chmod(0o755)
print(f"{dst} scritto ({len(b)} byte), clock {len(code)} byte, sha256 {hashlib.sha256(b).hexdigest()}")
