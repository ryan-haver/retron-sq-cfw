/* Minimal libretro host for testing the shipped SQ Check inside the guest. */
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>

extern void retro_init(void);
extern bool retro_load_game(const void *);
extern void retro_run(void);
extern void retro_set_environment(bool (*)(unsigned, void *));
extern void retro_set_video_refresh(void (*)(const void *, unsigned, unsigned, size_t));
extern void retro_set_input_poll(void (*)(void));
extern void retro_set_input_state(int16_t (*)(unsigned, unsigned, unsigned, unsigned));

static bool held, progress, green, select_down, pairing;
static void poll(void) {}
static bool env(unsigned command, void *data)
{
    return command == 18 || (command == 10 && *(int *)data == 2);
}
static int16_t input(unsigned port, unsigned device, unsigned index, unsigned button)
{
    return !port && device == 1 && !index &&
           ((held && button == 9) || (select_down && button == 2));
}
static void video(const void *pixels, unsigned width, unsigned height, size_t stride)
{
    const uint16_t (*screen)[320] = pixels;
    if (width != 320 || height != 240 || stride != 640) return;
    progress = screen[219][306] == 0xfe68;
    /* First pixel of T and the last column of K in the mint "TCP OK" label. */
    green = screen[210][157] == 0x5735 && screen[210][191] == 0x5735;
    unsigned ip = 0, digits = 0;
    for (unsigned x = 12; x < 308; ++x) {
        for (unsigned y = 66; y < 87; ++y) ip += screen[y][x] == 0x5735;
        for (unsigned y = 112; y < 133; ++y) digits += screen[y][x] == 0xfe68;
    }
    pairing = screen[36][9] == 0x1107 && ip > 500 && digits > 1200;
}
int main(void)
{
    char state[24];
    retro_set_environment(env);
    retro_set_video_refresh(video);
    retro_set_input_poll(poll);
    retro_set_input_state(input);
    retro_init();
    if (!retro_load_game("SQ self-test")) return 1;
    held = true;
    for (unsigned i = 0; i < 119; ++i) retro_run();
    if (progress || access("/run/sq-ethernet/request", F_OK) == 0) return 2;
    retro_run();
    if (!progress) return 3;
    held = false;
    for (int n = 0; n < 15; n++) {
        sleep(1);
        FILE *f = fopen("/run/sq-ethernet/status", "r");
        if (!f) continue;
        bool ok = fgets(state, sizeof state, f) && !strcmp(state, "TCP OK\n");
        fclose(f);
        if (ok) {
            retro_run();
            if (!green) return 4;
            if (access("/run/sq-ethernet/display", F_OK) == 0) {
                select_down = true;
                for (unsigned i = 0; i < 59; ++i) retro_run();
                if (pairing) return 6;
                retro_run();
                if (!pairing) return 7;
                select_down = false;
                for (unsigned i = 0; i < 601; ++i) retro_run();
                if (pairing) return 8;
                puts("SQ-PAIR-SCREEN");
            }
            return 0;
        }
    }
    return 5;
}
