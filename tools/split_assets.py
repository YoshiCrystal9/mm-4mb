#!/usr/bin/env python3
"""
Used by the RAM_4MB build. Splits the extracted C files of objects, scenes and rooms in two:

  <name>.c      everything the RCP needs (textures, vertices, display lists) and small CPU data that may be written to
  <name>_cpu.c  large read-only data that is only used by the CPU (animation frames, collision meshes, cutscene scripts)

The second part is linked into the paged ROM segment instead of the object or scene, see include/pager.h. It does not take
up any RAM until it is used.

Data in objects that nothing refers to is left out, and some parts of `gameplay_keep`, which is always loaded, that are only
used by a single actor are moved to files of their own (EXTRACT).
"""

import argparse
import os
import re

# Types that are only read by the CPU and never written to.
# CollisionHeader is not here on purpose: CollisionHeader_GetVirtual resolves the pointers it contains in place.
CPU_TYPES = {
    "objects": {"s16", "JointIndex", "KeyFrame", "CollisionPoly", "Vec3s", "SurfaceType"},
    "scenes": {"CollisionPoly", "Vec3s", "SurfaceType", "CutsceneData"},
}

# file: {new file: symbols that it should contain, along with everything only they need}
EXTRACT = {
    "gameplay_keep": {
        "gameplay_keep_elegy_human": ["gElegyShellHumanDL"],
        "gameplay_keep_elegy_goron": ["gElegyShellGoronDL"],
        "gameplay_keep_elegy_zora": ["gElegyShellZoraDL"],
        "gameplay_keep_elegy_deku": ["gElegyShellDekuDL"],
    }
}

# Pointers that are not symbols in the extracted files because they point to another object
HARDCODED_POINTERS = {
    "object_dmask": {"0x04005A10": "gGoronMaskDL", "0x04005360": "gZoraMaskDL"},
    "object_osn": {"0x040056C0": "gDekuMaskDL"},
}

ANY_DEF_RE = re.compile(r"^(?:static |const )*(?:struct )?[A-Za-z_]\w*\*? (\w+)(?:\[[^\]]*\])* = ", re.M)
DEF_RE = re.compile(r"^([A-Za-z_]\w*) (\w+)((?:\[[^\]]*\])+) = \{", re.M)


def count_elements(definition):
    """Number of elements in the initializer of an array"""
    body = definition[definition.index("{") + 1 : definition.rindex("}")]
    body = re.sub(r"/\*.*?\*/|//[^\n]*", "", body, flags=re.S)
    depth = 0
    count = 0
    pending = False
    for c in body:
        if c in "{(":
            depth += 1
            pending = True
        elif c in "})":
            depth -= 1
        elif c == "," and depth == 0:
            count += pending
            pending = False
        elif not c.isspace():
            pending = True
    return count + pending


def split(src, cpu_types):
    """Returns (rest, cpu definitions, extern declarations)"""
    rest = []
    cpu = []
    externs = []
    pos = 0
    for m in DEF_RE.finditer(src):
        if m.group(1) not in cpu_types or m.start() < pos:
            continue
        end = src.index("\n};", m.start()) + len("\n};")
        rest.append(src[pos : m.start()])
        cpu.append(src[m.start() : end])
        # The size of the array is only needed (and only counted) if the other file uses it
        size = count_elements(cpu[-1]) if f"ARRAY_COUNT({m.group(2)})" in src else ""
        dims = re.sub(r"^\[[^\]]*\]", f"[{size}]", m.group(3))
        externs.append(f"extern {m.group(1)} {m.group(2)}{dims};")
        pos = end
    rest.append(src[pos:])
    return "".join(rest), cpu, externs


def parse_definitions(src):
    """Splits a file into the part before the first definition and a list of (name, text)"""
    starts = [(m.start(), m.group(1)) for m in ANY_DEF_RE.finditer(src)]
    if not starts:
        return src, []
    defs = []
    for i, (pos, name) in enumerate(starts):
        end = starts[i + 1][0] if i + 1 < len(starts) else len(src)
        defs.append((name, src[pos:end]))
    return src[: starts[0][0]], defs


WORD_RE = re.compile(r"[A-Za-z_]\w+")


def reachable(refs, roots):
    seen = set()
    todo = list(roots)
    while todo:
        name = todo.pop()
        if name not in seen:
            seen.add(name)
            todo += refs[name] - seen
    return seen


