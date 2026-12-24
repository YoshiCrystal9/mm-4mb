/**
 * @file pager.c
 *
 * Demand paging of the `paged` ROM segment. All of this has to stay resident in RAM.
 *
 * A page table entry is an EntryLo value, 0 if the page is not in RAM. Frames are replaced with the clock algorithm. As
 * the TLB has no reference bits, the valid bit is cleared instead and set again by the next fault.
 */
#ifdef RAM_4MB

#include "ultra64.h"
#include "stdbool.h"
#include "alignment.h"
#include "pager.h"
#include "segment_symbols.h"
#include "macros.h"

#define PAGE_NONE -1
#define FRAME_NOT_OURS -2

#define NUM_FRAMES (0x400000 / PAGER_PAGE_SIZE)
#define FRAME_FROM_ADDR(addr) (K0_TO_PHYS(addr) >> PAGER_PAGE_SHIFT)
#define FRAME_TO_ADDR(frame) ((void*)PHYS_TO_K0((frame) << PAGER_PAGE_SHIFT))

// The game reads from memory it has just freed in a few places
#define LEND_DELAY 6

DECLARE_ROM_SEGMENT(paged)

extern u8 gPagerFrames[PAGER_FRAME_COUNT][PAGER_PAGE_SIZE];

extern u32 Pager_RefillVector[];
extern u32 Pager_GeneralVector[];

PagerPte gPagerTable[PAGER_MAX_PAGES] ALIGNED(8);
s16 sPagerFrameToPage[NUM_FRAMES];
u8 sPagerFreeTime[NUM_FRAMES];
u32 sPagerHand;
u32 sPagerSize;

static void Pager_UpdateTlbForPage(u32 page, s32 insertIfMissing) {
    page &= ~1;
    Pager_TlbUpdate(PAGER_ROM_BASE + (page << PAGER_PAGE_SHIFT), gPagerTable[page], gPagerTable[page + 1],
                    insertIfMissing);
}

// This can interrupt a thread that is setting up a transfer, so the state of the PI has to be preserved
static void Pager_ReadPage(u32 page, s32 oldPage, void* frame) {
    u32 dramAddr;
    u32 cartAddr;
    u32 wasIntrPending;

    // The caches are virtually indexed, invalidate the lines the old page used
    if (oldPage != PAGE_NONE) {
        Pager_InvalICachePageIndex(oldPage << PAGER_PAGE_SHIFT);
        Pager_WritebackInvalDCachePageIndex(oldPage << PAGER_PAGE_SHIFT);
    } else {
        osInvalDCache(frame, PAGER_PAGE_SIZE);
        osInvalICache(frame, PAGER_PAGE_SIZE);
    }

    while (IO_READ(PI_STATUS_REG) & (PI_STATUS_DMA_BUSY | PI_STATUS_IO_BUSY)) {}

    wasIntrPending = IO_READ(MI_INTR_REG) & MI_INTR_PI;
    dramAddr = IO_READ(PI_DRAM_ADDR_REG);
    cartAddr = IO_READ(PI_CART_ADDR_REG);

    IO_WRITE(PI_DRAM_ADDR_REG, K0_TO_PHYS(frame));
    IO_WRITE(PI_CART_ADDR_REG, PI_DOM1_ADDR2 + SEGMENT_ROM_START(paged) + (page << PAGER_PAGE_SHIFT));
    IO_WRITE(PI_WR_LEN_REG, PAGER_PAGE_SIZE - 1);

    while (IO_READ(PI_STATUS_REG) & (PI_STATUS_DMA_BUSY | PI_STATUS_IO_BUSY)) {}

    // Leave the interrupt of an earlier transfer pending
    if (!wasIntrPending) {
        IO_WRITE(PI_STATUS_REG, PI_STATUS_CLR_INTR);
    }
    IO_WRITE(PI_DRAM_ADDR_REG, dramAddr);
    IO_WRITE(PI_CART_ADDR_REG, cartAddr);
}

