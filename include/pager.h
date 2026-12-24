#ifndef PAGER_H
#define PAGER_H

/**
 * ROM paging for the RAM_4MB build.
 *
 *   0x10000000  mirror of RDRAM that resident code runs from, so that it can be reached with `jal` from paged code
 *   0x11000000  `paged` ROM segment, 4 KB pages are read from the cartridge on demand
 */

#define PAGER_RAM_BASE 0x10000000
#define PAGER_ROM_BASE 0x11000000

#define PAGER_PAGE_SHIFT 12
#define PAGER_PAGE_SIZE (1 << PAGER_PAGE_SHIFT)
/* Must be even */
#define PAGER_MAX_PAGES 2560

#define PAGER_FRAME_COUNT 48

/* EntryLo bits */
#define PAGER_PTE_G 0x01
#define PAGER_PTE_V 0x02
#define PAGER_PTE_CACHED 0x18

#ifndef _LANGUAGE_ASSEMBLY

#include "ultra64.h"
#include "stdint.h"

#define PAGER_IS_ROM_ADDR(addr) (((uintptr_t)(addr)-PAGER_ROM_BASE) < (PAGER_MAX_PAGES * PAGER_PAGE_SIZE))

#define PAGER_K0_TO_EXEC(addr) ((uintptr_t)(addr)-0x80000000 + PAGER_RAM_BASE)

typedef u16 PagerPte;

extern PagerPte gPagerTable[PAGER_MAX_PAGES];

void Pager_Init(void);
void Pager_ReclaimMemory(void* start, void* end);
void Pager_LendMemory(void* start, void* end);
s32 Pager_HandleFault(uintptr_t vaddr);
void Pager_InvalICachePageIndex(uintptr_t vaddr);
void Pager_WritebackInvalDCachePageIndex(uintptr_t vaddr);
void Pager_TlbUpdate(uintptr_t vaddr, u32 pte0, u32 pte1, s32 insertIfMissing);

#endif

#endif
