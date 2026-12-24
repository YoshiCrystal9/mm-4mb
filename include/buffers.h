#ifndef BUFFERS_H
#define BUFFERS_H

#include "assert.h"
#include "gfx.h"
#include "macros.h"
#include "stack.h"
#include "z64save.h"

#ifdef RAM_4MB
#define SKYBOX_BUFFER_SIZE 0x18200 // two skyboxes and their palettes

// Shared by effects that are never active at the same time
typedef union {
    u16 framebufferHiRes[HIRES_BUFFER_HEIGHT][HIRES_BUFFER_WIDTH] ALIGNED(64);
    struct {
        u16 framebuffer[SCREEN_HEIGHT][SCREEN_WIDTH] ALIGNED(64);
        u16 zBuffer[SCREEN_HEIGHT][SCREEN_WIDTH] ALIGNED(64);
        union {
            u16 workBuffer[SCREEN_HEIGHT][SCREEN_WIDTH] ALIGNED(64);
            struct {
                u8 coverage[SCREEN_HEIGHT][SCREEN_WIDTH];
                u8 pictoPhotoI8[PICTO_PHOTO_SIZE];
            };
        };
        u8 skyboxBuffer[SKYBOX_BUFFER_SIZE] ALIGNED(16);
    };
} BufferLow;
#else
typedef union {
    u16 framebufferHiRes[HIRES_BUFFER_HEIGHT][HIRES_BUFFER_WIDTH] ALIGNED(64);
    struct {
        u16 framebuffer[SCREEN_HEIGHT][SCREEN_WIDTH] ALIGNED(64);
        u8 skyboxBuffer[0x5A360] ALIGNED(16);
    };
} BufferLow;
#endif

extern BufferLow gLoBuffer;


extern u64 gGfxSPTaskYieldBuffer[OS_YIELD_DATA_SIZE / sizeof(u64)];
extern STACK(gGfxSPTaskStack, SP_DRAM_STACK_SIZE8);
extern GfxPool gGfxPools[2];
#ifdef RAM_4MB
#define AUDIO_HEAP_SIZE 0x5C000
extern u64 gGfxSPTaskOutputBuffer[GFX_SP_OUTPUT_BUFFER_COUNT];
#else
#define AUDIO_HEAP_SIZE 0x138000
#endif
extern u8 gAudioHeap[AUDIO_HEAP_SIZE];


#ifdef RAM_4MB
typedef struct {
    u16 framebuffer[SCREEN_HEIGHT][SCREEN_WIDTH] ALIGNED(64);
} BufferHigh;
#else
typedef union {
    u16 framebufferHiRes[HIRES_BUFFER_HEIGHT][HIRES_BUFFER_WIDTH] ALIGNED(64);
    struct {
        u8 pictoPhotoI8[PICTO_PHOTO_SIZE] ALIGNED(64);
        u8 D_80784600[0x56200] ALIGNED(64);
        u16 framebuffer[SCREEN_HEIGHT][SCREEN_WIDTH] ALIGNED(64);
    };
} BufferHigh;
#endif

extern BufferHigh gHiBuffer;

#ifndef FRAMEBUFFERS_START_ADDR
/**
 * The `framebuffers` segment is located at a fixed location in RAM and has a
 * fixed size.
 * Those framebuffers are placed at the end of the RAM space.
 * This address is calculated by doing `0x80800000 - (size of framebuffers)`,
 * where 0x80800000 is the end of the Expansion Pak address range.
 * In the vanilla game this value expands to `0x80780000`.
 *
 * Since the start of the `framebuffers` segment is the end of the not-fixed
 * available RAM, then the `system_heap` covers all the remaining RAM that is
 * not used by the non-relocatable code/data (i.e. `boot`, `code`, and other
 * buffers) up to the start of the `framebuffers` segmemt.
 * @see `Main`
 */
#ifdef RAM_4MB
extern u8 _systemHeapEnd[];
#define FRAMEBUFFERS_START_ADDR ((uintptr_t)_systemHeapEnd)
#else
#define FRAMEBUFFERS_START_ADDR (PHYS_TO_K0(0x800000) - sizeof(BufferHigh))

static_assert(FRAMEBUFFERS_START_ADDR == 0x80780000, "The expected address of gHiBuffer shifted. Please update said address in buffers.h and in the spec file.");
#endif
#endif


#endif
