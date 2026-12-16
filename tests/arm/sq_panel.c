/* A small libretro host that dumps the last real video frame of a test run.
 * The caller controls the ROM, core, writable directory and save input. */
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

struct game_info {
    const char *path;
    const void *data;
    size_t size;
    const char *meta;
};
extern void retro_set_environment(bool (*)(unsigned, void *));
extern void retro_set_video_refresh(void (*)(const void *, unsigned, unsigned, size_t));
extern void retro_set_audio_sample(void (*)(int16_t, int16_t));
extern void retro_set_audio_sample_batch(size_t (*)(const int16_t *, size_t));
extern void retro_set_input_poll(void (*)(void));
extern void retro_set_input_state(int16_t (*)(unsigned, unsigned, unsigned, unsigned));
extern void retro_set_controller_port_device(unsigned, unsigned);
extern void retro_init(void);
extern void retro_deinit(void);
extern bool retro_load_game(const struct game_info *);
extern void retro_unload_game(void);
extern void retro_run(void);
extern void *retro_get_memory_data(unsigned);
extern size_t retro_get_memory_size(unsigned);

static unsigned pixel_bytes = 2, width, height;
static uint8_t frame[512 * 480 * 4], rom[131072];
static bool environment(unsigned cmd, void *data)
{
    switch (cmd) {
        case 3: *(bool *)data = true; return true; /* can duplicate frames */
        case 9: case 31: *(const char **)data = "."; return true;
        case 10: /* SET_PIXEL_FORMAT */
            if (*(unsigned *)data > 2) return false;
            pixel_bytes = *(unsigned *)data == 1 ? 4 : 2;
            return true;
        case 16: return true;
        default: return false;
    }
}
static void video(const void *data, unsigned w, unsigned h, size_t stride)
{
    if (!data) return;
    if (!w || w > 512 || !h || h > 480 || stride < w * pixel_bytes) exit(7);
    width = w;
    height = h;
    for (unsigned y = 0; y < h; ++y)
        memcpy(frame + y*w*pixel_bytes, (const uint8_t *)data + stride*y, w*pixel_bytes);
}
static void audio(int16_t l, int16_t r) { (void)l; (void)r; }
static size_t batch(const int16_t *data, size_t n) { (void)data; return n; }
static unsigned keys;
static void poll_input(void) {}
static int16_t input(unsigned port, unsigned device, unsigned index, unsigned button)
{
    if (port || device != 1 || index) return 0;
    if (button == 256) return (int16_t)keys;
    return button < 16 && (keys & (1u << button)) ? 1 : 0;
}

int main(int argc, char **argv)
{
    if (argc != 5 && argc != 6) return 1;
    FILE *f = fopen(argv[1], "rb");
    if (!f) return 2;
    size_t bytes = fread(rom, 1, sizeof rom, f);
    if (!bytes || fgetc(f) != EOF || ferror(f) || fclose(f)) return 3;
    const struct game_info game = {argv[1], rom, bytes, NULL};
    retro_set_environment(environment);
    retro_set_video_refresh(video);
    retro_set_audio_sample(audio);
    retro_set_audio_sample_batch(batch);
    retro_set_input_poll(poll_input);
    retro_set_input_state(input);
    retro_init();
    if (!retro_load_game(&game)) return 4;
    if (argc == 6) retro_set_controller_port_device(0, 1);
    size_t size = retro_get_memory_size(0);
    uint8_t *save = retro_get_memory_data(0);
    if (!save || size != 8192) return 5;
    if (strcmp(argv[2], "-")) {
        f = fopen(argv[2], "rb");
        if (!f || fread(save, 1, size, f) != size || fgetc(f) != EOF || fclose(f)) return 6;
    }
    for (unsigned i = 0; i < 24; ++i) retro_run();
    if (argc == 6) {
        /* A script character is one libretro frame. Neutral lets the last
         * controller sample reach the display through the emulated PPU. */
        for (const char *p = argv[5]; *p; ++p) {
            if (*p == 'L') keys = 1u << 6;
            else if (*p == 'R') keys = 1u << 7;
            else if (*p == 'W') keys = (1u << 7) | (1u << 8); /* Right+A */
            else if (*p == '.') keys = 0;
            else return 11;
            retro_run();
        }
        keys = 0;
        for (unsigned i = 0; i < 4; ++i) retro_run();
    }
    if (!width || !height) return 8;
    f = fopen(argv[3], "wbx");
    if (!f || fwrite(save, 1, size, f) != size || fclose(f)) return 9;
    f = fopen(argv[4], "wbx");
    size_t length = width * height * pixel_bytes;
    if (!f || fprintf(f, "%u %u %u\n", width, height, pixel_bytes) < 0 ||
        fwrite(frame, 1, length, f) != length || fclose(f)) return 10;
    retro_unload_game();
    retro_deinit();
    return 0;
}