def remove_unused(src, used, extract):
    """Returns (the file without the unused and extracted parts, {new file: definitions})"""
    head, defs = parse_definitions(src)
    names = {n for n, _ in defs}
    refs = {n: set(WORD_RE.findall(text)) & names - {n} for n, text in defs}
    extracted = {}
    taken = set()
    for new_file, roots in extract.items():
        part = reachable(refs, roots)
        assert not part & taken, f"{new_file} shares data with another file: {part & taken}"
        taken |= part
        extracted[new_file] = [text for n, text in defs if n in part]
    keep = reachable(refs, (names & used) - taken)
    assert not keep & taken, f"extracted data is also used by something else: {keep & taken}"
    return head + "".join(text for n, text in defs if n in keep), head, extracted


def write_if_changed(path, text):
    try:
        with open(path) as f:
            if f.read() == text:
                return
    except FileNotFoundError:
        pass
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("extracted_dir", help="e.g. extracted/n64-us")
    parser.add_argument("build_dir")
    parser.add_argument("src_dirs", nargs="+", help="source code, to find out which data is used")
    args = parser.parse_args()

    out_dir = os.path.join(args.build_dir, "split")
    stamp = os.path.join(out_dir, "objects.txt")
    sources = []
    for kind in CPU_TYPES:
        for root, _, names in os.walk(os.path.join(args.extracted_dir, "assets", kind)):
            sources += [(kind, os.path.join(root, n)) for n in names if n.endswith(".c")]
    sources.sort()
    code = []
    for d in args.src_dirs:
        for root, _, names in os.walk(d):
            code += [os.path.join(root, n) for n in names if n.endswith((".c", ".h", ".s"))]

    if os.path.exists(stamp):
        t = os.path.getmtime(stamp)
        if os.path.getmtime(__file__) < t and all(os.path.getmtime(p) < t for p in [p for _, p in sources] + code):
            return

    # Which files each word appears in (only None if there are several)
    texts = {}
    users = {}
    for path in [p for _, p in sources] + code:
        with open(path, encoding="utf-8", errors="replace") as f:
            texts[path] = f.read()
        for word in set(WORD_RE.findall(texts[path])):
            users[word] = path if word not in users else None

    objects = []
    for kind, path in sources:
        src = texts[path]
        name = os.path.basename(path)[: -len(".c")]
        for old, new in HARDCODED_POINTERS.get(name, {}).items():
            assert src.count(old) == 1, (path, old)
            src = src.replace(old, new)
        # The output is in another directory, so includes that are relative to the source file have to be changed
        rel_dir = os.path.relpath(os.path.dirname(path), args.extracted_dir)
        src = re.sub(
            r'^#include "([^"/]+)"$',
            lambda m: f'#include "{rel_dir}/{m.group(1)}"'
            if os.path.exists(os.path.join(os.path.dirname(path), m.group(1)))
            else m.group(0),
            src,
            flags=re.M,
        )
        rel = os.path.relpath(path, args.extracted_dir)[: -len(".c")]
        if kind == "objects":
            used = {n for n in WORD_RE.findall(src) if users.get(n, path) != path}
            src, file_head, extracted = remove_unused(src, used, EXTRACT.get(name, {}))
            for new_file, defs in extracted.items():
                new_path = os.path.join(out_dir, os.path.dirname(rel), new_file + ".c")
                write_if_changed(new_path, file_head + "".join(defs))
        rest, cpu, externs = split(src, CPU_TYPES[kind])
        if not cpu:
            write_if_changed(os.path.join(out_dir, rel + ".c"), src)
            continue
        # Everything up to the last #include at the top of the file
        head_end = 0
        for m in re.finditer(r'^#include .*\n', src, re.M):
            if "{" in src[: m.start()]:
                break
            head_end = m.end()
        head = src[:head_end]
        assert rest.startswith(head)
        write_if_changed(
            os.path.join(out_dir, rel + ".c"), head + "\n" + "\n".join(externs) + "\n" + rest[head_end:]
        )
        write_if_changed(os.path.join(out_dir, rel + "_cpu.c"), head + "\n" + "\n\n".join(cpu) + "\n")
        objects.append(f"{args.build_dir}/{rel}_cpu.o")

    os.makedirs(out_dir, exist_ok=True)
    with open(stamp, "w") as f:
        f.write("\n".join(objects) + "\n")


if __name__ == "__main__":
    main()
