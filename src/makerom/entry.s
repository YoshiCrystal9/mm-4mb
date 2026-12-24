#include "PR/asm.h"
#include "PR/regdef.h"
#include "boot.h"
#ifdef RAM_4MB
#include "PR/R4300.h"
#include "pager.h"
#endif

.text

#define PAD_TO 0x60
#define LA(reg, sym) la reg, sym

#if !defined(AVOID_UB) && !defined(RAM_4MB)
/* Old assembler workarounds: The makerom tool in the N64 SDK was given the bss segment size as a const
 * literal, and since this literal was < 0x10000 it was loaded in one instruction. We don't have access
 * to the bss segment size until we link everything so we cannot do the same thing. Instead we must load
 * only the lower 16 bits of the bss size for matching.
 * When AVOID_UB is enabled, don't do this and instead load the full symbol value, otherwise not all of
 * bss may be cleared. */
# if defined(__sgi)
#  define LOAD_BSS_SIZE(reg) li reg, %half(_bootSegmentBssSize)
# else
#  define LOAD_BSS_SIZE(reg) ori reg, zero, %lo(_bootSegmentBssSize)
# endif
#else
# define LOAD_BSS_SIZE(reg) LA(reg, _bootSegmentBssSize)
#endif

LEAF(entrypoint)
    /* Clear boot segment .bss */
    LA(     t0, _bootSegmentBssStart)
    LOAD_BSS_SIZE(t1)
.clear_bss:
    sw      zero, 0(t0)
    sw      zero, 4(t0)
    addi    t0, t0, 8
    addi    t1, t1, -8
    bnez    t1, .clear_bss

#ifdef RAM_4MB
    /* Clear the TLB */
    li      t0, 31
    MTC0(   zero, C0_ENTRYLO0)
    MTC0(   zero, C0_ENTRYLO1)
    MTC0(   zero, C0_PAGEMASK)
.clear_tlb:
    sll     t1, t0, 13
    lui     t2, (K0BASE >> 16)
    or      t1, t1, t2
    MTC0(   t1, C0_ENTRYHI)
    MTC0(   t0, C0_INX)
    NOP
    NOP
    TLBWI
    NOP
    NOP
    NOP
    NOP
    addiu   t0, t0, -1
    bgez    t0, .clear_tlb

    /* Map RAM to PAGER_RAM_BASE with a wired entry */
    li      t0, 0x007FE000
    MTC0(   t0, C0_PAGEMASK)
    li      t0, PAGER_RAM_BASE
    MTC0(   t0, C0_ENTRYHI)
    li      t0, ((0x000000 >> TLBLO_PFNSHIFT) | TLBLO_NONCOHRNT | TLBLO_D | TLBLO_V | TLBLO_G)
    MTC0(   t0, C0_ENTRYLO0)
    li      t0, ((0x400000 >> TLBLO_PFNSHIFT) | TLBLO_NONCOHRNT | TLBLO_D | TLBLO_V | TLBLO_G)
    MTC0(   t0, C0_ENTRYLO1)
    MTC0(   zero, C0_INX)
    NOP
    NOP
    TLBWI
    NOP
    NOP
    NOP
    NOP
    li      t0, 1
    MTC0(   t0, C0_WIRED)
    MTC0(   zero, C0_PAGEMASK)
#endif

    /* Set up stack and enter program code */
    LA(     sp, sBootStack + BOOT_STACK_SIZE)
    LA(     t2, bootproc)
    jr      t2
END(entrypoint)

#ifdef RAM_4MB
#elif defined(__sgi)
/* IDO can't take absolute differences of symbols so the size of the above is hardcoded */
.space PAD_TO - 0x34
#else
/* Pad to a total size taking into account the size of the above */
.space PAD_TO - (. - entrypoint)
#endif
