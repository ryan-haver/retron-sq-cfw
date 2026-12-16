/* No-content libretro test core. Check the public RetroPad button numbers,
 * independently of the joystick bit order. No game or persistent data. */
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <unistd.h>

struct system_info {
    const char *name, *version, *extensions;
    bool fullpath, block_extract;
};

struct av_info {
    struct { unsigned w, h, max_w, max_h; float aspect; } geometry;
    struct { double fps, sample_rate; } timing;
};

enum { SET_SUPPORT_NO_GAME = 18, DEVICE_JOYPAD = 1 };
static void (*poll_pad)(void);
static int16_t (*input)(unsigned, unsigned, unsigned, unsigned);
static void (*video)(const void *, unsigned, unsigned, size_t);

/* L, R, Y, B, Start, Select, X, A, Left, Right, Up, Down, Up + Right + A. */
static const unsigned expected[] = {
    0x400, 0x800, 0x002, 0x001, 0x008, 0x004, 0x200,
    0x100, 0x040, 0x080, 0x010, 0x020, 0x190,
#ifdef TEST_SINPUT
    0x1000, 0x2000, 0x4000, 0x8000,
#endif
};
static unsigned frames, last[RECEIVERS], presses[RECEIVERS], releases[RECEIVERS], errors;
static unsigned start[RECEIVERS], assigned;
static bool simultaneous;

void retro_set_environment(bool (*callback)(unsigned, void *))
{
    bool yes = true;
    callback(SET_SUPPORT_NO_GAME, &yes);
}

void retro_set_input_poll(void (*cb)(void)) { poll_pad = cb; }
void retro_set_input_state(int16_t (*cb)(unsigned, unsigned, unsigned, unsigned)) { input = cb; }
void retro_set_video_refresh(void (*cb)(const void *, unsigned, unsigned, size_t)) { video = cb; }
void retro_set_audio_sample(void (*cb)(int16_t, int16_t)) {}
void retro_set_audio_sample_batch(size_t (*cb)(const int16_t *, size_t)) {}
unsigned retro_api_version(void) { return 1; }
void retro_get_system_info(struct system_info *out)
{
    *out = (struct system_info){"SQ control check", "1", "", false, false};
}

void retro_get_system_av_info(struct av_info *out)
{
    *out = (struct av_info){{8, 8, 8, 8, 1.0}, {60.0, 44100.0}};
}

void retro_init(void) {}
void retro_set_controller_port_device(unsigned port, unsigned device) {}
void retro_reset(void) {}
bool retro_load_game(const void *data) { return true; }
bool retro_load_game_special(unsigned type, const void *data, size_t count) { return false; }
void retro_unload_game(void) {}
unsigned retro_get_region(void) { return 0; }
void *retro_get_memory_data(unsigned id) { return NULL; }
size_t retro_get_memory_size(unsigned id) { return 0; }
void retro_cheat_reset(void) {}
void retro_cheat_set(unsigned index, bool enabled, const char *code) {}
size_t retro_serialize_size(void) { return 0; }
bool retro_serialize(void *data, size_t size) { return false; }
bool retro_unserialize(const void *data, size_t size) { return false; }

void retro_run(void)
{
    static const uint16_t black[8][8];
    if (++frames == 35 && !access("/guest-sq-fixture", F_OK)) {
        FILE *ready = fopen("/tmp/start-pad", "w");
        if (ready)
            fclose(ready);
    }
    poll_pad();
    const unsigned steps = sizeof expected / sizeof *expected;
    unsigned distinct = 0;
    for (unsigned port = 0; port < RECEIVERS; ++port) {
        unsigned mask = 0;
        for (unsigned id = 0; id < 16; ++id)
            if (input(port, DEVICE_JOYPAD, 0, id))
                mask |= 1U << id;
        if (mask) {
            ++distinct;
            for (unsigned i = 0; i < port; ++i)
                if (last[i] == mask) {
                    --distinct;
                    break;
                }
        }
        if (mask == last[port])
            continue;
        if (mask) {
#if RECEIVERS == 1
            fprintf(stderr, "SQ BUTTON #%u mask %03x\n", presses[port] + 1, mask);
#endif
            if (!presses[port]) {
                /* Enumeration order is free. Every sequence must be unique. */
                unsigned i = 0;
                while (i < RECEIVERS && expected[i * 4] != mask)
                    ++i;
                if (i == RECEIVERS || (assigned & (1U << i)))
                    ++errors;
                else {
                    assigned |= 1U << i;
                    start[port] = 4 * i;
                }
            }
            if (last[port] || presses[port] >= steps ||
                    expected[(start[port] + presses[port]) % steps] != mask)
                errors++;
            presses[port]++;
        } else {
            releases[port]++;
        }
        last[port] = mask;
    }
    simultaneous |= distinct == RECEIVERS;
    video(black, 8, 8, 16);
    usleep(10000);
}

void retro_deinit(void)
{
    unsigned down = 0, up = 0;
    for (unsigned port = 0; port < RECEIVERS; ++port) {
        down += presses[port];
        up += releases[port];
#if RECEIVERS > 1
        fprintf(stderr, "SQ RESULT port %u fixture %u pressed %u released %u\n",
                port + 1, start[port] / 4 + 1, presses[port], releases[port]);
#endif
    }
    if (RECEIVERS > 1 && simultaneous)
        fprintf(stderr, "SQ RESULT simultaneous distinct inputs on %u ports\n", RECEIVERS);
    fprintf(stderr, "SQ RESULT %u presses %u releases %u errors\n", down, up, errors);
}
