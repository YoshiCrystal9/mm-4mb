#include "zelda_arena.h"

#include "libc64/os_malloc.h"
#ifdef RAM_4MB
#include "pager.h"
#endif

Arena sZeldaArena;

void* ZeldaArena_Malloc(size_t size) {
    void* ptr = __osMalloc(&sZeldaArena, size);

    return ptr;
}

void* ZeldaArena_MallocR(size_t size) {
    void* ptr = __osMallocR(&sZeldaArena, size);

    return ptr;
}

void* ZeldaArena_Realloc(void* ptr, size_t newSize) {
    ptr = __osRealloc(&sZeldaArena, ptr, newSize);
    return ptr;
}

void ZeldaArena_Free(void* ptr) {
    __osFree(&sZeldaArena, ptr);
}

void* ZeldaArena_Calloc(size_t num, size_t size) {
    void* ptr;
    size_t totalSize = num * size;

    ptr = __osMalloc(&sZeldaArena, totalSize);
    if (ptr != NULL) {
        bzero(ptr, totalSize);
    }

    return ptr;
}

void ZeldaArena_GetSizes(size_t* outMaxFree, size_t* outFree, size_t* outAlloc) {
    __osGetSizes(&sZeldaArena, outMaxFree, outFree, outAlloc);
}

s32 ZeldaArena_Check(void) {
    return __osCheckArena(&sZeldaArena);
}

void ZeldaArena_Init(void* start, size_t size) {
    __osMallocInit(&sZeldaArena, start, size);
}

#ifdef RAM_4MB
void ZeldaArena_LendFreeMemory(void) {
    ArenaNode* node;

    for (node = sZeldaArena.head; node != NULL; node = node->next) {
        if (node->isFree) {
            u8* start = (u8*)node + sizeof(ArenaNode);

            Pager_LendMemory(start, start + node->size);
        }
    }
}
#endif

void ZeldaArena_Cleanup(void) {
#ifdef RAM_4MB
    ArenaNode* node;

    for (node = sZeldaArena.head; node != NULL; node = node->next) {
        Pager_ReclaimMemory(node, (u8*)node + sizeof(ArenaNode) + node->size);
    }
#endif
    __osMallocCleanup(&sZeldaArena);
}

u8 ZeldaArena_IsInitialized(void) {
    return __osMallocIsInitialized(&sZeldaArena);
}
