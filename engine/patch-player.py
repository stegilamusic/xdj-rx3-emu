#!/usr/bin/env python3
"""patch-player.py - makes rbp-pi, the player patched for the emulation, from the rbp of firmware 1.20.

Before writing it checks the hash of rbp and the original instruction at each site: if anything is not as expected it stops without
producing anything. The original rbp is not touched. The sites up to 0x3c6654 are those found by the Rx3-flx4 project on version 1.19.

  0x10284   bl user_space_rtc_init      -> nop  (no hardware timer to map)
  0x4234c   user_space_rtc_init         -> rx3_clock (shims/rx3-clock.c)
  0x42318   v2_get_cycles               -> b rx3_clock
  0x42330   sched_clock                 -> rx3_clock * 333 (ns, 64 bits)
  0x443454  DirectFB option "quiet"     -> "debug" (verbose DirectFB log)
  0x28ac8   common::GpioManager::run()  -> bx lr (no GPIO interrupts)
  0x3c6654  bl SystemStats::board_is_rev -> mov r0,#1 (an audio profile that exists)
  0x1a6844, 0x1a6918  DS_HW_UpdateScreen: the pause between frames goes from 16.0 to 12.3 ms. It counts from when the previous frame is
            already on the screen: here, with the processor doing the copy, a turn lasted ~17.1 ms (58.5 fps). The exact pace is given
            by the pretended vsync of shims/rx3-frame.c, which must find the firmware already waiting.
  0x81c6c   SyncInfoMgr::updateMasterState: a mistake in the original firmware. When no deck is MASTER (at every start) it clears entry
            -1 of the BEAT SYNC table, that is, it writes three -1 into the memory before it (112, 72 and 36 bytes before). Here the
            threads start in a varying order and now and then a piece of DirectFB is there: the player quit while starting. The jump now
            goes straight to the end of the function: that write was of no use.
  0x2be24c  Reception::notifyCueFrameInfo: a race between two threads. When an empty HOT CUE pad is pressed, the audio engine saves the
            hot cue reading its colour from the pad, but the interface's thread writes that colour: if it comes later, a hot cue without
            a colour goes into the file (about 1 in 3 after switching on) and is green when the track is loaded again. The reading now
            goes through HOTCUE_COLOR (placed in GpioManager::run, which no longer runs): if the pad is new, it first has the firmware's
            own function assign the colour, the same one the interface calls right after. Colours already in the track do not change.

Usage: patch-player.py <rbp> <rx3-clock.bin> <rbp-pi> [words]
words: the same changes one by one (address, before, after), for shims/rx3-guest.c
"""
import hashlib, pathlib, struct, sys

RBP_120_SHA256 = "3f0a1a9c4d107fcb856eb59bd77b39139b239b111f431d40d11b5c7e66dffddb"
BASE = 0x8000          # first PT_LOAD: vaddr 0x8000 at offset 0
CLOCK_ROOM = 0x88      # size of user_space_rtc_init
HOTCUE_COLOR = 0x28ad0 # inside GpioManager::run (0x28ac8..0x28b70), which now returns at once

src, clk, dst = (pathlib.Path(a) for a in sys.argv[1:4])
b = bytearray(src.read_bytes())
h = hashlib.sha256(b).hexdigest()
if h != RBP_120_SHA256:
    sys.exit(f"unexpected rbp (sha256 {h}): this patch is only for the rbp of 1.20")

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
    0x81c58:  0xe5902024,                        # ldr r2, [r0, #36]   (no MASTER: deck = -1)
    0x81c6c:  branch(0x81c6c, 0x81a24),          # b 81a24             -> writes into entry -1
    0x81a4c:  0xe28dd014,                        # add sp, sp, #20     (end of the function)
    0x2be24c: branch(0x2be24c, 0x2f37dc, True),  # bl Player::getHotCueColorRgb
    0x2f37dc: 0xe2511001,                        # subs r1, r1, #1
    0x2fbdd4: 0xe92d4038,                        # push {r3, r4, r5, lr}  (Player::updateOwnSavingHotCueLedColor)
    0x28b70:  0xe2400014,                        # sub r0, r0, #20     (the function after GpioManager::run)
}
bad = [f"{a:#x}: found {word(a):#010x}, expected {v:#010x}" for a, v in expect.items() if word(a) != v]
if bytes(b[0x443454 - BASE:0x443454 - BASE + 6]) != b"quiet\0":
    bad.append("0x443454: no string 'quiet'")