static u32 Pager_TakeFrame(s32* oldPage) {
    while (true) {
        u32 frame = sPagerHand;
        s32 page = sPagerFrameToPage[frame];

        if (++sPagerHand >= NUM_FRAMES) {
            sPagerHand = 0;
        }

        if (page == FRAME_NOT_OURS) {
            continue;
        }

        *oldPage = page;
        if (page == PAGE_NONE) {
            return frame;
        }
        if (!(gPagerTable[page] & PAGER_PTE_V)) {
            gPagerTable[page] = 0;
            return frame;
        }
        gPagerTable[page] &= ~PAGER_PTE_V;
        Pager_UpdateTlbForPage(page, false);
    }
}

s32 Pager_HandleFault(uintptr_t vaddr) {
    u32 page = (vaddr - PAGER_ROM_BASE) >> PAGER_PAGE_SHIFT;
    u32 pte;

    if ((vaddr - PAGER_ROM_BASE) >= sPagerSize) {
        return false;
    }

    pte = gPagerTable[page];
    if (pte == 0) {
        s32 oldPage;
        u32 frame = Pager_TakeFrame(&oldPage);

        Pager_ReadPage(page, oldPage, FRAME_TO_ADDR(frame));
        sPagerFrameToPage[frame] = page;
        gPagerTable[page] = (frame << 6) | PAGER_PTE_CACHED | PAGER_PTE_V | PAGER_PTE_G;
    } else if (!(pte & PAGER_PTE_V)) {
        gPagerTable[page] = pte | PAGER_PTE_V;
    }

    Pager_UpdateTlbForPage(page, true);
    return true;
}

void Pager_ReclaimMemory(void* start, void* end) {
    u32 frame = FRAME_FROM_ADDR(start);
    u32 lastFrame = FRAME_FROM_ADDR((uintptr_t)end - 1);

    for (; frame <= lastFrame; frame++) {
        sPagerFreeTime[frame] = 0;
        if (sPagerFrameToPage[frame] != FRAME_NOT_OURS) {
            u32 mask = __osDisableInt();
            s32 page = sPagerFrameToPage[frame];

            if (page != PAGE_NONE) {
                gPagerTable[page] = 0;
                Pager_UpdateTlbForPage(page, false);
                Pager_InvalICachePageIndex(page << PAGER_PAGE_SHIFT);
                Pager_WritebackInvalDCachePageIndex(page << PAGER_PAGE_SHIFT);
            }
            sPagerFrameToPage[frame] = FRAME_NOT_OURS;
            __osRestoreInt(mask);
        }
    }
}

void Pager_LendMemory(void* start, void* end) {
    u32 frame = FRAME_FROM_ADDR((uintptr_t)start + PAGER_PAGE_SIZE - 1);
    u32 endFrame = FRAME_FROM_ADDR(end);

    for (; frame < endFrame; frame++) {
        if ((sPagerFrameToPage[frame] == FRAME_NOT_OURS) && (++sPagerFreeTime[frame] >= LEND_DELAY)) {
            u32 mask = __osDisableInt();

            sPagerFrameToPage[frame] = PAGE_NONE;
            __osRestoreInt(mask);
        }
    }
}

static void Pager_InstallVector(u32* vector, u32* code) {
    s32 i;

    for (i = 0; i < 32; i++) {
        vector[i] = code[i];
    }
    osWritebackDCache(vector, 32 * sizeof(u32));
    osInvalICache(vector, 32 * sizeof(u32));
}

void Pager_Init(void) {
    s32 i;

    sPagerSize = SEGMENT_ROM_SIZE(paged);
    for (i = 0; i < NUM_FRAMES; i++) {
        sPagerFrameToPage[i] = FRAME_NOT_OURS;
    }
    for (i = 0; i < PAGER_FRAME_COUNT; i++) {
        sPagerFrameToPage[FRAME_FROM_ADDR(gPagerFrames[i])] = PAGE_NONE;
    }

    Pager_InstallVector((u32*)UT_VEC, Pager_RefillVector);
    Pager_InstallVector((u32*)E_VEC, Pager_GeneralVector);
}

#endif
