#include "ultra64.h"
#include "stdint.h"
#ifdef RAM_4MB
#include "pager.h"
#endif

uintptr_t osVirtualToPhysical(void* addr) {
    if (IS_KSEG0(addr)) {
        return K0_TO_PHYS(addr);
    } else if (IS_KSEG1(addr)) {
        return K1_TO_PHYS(addr);
#ifdef RAM_4MB
    } else if (((uintptr_t)addr >= PAGER_RAM_BASE) && ((uintptr_t)addr < PAGER_ROM_BASE)) {
        return (uintptr_t)addr - PAGER_RAM_BASE;
    } else {
        return -1;
#else
    } else {
        return __osProbeTLB(addr);
#endif
    }
}