if bad:
    sys.exit("the original instructions are different, nothing was patched:\n  " + "\n  ".join(bad))

code = clk.read_bytes()
if len(code) > CLOCK_ROOM:
    sys.exit(f"rx3-clock.bin is too large ({len(code)} > {CLOCK_ROOM} bytes)")

words(0x10284, 0xe320f000)                                   # nop
put(0x4234c, code + b"\0" * (CLOCK_ROOM - len(code)))        # rx3_clock
words(0x42318, branch(0x42318, 0x4234c))                     # b rx3_clock
words(0x42330, 0xe92d4010, branch(0x42334, 0x4234c, True),   # push {r4,lr}; bl rx3_clock
      0xe300314d, 0xe0810390, 0xe8bd8010)                    # movw r3,#333; umull r0,r1,r0,r3; pop {r4,pc}
put(0x443454, b"debug\0")
words(0x28ac8, 0xe12fff1e)                                   # bx lr
words(0x3c6654, 0xe3a00001)                                  # mov r0, #1
words(0x1a6844, 0xe3530a03)                                  # cmp r3, #12288
words(0x1a6918, 0xe2630a03)                                  # rsb r0, r3, #12288
words(0x81c6c, branch(0x81c6c, 0x81a4c))                     # b 81a4c: no entry -1

GET, OWN, T = 0x2f37dc, 0x2fbdd4, HOTCUE_COLOR               # r0 = Player, r1 = hot cue 1..8 -> colour in r0
words(T, 0xe59034b4,                                         # ldr r3, [r0, #1204]    how many pads
      0xe1510003,                                            # cmp r1, r3
      0xca000000 | branch(T + 8, GET) & 0xffffff,            # bgt GET
      0xe59034ac,                                            # ldr r3, [r0, #1196]    table of the pads
      0xe0833101,                                            # add r3, r3, r1, lsl #2
      0xe5133004,                                            # ldr r3, [r3, #-4]      the pad
      0xe5d3202e,                                            # ldrb r2, [r3, #46]     1 = colour taken from the track
      0xe3520000,                                            # cmp r2, #0
      0x1a000000 | branch(T + 32, GET) & 0xffffff,           # bne GET
      0xe5932024,                                            # ldr r2, [r3, #36]      0 = pad still empty
      0xe3520000,                                            # cmp r2, #0
      0x0a000000 | branch(T + 44, T + 72) & 0xffffff,        # beq new
      0xe5d32035, 0xe5d3c036, 0xe5d33037,                    # ldrb r2, ip, r3 = [r3, #53..55]   the pad's colour
      0xe182200c, 0xe1922003,                                # orr r2, r2, ip; orrs r2, r2, r3
      0x1a000000 | branch(T + 68, GET) & 0xffffff,           # bne GET
      0xe92d4013,                                            # new: push {r0, r1, r4, lr}
      0xe5d0221d, 0xe7e02352,                                # ldrb r2, [r0, #541]; ubfx r2, r2, #6, #1
      branch(T + 84, OWN, True),                             # bl OWN
      0xe8bd4013,                                            # pop {r0, r1, r4, lr}
      branch(T + 92, GET))                                   # b GET
words(0x2be24c, branch(0x2be24c, T, True))                   # bl HOTCUE_COLOR

dst.write_bytes(b)
if len(sys.argv) > 4:
    old, n = src.read_bytes(), len(b) // 4
    pairs = zip(struct.unpack_from(f"<{n}I", old), struct.unpack_from(f"<{n}I", b))
    pathlib.Path(sys.argv[4]).write_bytes(b"".join(struct.pack("<3I", BASE + i * 4, o, w) for i, (o, w) in enumerate(pairs) if o != w))
dst.chmod(0o755)
print(f"{dst} written ({len(b)} bytes), clock {len(code)} bytes, sha256 {hashlib.sha256(b).hexdigest()}")
