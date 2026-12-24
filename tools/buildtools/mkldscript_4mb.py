#!/usr/bin/env python3
"""
Linker script generator for the RAM_4MB build, used instead of mkldscript. See include/pager.h for the address space.

Code listed in spec/paging.txt always stays in RAM, and so do the first functions of spec/hot_functions.txt up to a total of
--hot-size bytes. Everything else is paged from ROM.
"""

import argparse
import fnmatch
import re

RAM_EXEC_BASE = 0x10000000
ROM_PAGED_BASE = 0x11000000
K0 = 0x80000000
RAM_SIZE = 0x400000
FRAMEBUFFER_SIZE = 320 * 240 * 2

# Segments that contain code which is linked into the main program
CODE_SEGMENTS = ("boot", "code")
# Overlays that are never in use at the same time: their code is paged and their data shares one area
SHARED_OVERLAYS = ("ovl_kaleido_scope", "ovl_player_actor")


class Segment:
    def __init__(self):
        self.name = None
        self.includes = []
        self.fields = {}


def parse_spec(path):
    segments = []
    cur = None
    for line in open(path):
        tok = line.split()
        if not tok:
            continue
        if tok[0] == "beginseg":
            cur = Segment()
        elif tok[0] == "endseg":
            segments.append(cur)
            cur = None
        elif cur is None:
            continue
        elif tok[0] == "name":
            cur.name = tok[1].strip('"')
        elif tok[0] == "include":
            cur.includes.append(tok[1].strip('"'))
        elif tok[0] in ("address", "number", "romalign", "align", "increment"):
            cur.fields[tok[0]] = int(tok[1], 0)
        elif tok[0] == "flags":
            cur.fields["flags"] = tok[1:]
        elif tok[0] == "after":
            cur.fields["after"] = tok[1].strip('"')
        elif tok[0] in ("compress", "pad_text"):  # pad_text is only needed to match the original ROM
            pass
        else:
            raise SystemExit(f"unhandled spec statement: {line.strip()}")
    return segments


