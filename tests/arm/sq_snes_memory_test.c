/* Exercise the pinned Snes9x 2005 memory functions in isolation. The test
 * supplies the structures and accounts for each allocation on the SQ path.
 * No ROM data, graphics hardware, or timing estimates are needed. */
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define MAX_ROM_SIZE (256u * 1024)
static struct {
    uint8_t *RAM, *SRAM, *VRAM, *BSRAM, *ROM, *FillRAM;
} Memory;
static struct {
    uint8_t *TileCache[3], *TileCached[3];
} IPPU;
static struct {
    uint8_t *pvRegisters, *pvRam, *pvRom;
    unsigned nRamBanks, nRomBanks;
} SuperFX;

enum { MAX_BLOCKS = 16 };
static struct { void *ptr; size_t bytes; } blocks[MAX_BLOCKS];
static int attempts, fail_at, live;
static size_t outstanding;

static void *tracked_alloc(size_t count, size_t size)
{
    if (++attempts == fail_at) return NULL;
    for (int i = 0; i < MAX_BLOCKS; ++i) {
        if (blocks[i].ptr) continue;
        void *p = calloc(count, size);
        if (!p) exit(20);
        blocks[i].ptr = p;
        blocks[i].bytes = count * size;
        ++live;
        outstanding += blocks[i].bytes;
        return p;
    }
    exit(21);
}

static void tracked_free(void *p)
{
    if (!p) return;
    for (int i = 0; i < MAX_BLOCKS; ++i) {
        if (blocks[i].ptr != p) continue;
        --live;
        outstanding -= blocks[i].bytes;
        blocks[i].ptr = NULL;
        free(p);
        return;
    }
    exit(22); /* Only an active allocation base can be returned. */
}

void S9xDeinitMemory(void);
#define calloc(n, size) tracked_alloc((n), (size))
#define malloc(size) tracked_alloc(1, (size))
#define free(p) tracked_free(p)
#include "sq_snes_memory.inc"
#undef free
#undef malloc
#undef calloc

int main(void)
{
    /* 5 memory regions and 3 pairs of tile and validity planes. */
    const int total = 11;
    for (int run = 0; run < 100 + total; ++run) {
        attempts = 0;
        fail_at = run < 100 ? 0 : run - 99;
        bool initialized = S9xInitMemory();
        if (initialized != (fail_at == 0) || attempts != total) return 30;
        if (initialized) {
            if (live != total || Memory.ROM != Memory.FillRAM + 0x8000) return 31;
            if (!run) {
                /* Recognize the original two-plane omission separately from
                 * the core's string buffer and other accounting errors. */
                S9xDeinitMemory();
                if (live == 2 && outstanding == 129 * MAX_8BIT_TILES &&
                    IPPU.TileCache[TILE_8BIT] && IPPU.TileCached[TILE_8BIT]) {
                    fprintf(stderr, "8-bit cache retained %zu bytes\n", outstanding);
                    return 42;
                }
            } else {
                if (strcmp(Safe("SQ"), "SQ") || strcmp(Safe("SQ TEST"), "SQ TEST"))
                    return 32;
                S9xDeinitMemory();
            }
        }
        if (live || outstanding || Memory.ROM || Memory.FillRAM) return 33;
        for (int t = 0; t < 3; ++t)
            if (IPPU.TileCache[t] || IPPU.TileCached[t]) return 34;
        S9xDeinitMemory();
        if (live || outstanding) return 35;
    }
    puts("Passed 100 complete lifecycles and 11 partial initializations.");
    return 0;
}
