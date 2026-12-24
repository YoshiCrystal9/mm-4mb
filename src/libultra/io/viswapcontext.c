#include "ultra64.h"

#ifdef RAM_4MB
// Lines have to be longer with the video clock of a PAL console to get the timing of NTSC
#define IS_NTSC_MODE_WITH_PAL_CLOCK ((osTvType == OS_TV_NTSC) && (osViClock == VI_PAL_CLOCK))
#define PAL_CLOCK_EXTRA_LINE_CLOCKS 62
#define PAL_CLOCK_HSTART_OFFSET 8
#endif

void __osViSwapContext(void) {
    register OSViMode* viMode;
    register __OSViContext* viNext;
    u32 origin;
    u32 hStart;
    u32 vstart;
    u32 sp34;
    u32 field;
#ifdef RAM_4MB
    u32 hSync;
    u32 leap;
#endif

    field = 0;
    viNext = __osViNext;
    viMode = viNext->modep;
    field = IO_READ(VI_V_CURRENT_LINE_REG) & 1;
    origin = osVirtualToPhysical(viNext->buffer) + viMode->fldRegs[field].origin;
    if (viNext->state & VI_STATE_XSCALE_UPDATED) {
        viNext->x.scale |= viMode->comRegs.xScale & ~0xFFF;
    } else {
        viNext->x.scale = viMode->comRegs.xScale;
    }
    if (viNext->state & 4) {
        sp34 = (u32)(viMode->fldRegs[field].yScale & 0xFFF);
        viNext->y.scale = viNext->y.factor * sp34;
        viNext->y.scale |= viMode->fldRegs[field].yScale & ~0xFFF;
    } else {
        viNext->y.scale = viMode->fldRegs[field].yScale;
    }

    vstart = (viMode->fldRegs[field].vStart - (__additional_scanline << 0x10)) + __additional_scanline;
    hStart = viMode->comRegs.hStart;

#ifdef RAM_4MB
    hSync = viMode->comRegs.hSync;
    leap = viMode->comRegs.leap;
    if (IS_NTSC_MODE_WITH_PAL_CLOCK) {
        hSync += PAL_CLOCK_EXTRA_LINE_CLOCKS;
        leap += (PAL_CLOCK_EXTRA_LINE_CLOCKS << 0x10) + PAL_CLOCK_EXTRA_LINE_CLOCKS;
        hStart += (PAL_CLOCK_HSTART_OFFSET << 0x10) + PAL_CLOCK_HSTART_OFFSET;
    }
#endif

    if (viNext->state & 0x20) {
        hStart = 0;
    }

    if (viNext->state & 0x40) {
        viNext->y.scale = 0;
        origin = osVirtualToPhysical(viNext->buffer);
    }

    if (viNext->state & 0x80) {
        viNext->y.scale = (viNext->y.offset << 0x10) & 0x3FF0000;
        origin = osVirtualToPhysical(viNext->buffer);
    }

    IO_WRITE(VI_ORIGIN_REG, origin);
    IO_WRITE(VI_WIDTH_REG, viMode->comRegs.width);
    IO_WRITE(VI_BURST_REG, viMode->comRegs.burst);
    IO_WRITE(VI_V_SYNC_REG, viMode->comRegs.vSync);
#ifdef RAM_4MB
    // Only write these once, the VI is running
    IO_WRITE(VI_H_SYNC_REG, hSync);
    IO_WRITE(VI_LEAP_REG, leap);
#else
    IO_WRITE(VI_H_SYNC_REG, viMode->comRegs.hSync);
    IO_WRITE(VI_LEAP_REG, viMode->comRegs.leap);
#endif
    IO_WRITE(VI_H_START_REG, hStart);
    IO_WRITE(VI_V_START_REG, vstart);
    IO_WRITE(VI_V_BURST_REG, viMode->fldRegs[field].vBurst);
    IO_WRITE(VI_INTR_REG, viMode->fldRegs[field].vIntr);
    IO_WRITE(VI_X_SCALE_REG, viNext->x.scale);
    IO_WRITE(VI_Y_SCALE_REG, viNext->y.scale);
    IO_WRITE(VI_CONTROL_REG, viNext->features);

    __osViNext = __osViCurr;
    __osViCurr = viNext;
    *__osViNext = *__osViCurr;
}
