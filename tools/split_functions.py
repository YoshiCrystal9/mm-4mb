#!/usr/bin/env python3
"""
Gives every function in an object file its own section, like -ffunction-sections. Used by the RAM_4MB build.
"""

import argparse
import bisect
import os
import struct

R_MIPS_32, R_MIPS_26, R_MIPS_HI16, R_MIPS_LO16 = 2, 4, 5, 6
SHT_SYMTAB, SHT_REL = 2, 9
SHF_ALLOC, SHF_EXECINSTR = 2, 4
STT_FUNC, STT_SECTION = 2, 3
SHN_LORESERVE = 0xFF00


class Section:
    def __init__(self, name, header, data):
        self.name = name
        (_, self.type, self.flags, self.addr, _, self.size, self.link, self.info, self.align, self.entsize) = header
        self.data = data


def cstr(data, off):
    return data[off : data.index(b"\0", off)].decode()


def s16(x):
    return (x & 0x7FFF) - (x & 0x8000)


def split_object(path, out_path):
    """Returns a list of (function name, size)"""
    elf = open(path, "rb").read()
    assert elf[:6] == b"\x7fELF\x01\x02", path
    ehdr = struct.unpack(">HHIIIIIHHHHHH", elf[16:52])
    shoff, eflags, shentsize, shnum, shstrndx = ehdr[5], ehdr[6], ehdr[10], ehdr[11], ehdr[12]
    raw = [struct.unpack(">10I", elf[shoff + i * shentsize :][:40]) for i in range(shnum)]
    strs = elf[raw[shstrndx][4] :][: raw[shstrndx][5]]
    secs = [Section(cstr(strs, h[0]), h, b"" if h[1] == 8 else elf[h[4] : h[4] + h[5]]) for h in raw]

    text_i = next((i for i, s in enumerate(secs) if s.name == ".text" and s.size != 0), None)
    if text_i is None:
        return None
    text = secs[text_i]
    symtab_i = next(i for i, s in enumerate(secs) if s.type == SHT_SYMTAB)
    symstr = secs[secs[symtab_i].link].data
    syms = [struct.unpack(">IIIBBH", secs[symtab_i].data[o : o + 16]) for o in range(0, secs[symtab_i].size, 16)]
    names = [cstr(symstr, s[0]) for s in syms]

    # Function boundaries. A static function without a symbol becomes a part of the function before it.
    funcs = {}
    for name, (_, value, _, info, _, shndx) in zip(names, syms):
        if shndx == text_i and name and (info & 0xF) != STT_SECTION and not name.startswith((".", "$")):
            funcs.setdefault(value, name)
    starts = sorted(funcs)
    if not starts:
        return None
    if starts[0] != 0:
        starts[0] = 0
        funcs[0] = funcs[sorted(funcs)[0]]
    ends = starts[1:] + [text.size]

    def piece_of(off):
        return max(bisect.bisect_right(starts, off) - 1, 0)

    pieces = [bytearray(text.data[a:b]) for a, b in zip(starts, ends)]
    datas = {i: bytearray(s.data) for i, s in enumerate(secs)}

    # New section list. Relocation sections and the symbol table are created below.
    out = [Section("", (0,) * 10, b"")]
    new_index = {}
    for i, s in enumerate(secs):
        if i == 0 or i == text_i or s.type in (SHT_SYMTAB, SHT_REL) or i in (shstrndx, secs[symtab_i].link):
            continue
        new_index[i] = len(out)
        out.append(s)
    first_piece = len(out)
    for a, piece in zip(starts, pieces):
        out.append(Section(".text." + funcs[a], (0, 1, SHF_ALLOC | SHF_EXECINSTR, 0, 0, 0, 0, 0, 4, 0), piece))

    # New symbol table: null, section symbols, other local symbols, global symbols
    new_syms = [(0, 0, 0, 0, 0, 0)]
    strtab = bytearray(b"\0")
    sym_map = {}
    sec_sym = {}
    piece_sym = {}
    for i, n in new_index.items():
        sec_sym[i] = len(new_syms)
        new_syms.append((0, 0, 0, STT_SECTION, 0, n))
    for p in range(len(pieces)):
        piece_sym[p] = len(new_syms)
        new_syms.append((0, 0, 0, STT_SECTION, 0, first_piece + p))
    num_local = 0
    for want_local in (True, False):
        for i, (_, value, size, info, other, shndx) in enumerate(syms):
            if i == 0 or ((info >> 4) == 0) != want_local or (info & 0xF) == STT_SECTION:
                continue
            if shndx == text_i:
                p = piece_of(value)
                value -= starts[p]
                shndx = first_piece + p
            elif 0 < shndx < SHN_LORESERVE:
                if shndx not in new_index:
                    continue
                shndx = new_index[shndx]
            sym_map[i] = len(new_syms)
            new_syms.append((len(strtab), value, size, info, other, shndx))
            strtab += names[i].encode() + b"\0"
        if want_local:
            num_local = len(new_syms)

    # Relocations
    rels = {}
    for rel in secs:
        if rel.type != SHT_REL:
            continue
        target = rel.info
        entries = [struct.unpack(">II", rel.data[o : o + 8]) for o in range(0, rel.size, 8)]

        def locate(off):
            if target == text_i:
                p = piece_of(off)
                return pieces[p], off - starts[p], first_piece + p
            return datas[target], off, new_index[target]

        def word(off):
            buf, o, _ = locate(off)
            return struct.unpack(">I", buf[o : o + 4])[0]

        def set_word(off, value):
            buf, o, _ = locate(off)
            buf[o : o + 4] = struct.pack(">I", value & 0xFFFFFFFF)

        new_sym_of = {}
        for k, (off, info) in enumerate(entries):
            sym, rtype = info >> 8, info & 0xFF
            if k in new_sym_of:
                continue
            if (syms[sym][3] & 0xF) != STT_SECTION:
                new_sym_of[k] = sym_map[sym]
                continue
            if syms[sym][5] != text_i:
                new_sym_of[k] = sec_sym[syms[sym][5]]
                continue
            # The addend is an offset into the old .text section: make it relative to the function
            insn = word(off)
            if rtype == R_MIPS_32:
                p = piece_of(insn)
                set_word(off, insn - starts[p])
            elif rtype == R_MIPS_26:
                addend = (insn & 0x3FFFFFF) << 2
                p = piece_of(addend)
                set_word(off, (insn & ~0x3FFFFFF) | ((addend - starts[p]) >> 2))
            elif rtype == R_MIPS_HI16:
                # All the LO16 relocations up to the next HI16 belong to this one
                los = []
                for j in range(k + 1, len(entries)):
                    if entries[j][1] == ((sym << 8) | R_MIPS_LO16):
                        los.append(j)
                    elif (entries[j][1] & 0xFF) == R_MIPS_HI16:
                        break
                assert los, (path, hex(off))
                hi = (insn & 0xFFFF) << 16
                p = piece_of(hi + s16(word(entries[los[0]][0])))
                new = None
                for j in los:
                    lo = word(entries[j][0])
                    addend = hi + s16(lo)
                    assert piece_of(addend) == p, (path, hex(off))
                    new = addend - starts[p]
                    set_word(entries[j][0], (lo & 0xFFFF0000) | (new & 0xFFFF))
                    new_sym_of[j] = piece_sym[p]
                set_word(off, (insn & 0xFFFF0000) | (((new + 0x8000) >> 16) & 0xFFFF))
            else:
                raise SystemExit(f"{path}: unhandled relocation type {rtype} at {off:#x}")
            new_sym_of[k] = piece_sym[p]

        for k, (off, info) in enumerate(entries):
            _, o, sec = locate(off)
            rels.setdefault(sec, []).append(struct.pack(">II", o, (new_sym_of[k] << 8) | (info & 0xFF)))

    for i, n in new_index.items():
        if out[n].type != 8:
            out[n].data = bytes(datas[i])
    symtab_n = len(out) + len(rels)
    for sec, entries in sorted(rels.items()):
        data = b"".join(entries)
        out.append(Section(".rel" + out[sec].name, (0, SHT_REL, 0, 0, 0, 0, symtab_n, sec, 4, 8), data))
    data = b"".join(struct.pack(">IIIBBH", *s) for s in new_syms)
    out.append(Section(".symtab", (0, SHT_SYMTAB, 0, 0, 0, 0, symtab_n + 1, num_local, 4, 16), data))
    out.append(Section(".strtab", (0, 3, 0, 0, 0, 0, 0, 0, 1, 0), bytes(strtab)))
    shstr = bytearray(b"\0")
    out.append(Section(".shstrtab", (0, 3, 0, 0, 0, 0, 0, 0, 1, 0), b""))
    offs = []
    for s in out:
        offs.append(len(shstr) if s.name else 0)
        shstr += s.name.encode() + b"\0" if s.name else b""
    out[-1].data = bytes(shstr)

    body = bytearray(52)
    headers = []
    for s, name_off in zip(out, offs):
        if s.name:
            body += b"\0" * (-len(body) % max(s.align, 4))
        size = s.size if s.type == 8 else len(s.data)
        headers.append(
            struct.pack(
                ">10I", name_off, s.type, s.flags, 0, len(body) if s.name else 0, size, s.link, s.info, s.align, s.entsize
            )
        )
        if s.type != 8:
            body += s.data
    body += b"\0" * (-len(body) % 4)
    new_shoff = len(body)
    body += b"".join(headers)
    body[:16] = elf[:16]
    body[16:52] = struct.pack(
        ">HHIIIIIHHHHHH", ehdr[0], ehdr[1], ehdr[2], 0, 0, new_shoff, eflags, 52, 0, 0, 40, len(out), len(out) - 1
    )
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "wb") as f:
        f.write(body)
    return [(funcs[a], b - a) for a, b in zip(starts, ends)]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("build_dir")
    parser.add_argument("list", help="output: a line with object, function name and size for every function")
    args = parser.parse_args()

    old = {}
    if os.path.exists(args.list):
        for line in open(args.list):
            obj, func, size = line.split()
            old.setdefault(obj, []).append((func, int(size)))

    dirs = ("src/code", "src/audio", "src/boot", "src/overlays/kaleido_scope", "src/overlays/actors")
    lines = []
    for d in dirs:
        for root, _, files in sorted(os.walk(os.path.join(args.build_dir, d))):
            for name in sorted(files):
                path = os.path.join(root, name)
                rel = os.path.relpath(path, args.build_dir)
                src = rel[: -len(".o")] + ".c"
                # Only compiled code, nothing written by hand. IDO never lets functions share code or branch to each other.
                if not name.endswith(".o") or name.endswith((".tmp.o", "_reloc.o")) or not os.path.exists(src):
                    continue
                out_path = os.path.join(args.build_dir, "functions", rel)
                if os.path.exists(out_path) and rel in old and os.path.getmtime(out_path) > os.path.getmtime(path):
                    funcs = old[rel]
                else:
                    funcs = split_object(path, out_path)
                if funcs:
                    lines += [f"{rel} {f} {s}\n" for f, s in funcs]
    with open(args.list, "w") as f:
        f.writelines(lines)


if __name__ == "__main__":
    main()
