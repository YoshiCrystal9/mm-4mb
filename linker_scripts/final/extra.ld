#ifdef RAM_4MB
#define _LANGUAGE_ASSEMBLY
#include "pager.h"
#endif

ENTRY(entrypoint);

ASSERT ((_bootSegmentRomEnd <= 0x101000), "Error: _bootSegmentRomEnd is larger than 1 MB");

// TODO: This should be checking for an address a lot earlier than this one.
#ifdef RAM_4MB
ASSERT ((_framebuffer_loSegmentEnd <= entrypoint), "Error: framebuffer_lo overlaps the boot segment");
ASSERT ((_framebuffer_hiSegmentEnd == 0x80400000), "Error: framebuffer_hi is not at the end of RAM");
ASSERT ((_pagedOverlayAreaEnd < _systemHeapEnd), "Error: The game does not fit in 4 MB of RAM.");
ASSERT ((SIZEOF(..paged) <= PAGER_MAX_PAGES * 0x1000), "Error: The paged segment is too large, increase PAGER_MAX_PAGES.");
#else
ASSERT ((_buffersSegmentEnd < 0x80780000), "Error: The game is overflowing the RAM limit for non-overlay segments.");
ASSERT ((_framebuffer_hiSegmentStart == 0x80780000), "Error: framebuffer_hi shifted?");
#endif
