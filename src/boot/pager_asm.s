#include "PR/asm.h"
#include "PR/regdef.h"
#include "PR/R4300.h"
#include "pager.h"

#ifdef RAM_4MB

.data
.align 3
sPagerSaveArea:
    .space 24 * 8

sPagerStack:
    .space 0x200
sPagerStackTop:
    .space 0x10

.text

.set noreorder
.set noat

/* TLB refill vector, copied to 0x80000000. Limited to 32 instructions */
LEAF(Pager_RefillVector)
    mfc0    k0, C0_BADVADDR
    lui     k1, (0x10000 - (PAGER_ROM_BASE >> 16))
    addu    k0, k0, k1
    srl     k0, k0, PAGER_PAGE_SHIFT + 1
    sltiu   k1, k0, PAGER_MAX_PAGES / 2
    beq     k1, zero, 1f
     sll    k0, k0, 2
    lui     k1, %hi(gPagerTable)
    addu    k1, k1, k0
    lw      k1, %lo(gPagerTable)(k1)
    srl     k0, k1, 16
    mtc0    k0, C0_ENTRYLO0
    andi    k1, k1, 0xFFFF
    mtc0    k1, C0_ENTRYLO1
    mtc0    zero, C0_PAGEMASK
    nop
    nop
    tlbwr
    nop
    nop
    nop
    nop
    eret
    nop
1:
    lui     k0, %hi(__osException)
    addiu   k0, k0, %lo(__osException)
    jr      k0
     nop
END(Pager_RefillVector)

/* General exception vector, copied to 0x80000180. Limited to 32 instructions */
LEAF(Pager_GeneralVector)
    mfc0    k0, C0_CAUSE
    andi    k0, k0, CAUSE_EXCMASK
    addiu   k0, k0, -EXC_RMISS
    bne     k0, zero, 1f
     nop
    lui     k0, %hi(Pager_SlowPath)
    addiu   k0, k0, %lo(Pager_SlowPath)
    jr      k0
     nop
1:
    lui     k0, %hi(__osException)
    addiu   k0, k0, %lo(__osException)
    jr      k0
     nop
END(Pager_GeneralVector)

/* Runs with SR_EXL set, nothing in here may touch paged memory */
LEAF(Pager_SlowPath)
    lui     k0, %hi(sPagerSaveArea)
    addiu   k0, k0, %lo(sPagerSaveArea)
    sd      $1, 0x00(k0)
    sd      $2, 0x08(k0)
    sd      $3, 0x10(k0)
    sd      $4, 0x18(k0)
    sd      $5, 0x20(k0)
    sd      $6, 0x28(k0)
    sd      $7, 0x30(k0)
    sd      $8, 0x38(k0)
    sd      $9, 0x40(k0)
    sd      $10, 0x48(k0)
    sd      $11, 0x50(k0)
    sd      $12, 0x58(k0)
    sd      $13, 0x60(k0)
    sd      $14, 0x68(k0)
    sd      $15, 0x70(k0)
    sd      $24, 0x78(k0)
    sd      $25, 0x80(k0)
    sd      $29, 0x88(k0)
    sd      $31, 0x90(k0)
    mflo    $8
    mfhi    $9
    sd      $8, 0x98(k0)
    sd      $9, 0xA0(k0)
    lui     sp, %hi(sPagerStackTop)
    addiu   sp, sp, %lo(sPagerStackTop)
    jal     Pager_HandleFault
     mfc0   a0, C0_BADVADDR
    lui     k0, %hi(sPagerSaveArea)
    addiu   k0, k0, %lo(sPagerSaveArea)
    move    k1, v0
    ld      $8, 0x98(k0)
    ld      $9, 0xA0(k0)
    mtlo    $8
    mthi    $9
    ld      $1, 0x00(k0)
    ld      $2, 0x08(k0)
    ld      $3, 0x10(k0)
    ld      $4, 0x18(k0)
    ld      $5, 0x20(k0)
    ld      $6, 0x28(k0)
    ld      $7, 0x30(k0)
    ld      $8, 0x38(k0)
    ld      $9, 0x40(k0)
    ld      $10, 0x48(k0)
    ld      $11, 0x50(k0)
    ld      $12, 0x58(k0)
    ld      $13, 0x60(k0)
    ld      $14, 0x68(k0)
    ld      $15, 0x70(k0)
    ld      $24, 0x78(k0)
    ld      $25, 0x80(k0)
    ld      $29, 0x88(k0)
    beq     k1, zero, 1f
     ld     $31, 0x90(k0)
    eret
    nop
1:
    lui     k0, %hi(__osException)
    addiu   k0, k0, %lo(__osException)
    jr      k0
     nop
END(Pager_SlowPath)

/* void Pager_TlbUpdate(uintptr_t vaddr, u32 pte0, u32 pte1, s32 insertIfMissing) */
LEAF(Pager_TlbUpdate)
    mtc0    a0, C0_ENTRYHI
    nop
    nop
    nop
    tlbp
    nop
    nop
    nop
    mfc0    t0, C0_INX
    mtc0    a1, C0_ENTRYLO0
    mtc0    a2, C0_ENTRYLO1
    mtc0    zero, C0_PAGEMASK
    nop
    bltz    t0, 1f
     nop
    tlbwi
    nop
    nop
    nop
    nop
    jr      ra
     nop
1:
    beq     a3, zero, 2f
     nop
    tlbwr
    nop
    nop
    nop
    nop
2:
    jr      ra
     nop
END(Pager_TlbUpdate)

/* void Pager_InvalICachePageIndex(uintptr_t vaddr) */
LEAF(Pager_InvalICachePageIndex)
    andi    t0, a0, (ICACHE_SIZE - 1) & ~(PAGER_PAGE_SIZE - 1)
    lui     t1, (K0BASE >> 16)
    or      t0, t0, t1
    addiu   t1, t0, PAGER_PAGE_SIZE - ICACHE_LINESIZE
1:
    cache   (CACH_PI | C_IINV), 0(t0)
    bne     t0, t1, 1b
     addiu  t0, t0, ICACHE_LINESIZE
    jr      ra
     nop
END(Pager_InvalICachePageIndex)

/* void Pager_WritebackInvalDCachePageIndex(uintptr_t vaddr) */
LEAF(Pager_WritebackInvalDCachePageIndex)
    andi    t0, a0, (DCACHE_SIZE - 1) & ~(PAGER_PAGE_SIZE - 1)
    lui     t1, (K0BASE >> 16)
    or      t0, t0, t1
    addiu   t1, t0, PAGER_PAGE_SIZE - DCACHE_LINESIZE
1:
    cache   (CACH_PD | C_IWBINV), 0(t0)
    bne     t0, t1, 1b
     addiu  t0, t0, DCACHE_LINESIZE
    jr      ra
     nop
END(Pager_WritebackInvalDCachePageIndex)

.set at
.set reorder

#endif
