/* Start the gamepad fixture inside the ARM initramfs before RetroArch. */
#include <fcntl.h>
#include <linux/uhid.h>
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>
#include "sq_input_v1.h"
#ifdef TEST_SINPUT
#include "sinput.h"
#endif

static int fd[RECEIVERS];

static void submit(unsigned device, struct uhid_event *event)
{
    if (write(fd[device], event, sizeof(*event)) != sizeof(*event)) {
        perror("guest gamepad");
        exit(1);
    }
}

static void report(unsigned device, uint16_t mask)
{
    struct uhid_event event = { .type = UHID_INPUT2 };
#ifdef TEST_SINPUT
    /* SInput ID 1, power status, charge, 32 buttons, neutral axes and sensors.
     * Translate SQ test sequence into SInput bits in physical position order. */
    static const unsigned bits[] = {
        10, 11, 3, 1, 16, 17, 2, 0, 6, 7, 4, 5, 12, 13, 8, 9
    };
    event.u.input2.size = 64;
    event.u.input2.data[0] = 1;
    for (unsigned i = 0; i < 16; ++i)
        if (mask & (1U << i))
            event.u.input2.data[3 + bits[i] / 8] |= 1U << (bits[i] % 8);
#else
    event.u.input2.size = SQ_REPORT_SIZE;
    sq_report(mask, event.u.input2.data);
#endif
    submit(device, &event);
}

static void add_pad(unsigned device)
{
    fd[device] = open("/dev/uhid", O_RDWR | O_CLOEXEC);
    if (fd[device] < 0) {
        perror("guest uhid");
        exit(2);
    }
    struct uhid_event event = { .type = UHID_CREATE2 };
    struct uhid_create2_req *pad = &event.u.create2;
    pad->bus = BUS_USB;
#ifdef TEST_SINPUT
    const char name[] = "Joypad Joypad (SInput)";
    memcpy(pad->name, name, sizeof name);
    pad->rd_size = sizeof sinput_descriptor;
    memcpy(pad->rd_data, sinput_descriptor, sizeof sinput_descriptor);
    pad->vendor = 0x2e8a;
    pad->product = 0x10c6;
#if RECEIVERS > 1
    snprintf((char *)pad->phys, sizeof(pad->phys), "sq-fixture/%u", device);
    snprintf((char *)pad->uniq, sizeof(pad->uniq), "SQ%06u", device);
#endif
#else
    memcpy(pad->name, SQ_PRODUCT, sizeof SQ_PRODUCT);
    pad->rd_size = sizeof sq_descriptor;
    memcpy(pad->rd_data, sq_descriptor, sizeof sq_descriptor);
    pad->vendor = 0x1209;
    pad->product = 0x000c;
#endif
    pad->version = 0x0100;
    submit(device, &event);
}

int main(int argc, char **argv)
{
    if (getppid() != 1 || access("/guest-sq-fixture", F_OK))
        return 2;
#ifdef TEST_CARTRIDGE
    if (argc == 2) {
        FILE *f = fopen(argv[1], "rb");
        uint8_t s[512];
        if (!f || fread(s, 1, sizeof s, f) != sizeof s)
            return 3;
        fclose(f);
        for (int i = 0; i < 2; ++i) {
            uint8_t *p = s + i * 256;
            if (p[0] != 0xa6 || p[1] > 250 || p[1] % 2)
                return 4;
            printf("SQ CART %d", i + 1);
            for (int j = 2; j < p[1]+2; j += 2)
                printf(" %04X", p[j] | (p[j+1] << 8));
            printf("\n");
        }
        return 0;
    }
#endif
    for (unsigned i = 0; i < RECEIVERS; ++i)
        add_pad(i);
    usleep(250000);
    for (unsigned i = 0; i < RECEIVERS; ++i)
        report(i, 0);

    /* Wait for the no-content core, then send L through Down in USB order. */
    while (access("/tmp/start-pad", F_OK))
        usleep(40000);
    static const uint16_t sequence[] = {
#ifdef TEST_CARTRIDGE
        128, 8, 32, 16, SQ_UP, SQ_DOWN, SQ_LEFT, SQ_RIGHT, SQ_UP | SQ_RIGHT | 128,
#ifdef TEST_SNES
        4, 64, 1, 2,
#endif
#else
        1, 2, 4, 8, 16, 32, 64, 128, 256, 512, 1024, 2048,
        SQ_UP | SQ_RIGHT | 0x80,  /* Up + Right + A */
#ifdef TEST_SINPUT
        4096, 8192, 16384, 32768,  /* L2, R2, L3, R3 */
#endif
#endif
    };
    const unsigned steps = sizeof sequence / sizeof *sequence;
    for (unsigned step = 0; step < steps; ++step) {
        /* Different starting points distinguish identical devices on a hub. */
        for (unsigned i = 0; i < RECEIVERS; ++i)
            report(i, sequence[(step + 4 * i) % steps]);
        usleep(180000);
        for (unsigned i = 0; i < RECEIVERS; ++i)
            report(i, 0);
        usleep(90000);
    }
    pause(); /* Keep the device present until guest shutdown. */
    return 0;
}
