/* SQ USB input fixture, version 1. Used only by the QEMU guest.
 * These button positions describe the USB input accepted by RetroArch.
 * Keep the fixture fixed when the PC transport or dongle firmware changes.
 * Hardware compatibility is checked separately on the console. */
#ifndef SQ_INPUT_FIXTURE_V1_H
#define SQ_INPUT_FIXTURE_V1_H
#include <stdint.h>
#include <string.h>

/* The exact Linux input name, including spaces, selects Hyperkin_SQ.cfg.
 * Use a compatibility product string without a manufacturer descriptor.
 * The USB IDs, serial number and interface belong to the test dongle. */
#define SQ_PRODUCT " Hyperkin     SQ Game Pad   "
#define SQ_REPORT_SIZE 8

/* One joystick as on the original pad, with X, Y and eight buttons.
 * Repeated copies of Y and unused bits are padding, not extra controls.
 * Only input reports are supported. There is no vendor output channel. */
static const uint8_t sq_descriptor[] = {
    0x05, 0x01, 0x09, 0x04, 0xa1, 0x01, /* Generic Desktop / Joystick */
    0x09, 0x30, 0x09, 0x31,             /* X, Y */
    0x15, 0x00, 0x26, 0xff, 0x00,       /* 0 to 255 */
    0x75, 0x08, 0x95, 0x02, 0x81, 0x02,
    0x75, 0x01, 0x95, 0x1c, 0x81, 0x03, /* 28 constant bits */
    0x05, 0x09, 0x19, 0x01, 0x29, 0x08, /* L R Y B Start Select X A */
    0x15, 0x00, 0x25, 0x01,
    0x75, 0x01, 0x95, 0x08, 0x81, 0x02,
    0x75, 0x01, 0x95, 0x0c, 0x81, 0x03, /* 12 constant bits */
    0xc0
};

enum { SQ_LEFT = 0x0100, SQ_RIGHT = 0x0200, SQ_UP = 0x0400, SQ_DOWN = 0x0800 };

static inline void sq_report(uint16_t mask, uint8_t out[SQ_REPORT_SIZE])
{
    out[0] = (mask & SQ_LEFT) ? 0 : (mask & SQ_RIGHT) ? 255 : 127;
    out[1] = (mask & SQ_UP) ? 0 : (mask & SQ_DOWN) ? 255 : 127;
    out[2] = out[3] = out[4] = out[1];
    out[5] = (uint8_t)((mask << 4) | 0x0f);
    out[6] = (uint8_t)((mask >> 4) & 0x0f);
    out[7] = 0x40;
}
#endif