class Rules:
    def __init__(self, path, build_dir):
        self.build_dir = build_dir
        self.rules = {"resident": [], "paged_data": [], "ram_text": [], "paged_overlay": []}
        for line in open(path):
            line = line.split("#")[0].split()
            if line:
                self.rules[line[0]].append(line[1])

    def match(self, rule, obj):
        obj = obj.replace(self.build_dir + "/", "", 1)
        obj = obj.replace("functions/", "", 1)
        return any(fnmatch.fnmatch(obj, pat) for pat in self.rules[rule])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("spec")
    parser.add_argument("rules")
    parser.add_argument("out")
    parser.add_argument("--build-dir", required=True)
    parser.add_argument("--split-list", help="file listing the objects that hold CPU-only asset data")
    parser.add_argument("--functions", required=True, help="output of tools/split_functions.py")
    parser.add_argument("--hot", help="list of functions and .rodata sections, most used first")
    parser.add_argument("--hot-size", type=lambda x: int(x, 0), default=0)
    parser.add_argument("--frame-count", type=lambda x: int(x, 0), required=True)
    args = parser.parse_args()

    segments = parse_spec(args.spec)
    rules = Rules(args.rules, args.build_dir)
    split = [l.strip() for l in open(args.split_list)] if args.split_list else []

    functions = {}
    for line in open(args.functions):
        obj, func, size = line.split()
        functions.setdefault(obj, []).append((func, int(size)))
    # (object, section) of the hot functions
    hot = []
    if args.hot:
        hot = [tuple(l.split()[:2]) for l in open(args.hot) if l.strip() and not l.startswith("#")]

    def rel(obj):
        return obj.replace(args.build_dir + "/", "", 1)

    def split_path(obj):
        """The object with a section for each function, if there is one"""
        return f"{args.build_dir}/functions/{rel(obj)}" if rel(obj) in functions else obj

    paged_overlays = [s.name for s in segments if s.name in rules.rules["paged_overlay"]]
    for name in set(rules.rules["paged_overlay"]) - set(paged_overlays):
        raise SystemExit(f"{args.rules}: there is no segment called {name}")

    for seg in segments:
        if seg.name in paged_overlays or seg.name in SHARED_OVERLAYS:
            seg.includes = [o for o in seg.includes if not o.endswith("_reloc.o")]
        if seg.name in paged_overlays or seg.name in CODE_SEGMENTS + SHARED_OVERLAYS:
            seg.includes = [split_path(o) for o in seg.includes]

    def unsplit(obj):
        return obj.replace("/functions/", "/", 1)

    def text_items(obj):
        """List of (object, .text section, size)"""
        funcs = functions.get(rel(unsplit(obj)))
        return [(obj, ".text." + f, s) for f, s in funcs] if funcs else [(obj, ".text", 0)]

    out = []
    w = out.append

    def files(objs, sec):
        for o in objs:
            if sec == ".rodata":
                w(f"            {o} (.rodata)")
                w(f"            {o} (.rodata.str*)")
                w(f"            {o} (.rodata.cst*)")
            else:
                w(f"            {o} ({sec})")
            w("        . = ALIGN(0x10);")

    def bss(name, objs, vma=None):
        w(f"    ..{name}.bss {vma or f'ADDR(..{name}) + SIZEOF(..{name})'} (NOLOAD) :")
        w("    {")
        w("        . = ALIGN(0x10);")
        w(f"        _{name}SegmentBssStart = .;")
        for sec in (".sbss", ".scommon", ".bss", "COMMON"):
            files(objs, sec)
        w(f"        _{name}SegmentBssEnd = .;")
        w(f"        _{name}SegmentEnd = .;")
        w("    }")
        w(f"    _{name}SegmentBssSize = ABSOLUTE(_{name}SegmentBssEnd - _{name}SegmentBssStart);")
        w("")

    w("OUTPUT_ARCH (mips)")
    w("SECTIONS {")
    w("    _RomSize = 0;")

    paged_text = []
    paged_rodata = []
    paged_data = []

    # The hottest functions stay in RAM, as a part of the code segment
    pageable = {}
    for seg in segments:
        if seg.name in paged_overlays or seg.name in CODE_SEGMENTS + SHARED_OVERLAYS:
            for o in seg.includes:
                if not (rules.match("resident", o) or rules.match("ram_text", o)):
                    for obj, sec, size in text_items(o):
                        pageable[(rel(unsplit(obj)), sec)] = (obj, sec, size)
    overlay_of = {o: seg.name for seg in segments if seg.name in paged_overlays for o in seg.includes}
    hot_resident = []
    hot_size = 0
    hot_paged = []
    hot_overlay = {name: [] for name in paged_overlays}
    for obj, name in hot:
        item = pageable.get((obj, name if name == ".text" else ".text." + name))
        if item is None:
            continue
        if hot_size + item[2] <= args.hot_size:
            hot_resident.append(item)
            hot_size += item[2]
        elif item[0] in overlay_of:
            # Don't mix the code of different actors, they are usually not in the same scene
            hot_overlay[overlay_of[item[0]]].append(item)
        else:
            hot_paged.append(item)
    placed = set((o, sec) for o, sec, _ in hot_resident + hot_paged + sum(hot_overlay.values(), []))

    prev_code_end = None
    prev_name = None
    paged_overlay_end = "_sharedOverlayAreaEnd"

    for seg in segments:
        name = seg.name
        objs = seg.includes
        f = seg.fields
        if "romalign" in f:
            a = f["romalign"]
            w(f"    _RomSize = (_RomSize + {a - 1}) & ~{a - 1};")
        elif "increment" in f:
            a = f["increment"]
            w(f"    _RomSize = (_RomSize + {a - 1}) & ~{a - 1};")

        if name in CODE_SEGMENTS:
            ram_text = [o for o in objs if rules.match("ram_text", o)]
            res = [o for o in objs if rules.match("resident", o) and o not in ram_text]
            pag = [o for o in objs if o not in res and o not in ram_text]
            pdata = [o for o in objs if rules.match("paged_data", o)]
            paged_text += pag
            paged_rodata += pag
            paged_data += pdata
            res_ro = [o for o in objs if o not in pag]
            res_data = [o for o in objs if o not in pdata]

            # The boot segment directly follows the entry point, as the IPL loads them in one go
            phys = f"((ADDR(..makerom) + SIZEOF(..makerom)) & 0xFFFFFF)" if name == "boot" else f"(({prev_code_end} + 0xF) & 0xFFFFF0)"
            w(f"    _{name}SegmentRomStart = _RomSize;")
            w(f"    ..{name}.text ({RAM_EXEC_BASE:#x} + {phys}) : AT(_RomSize)")
            w("    {")
            w(f"        _{name}SegmentTextStart = .;")
            for o in res:
                for obj, sec, _ in text_items(o):
                    w(f"            {obj} ({sec})")
                w("        . = ALIGN(0x10);")
            if name == "code":
                w("        _hotCodeStart = .;")
                for obj, sec, _ in hot_resident:
                    w(f"            {obj} ({sec})")
                w("        . = ALIGN(0x10);")
            w(f"        _{name}SegmentTextEnd = .;")
            w("    }")
            w(f"    _{name}SegmentStart = {K0:#x} + (ADDR(..{name}.text) & 0xFFFFFF);")
            w(f"    _{name}SegmentTextSize = SIZEOF(..{name}.text);")
            w(f"    _RomSize += SIZEOF(..{name}.text);")
            w(f"    ..{name} ({K0:#x} + ((ADDR(..{name}.text) + SIZEOF(..{name}.text)) & 0xFFFFFF)) : AT(_RomSize)")
            w("    {")
            # RSP microcode is .text, but it is data as far as the CPU is concerned
            files(ram_text, ".text")
            w(f"        _{name}SegmentDataStart = .;")
            files(res_data, ".data")
            w(f"        _{name}SegmentDataEnd = .;")
            w(f"        _{name}SegmentRoDataStart = .;")
            files(res_ro, ".rodata")
            w(f"        _{name}SegmentRoDataEnd = .;")
            files(objs, ".sdata")
            w("    }")
            w(f"    _RomSize += SIZEOF(..{name});")
            w(f"    _{name}SegmentRomEnd = _RomSize;")
            bss(name, objs)
            prev_code_end = f"_{name}SegmentEnd"
            continue

        if name in paged_overlays:
            # The code is paged. The data has a fixed address in RAM, this is only done for overlays with very little of it.
            w(f"    _{name}SegmentRomStart = _RomSize;")
            w(f"    ..{name} {paged_overlay_end} : AT(_RomSize)")
            w("    {")
            w(f"        _{name}SegmentStart = .;")
            files(objs, ".data")
            w("    }")
            w(f"    _RomSize += SIZEOF(..{name});")
            w(f"    _{name}SegmentRomEnd = _RomSize;")
            bss(name, objs)
            paged_overlay_end = f"_{name}SegmentEnd"
            continue

        if name in SHARED_OVERLAYS:
            paged_text += objs
            paged_rodata += objs
            w(f"    _{name}SegmentRomStart = _RomSize;")
            w(f"    ..{name} _sharedOverlayAreaStart : AT(_RomSize)")
            w("    {")
            w(f"        _{name}SegmentStart = .;")
            files(objs, ".data")
            w("    }")
            w(f"    _RomSize += SIZEOF(..{name});")
            w(f"    _{name}SegmentRomEnd = _RomSize;")
            bss(name, objs)
            continue

        w(f"    _{name}SegmentRomStart = _RomSize;")
        if name == "buffers":
            vma = f"({prev_code_end})"
        elif name == "framebuffer_hi":
            vma = f"{K0 + RAM_SIZE - FRAMEBUFFER_SIZE:#x}"
        elif "number" in f:
            vma = f"0x{f['number']:02X}000000"
        elif "address" in f:
            vma = f"{f['address']:#010x}"
        else:
            # Follow the previous segment of this kind, not whatever was output last
            a = f.get("align", 0x10)
            vma = f"((_{prev_name}SegmentEnd + {a - 1}) & ~{a - 1})" if prev_name else "ALIGN(0x10)"
        w(f"    ..{name} {vma} : AT(_RomSize)")
        w("    {")
        w(f"        _{name}SegmentStart = .;")
        w("        . = ALIGN(0x10);")
        w(f"        _{name}SegmentTextStart = .;")
        files(objs, ".text")
        w(f"        _{name}SegmentTextEnd = .;")
        w(f"    _{name}SegmentTextSize = ABSOLUTE(_{name}SegmentTextEnd - _{name}SegmentTextStart);")
        w(f"        _{name}SegmentDataStart = .;")
        files(objs, ".data")
        w(f"        _{name}SegmentDataEnd = .;")
        w(f"    _{name}SegmentDataSize = ABSOLUTE(_{name}SegmentDataEnd - _{name}SegmentDataStart);")
        w(f"        _{name}SegmentRoDataStart = .;")
        files(objs, ".rodata")
        w(f"        _{name}SegmentRoDataEnd = .;")
        w(f"    _{name}SegmentRoDataSize = ABSOLUTE(_{name}SegmentRoDataEnd - _{name}SegmentRoDataStart);")
        files(objs, ".sdata")
        w(f"        _{name}SegmentOvlStart = .;")
        for o in objs:
            w(f"            {o} (.ovl)")
        w(f"        _{name}SegmentOvlEnd = .;")
        if "increment" in f:
            w(f"    . += {f['increment']:#x};")
        w("    }")
        w(f"    _RomSize += (_{name}SegmentOvlEnd - _{name}SegmentTextStart);")
        w(f"    _{name}SegmentRomEnd = _RomSize;")
        if "romalign" in f:
            a = f["romalign"]
            w(f"    _RomSize = (_RomSize + {a - 1}) & ~{a - 1};")
        # The relocation section of an overlay is not kept in RAM, .bss takes its place
        is_overlay = any(o.endswith("_reloc.o") for o in objs)
        bss(name, objs, f"_{name}SegmentOvlStart" if is_overlay else None)
        prev_name = name

        if name == "buffers":
            w("    _sharedOverlayAreaStart = _buffersSegmentEnd;")
            ends = [f"_{o}SegmentEnd" for o in SHARED_OVERLAYS]
            w(f"    _sharedOverlayAreaEnd = MAX({ends[0]}, {ends[1]});")
        if name == "framebuffer_hi":
            # The page frames sit right below the framebuffer at the end of RAM
            w(f"    _systemHeapEnd = (_framebuffer_hiSegmentStart & ~0xFFF) - {args.frame_count * 0x1000:#x};")
            w("    gPagerFrames = _systemHeapEnd;")

    w(f"    _pagedOverlayAreaEnd = {paged_overlay_end};")

    # The paged segment
    w("    _RomSize = (_RomSize + 4095) & ~4095;")
    w("    _pagedSegmentRomStart = _RomSize;")
    w(f"    ..paged {ROM_PAGED_BASE:#x} : AT(_RomSize)")
    w("    {")
    w("        _pagedSegmentStart = .;")
    rest = [i for o in paged_text for i in text_items(o) if (i[0], i[1]) not in placed]
    overlay_text = []
    for seg in segments:
        if seg.name in paged_overlays:
            overlay_text += hot_overlay[seg.name]
            overlay_text += [i for o in seg.includes for i in text_items(o) if (i[0], i[1]) not in placed]
            overlay_text += [(o, ".rodata", 0) for o in seg.includes]
    for obj, sec, _ in hot_paged + rest + overlay_text:
        w(f"            {obj} ({sec})")
        if sec == ".rodata":
            w("        . = ALIGN(0x10);")
    w("        . = ALIGN(0x10);")
    # There is not much .rodata, sort it by how much of the code of the object is hot
    order = {}
    for i, (obj, _, _) in enumerate(hot_resident + hot_paged):
        order.setdefault(obj, i)
    for o in sorted(paged_rodata, key=lambda o: order.get(o, len(placed) + 1)):
        files([o], ".rodata")
    for o in paged_data:
        files([o], ".data")
    w("        _pagedCodeEnd = .;")
    files(split, ".data")
    w("        . = ALIGN(0x1000);")
    w("        _pagedSegmentEnd = .;")
    w("    }")
    w("    _RomSize += SIZEOF(..paged);")
    w("    _pagedSegmentRomEnd = _RomSize;")
    w("    _RomEnd = _RomSize;")

    w("    .mdebug           : { *(.mdebug) }")
    w("    .mdebug.abi32     : { *(.mdebug.abi32) }")
    w("    .gnu.attributes 0 : { KEEP (*(.gnu.attributes)) }")
    w("    /DISCARD/ : { *(*); }")
    w("}")
    open(args.out, "w").write("\n".join(out) + "\n")


if __name__ == "__main__":
    main()
