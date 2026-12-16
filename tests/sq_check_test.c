/* Test callbacks, rendered feedback, stereo routing, reset and states. */
#include <assert.h>
#include "../cfw/hardware/sq_check.c"

static unsigned pad, live_pixels, mint_pixels, sides;

static bool env(unsigned cmd, void *value)
{
    if (cmd==SUPPORT_NO_GAME) {
        assert(!*(bool *)value);
        return true;
    }
    assert(cmd==PIXEL_FORMAT);
    return *(int *)value==2;
}
static void poll(void) {}
static int16_t joy(unsigned port, unsigned kind, unsigned idx, unsigned id)
{
    assert(port==0 && kind==JOYPAD && idx==0 && id<12);
    return !!(pad & (1u<<id));
}
static void draw(const void *pixels, unsigned w, unsigned h, size_t stride)
{
    assert(pixels==screen && w==W && h==H && stride==W*2);
    live_pixels=mint_pixels=0;
    for (unsigned y=41; y<142; ++y)
        for (unsigned x=0; x<W; ++x) {
            live_pixels+=screen[y][x]==AMBER;
            mint_pixels+=screen[y][x]==MINT;
        }
}
static size_t play(const int16_t *samples, size_t size)
{
    assert(size==800);
    sides=0;
    for (size_t i=0; i<size; ++i) {
        assert(samples[2*i] >= -2560 && samples[2*i] <= 2560);
        assert(samples[2*i+1] >= -2560 && samples[2*i+1] <= 2560);
        if (samples[2*i]) sides|=1;
        if (samples[2*i+1]) sides|=2;
    }
    return size;
}
int main(void)
{
    retro_set_environment(env);
    retro_set_video_refresh(draw);
    retro_set_audio_sample_batch(play);
    retro_set_input_poll(poll);
    retro_set_input_state(joy);
    retro_init();
    assert(!retro_load_game(NULL));
    assert(retro_load_game("SQ self-test"));
    retro_run();
    assert(!live_pixels && !mint_pixels && !sides && !sram[4]);
    for (unsigned id=0; id<12; ++id) {
        pad=1u<<id;
        retro_run();
        assert(sides==(id==10 ? 1u : id==11 ? 2u : 3u));
        assert(live_pixels>1200);
        retro_run(); /* held button */
        pad=0;
        retro_run();
        assert(!live_pixels && mint_pixels>=213*(id+1));
    }
    assert(heard==4095 && sram[4]==1);
    /* Exactly 750 ms at 48 kHz, with distinct pitches and no channel bleed.
     * Releasing or holding a shoulder must not create another sound. */
    for (unsigned ch=1; ch<=2; ++ch) {
        pad=1u<<(9+ch);
        for (int i=0; i<45; ++i) {
            retro_run();
            assert(sides==ch && pitch==(ch==1 ? 440u : 660u));
            assert(screen[172][13]==AMBER);
            if (ch==1) pad=0;
        }
        retro_run();
        assert(!sides && !tone);
        pad=0;
        retro_run();
    }
    uint8_t data[40];
    assert(!retro_serialize(data,39) && retro_serialize(data,40));
    assert(!retro_unserialize(data,39));
    retro_reset();
    assert(heard==0 && sram[4]==1);
    assert(retro_unserialize(data,40));
    assert(heard==4095 && sram[4]==1);
    data[33]=255;
    assert(!retro_unserialize(data,40));
    data[0]=0;
    assert(!retro_unserialize(data,40));
    for (int t=0;t<9;t++) retro_run();
    assert(sides==0);
    retro_deinit();
    return 0;
}
