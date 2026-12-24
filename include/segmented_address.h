#ifndef SEGMENTED_ADDRESS_H
#define SEGMENTED_ADDRESS_H

#include "ultra64.h"

#include "stdint.h"

extern uintptr_t gSegments[NUM_SEGMENTS];

#ifdef RAM_4MB
#include "pager.h"
#define SEGMENTED_TO_K0(addr)                                                                             \
    (PAGER_IS_ROM_ADDR(addr) ? (void*)(addr)                                                              \
                             : (void*)((gSegments[SEGMENT_NUMBER(addr)] + K0BASE) + SEGMENT_OFFSET(addr)))
#else
#define SEGMENTED_TO_K0(addr) (void*)((gSegments[SEGMENT_NUMBER(addr)] + K0BASE) + SEGMENT_OFFSET(addr))
#endif

#endif
