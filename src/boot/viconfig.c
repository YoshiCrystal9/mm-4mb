#include "viconfig.h"

#include "stdbool.h"
#include "idle.h"

void ViConfig_UpdateVi(u32 black) {
    if (black) {
        switch (osTvType) {
            case OS_TV_MPAL:
                osViSetMode(&osViModeMpalLan1);
                break;

            case OS_TV_PAL:
                osViSetMode(&osViModePalLan1);
                break;

            case OS_TV_NTSC:
            default:
                osViSetMode(&osViModeNtscLan1);
                break;
        }

        if (gViConfigFeatures != 0) {
            osViSetSpecialFeatures(gViConfigFeatures);
        }

        if (gViConfigYScale != 1) {
            osViSetYScale(1);
        }
    } else {
        osViSetMode(&gViConfigMode);

        if (gViConfigAdditionalScanLines != 0) {
            osViExtendVStart(gViConfigAdditionalScanLines);
        }

        if (gViConfigFeatures != 0) {
            osViSetSpecialFeatures(gViConfigFeatures);
        }

        if (gViConfigXScale != 1) {
            osViSetXScale(gViConfigXScale);
        }

        if (gViConfigYScale != 1) {
            osViSetYScale(gViConfigYScale);
        }
    }

    gViConfigUseBlack = black;
}

void ViConfig_UpdateBlack(void) {
    if (gViConfigUseBlack) {
        osViBlack(true);
    } else {
        osViBlack(false);
    }
}

#ifdef RAM_4MB
// A frame of an NTSC mode takes 16.72 ms on an NTSC console and 16.39 ms on a PAL console
#define PAL_CLOCK_MAX_PERIOD OS_USEC_TO_CYCLES(16550)
#define NUM_MEASURED_FRAMES 4
#define MEASURED_LINE 200

s32 ViConfig_WaitForLine(u32 line) {
    u32 start = osGetCount();
    u32 prev = IO_READ(VI_CURRENT_REG);

    while (osGetCount() - start < OS_USEC_TO_CYCLES(100000)) {
        u32 cur = IO_READ(VI_CURRENT_REG);

        if ((prev < line) && (cur >= line)) {
            return true;
        }
        prev = cur;
    }
    return false;
}

/**
 * Flash cartridges can report a PAL console as NTSC. Its video clock is 2% faster, which would affect the pitch of the
 * audio and the speed of the game.
 */
void ViConfig_DetectClock(void) {
    u32 start;
    s32 i;

    if ((osTvType != OS_TV_NTSC) || !ViConfig_WaitForLine(MEASURED_LINE)) {
        return;
    }

    start = osGetCount();
    for (i = 0; i < NUM_MEASURED_FRAMES; i++) {
        if (!ViConfig_WaitForLine(MEASURED_LINE)) {
            return;
        }
    }

    if (((osGetCount() - start) / NUM_MEASURED_FRAMES) < PAL_CLOCK_MAX_PERIOD) {
        osViClock = VI_PAL_CLOCK;
    }
}
#endif
