/* rx3-fw120.h - where things are inside the player (`rbp`) of firmware 1.20. The binary is not position independent and keeps
 * its C++ symbols, so these are plain addresses. engine/patch-player.py checks the SHA-256 of the binary before anything runs:
 * with another version nothing here would be true. */
#ifndef RX3_FW120_H
#define RX3_FW120_H

#define FN(address, type, ...) ((type (*)(__VA_ARGS__))(address))
#define PTR(address) (*(void *volatile *)(address))

/* Keys and knobs: the queue the two panel processors feed on the real console */
#define fw_root            PTR(0x026867c0)                                     /* +0x64: the key manager, once it exists */
#define fw_open_input      FN(0x0037c8d8, void, void *, int)                   /* (manager, bits): the panel processors are ready */
#define fw_send_key        FN(0x0037ad64, void, void *, int, int, int, long, float, long)   /* manager, key, op, channel, value, analog, extra */

/* Audio engine, djengine::DjEngineIF: the calls ignore `this` and use the global one */
#define fw_engine          PTR(0x011493c0)
#define fw_set_xf_assign   FN(0x0004cc0c, void, void *, int, int)              /* mixer input, 0 thru / 1 A / 2 B */
#define fw_set_route       FN(0x00050598, void, void *, int, int)              /* player, mixer input */
#define fw_input_level     FN(0x00050170, long, void *, int)                   /* what the channel meters show */
#define fw_master_levels   FN(0x000502d0, void, void *, long *, long *)        /* what the MASTER meter shows */
#define fw_is_playing      FN(0x00045984, int, void *, int)
#define fw_tempo           FN(0x00045f24, float, void *, int)
#define fw_get_route       FN(0x00050708, int, void *, int)
#define fw_get_fader       FN(0x0004c744, float, void *, int)
#define fw_is_looping      FN(0x000482e4, int, void *, int)

/* Settings, with the calls of the UTILITY and SHORTCUT screens */
#define fw_set_quantize    FN(0x000fe184, void, int, int)                      /* deck 0/1, on */
#define fw_set_cue_color   FN(0x000fe840, void, int)                           /* HOT CUE COLOR */
#define fw_get_cue_color   FN(0x000fe81c, int, void)
#define fw_wave_valid      FN(0x00185ba4, int, int, int)                       /* 0, medium 2..4: 1 = the stick's settings are read */
#define fw_get_wave        FN(0x00185b14, int, int, int)
#define fw_set_wave        FN(0x00185c78, void, int, int, int, int)            /* 0, medium, 1 blue / 3 RGB / 4 3Band, 0 */

/* Jog pictures */
#define fw_track_loaded    FN(0x00184854, int, int)                            /* deck 0/1; low byte 0 = none */
#define fw_track_loading   FN(0x00123458, int, int)
#define FW_ART             0x05a199a0u                                         /* SPI packets of deck 0, then of deck 1 */
#define FW_ART_BYTES       0x52c00u

/* Lamps: ui::PanelComController holds its LedManager at +88, which holds the uif::LedStat at +48 */
#define FW_PANEL_VTABLE    (0x004cfb08u + 8)
#define FW_LEDS_VTABLE     (0x004d5e60u + 8)

#endif
