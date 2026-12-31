"""Local, bounded call-site index for the named FVP engine functions.

The export contains only RVAs, relationships and names. Indirect calls are not
guessed. This is an aid to reading the handwritten model, not a CFG recovery
algorithm for arbitrary binaries.
"""
import argparse
from collections import defaultdict
import json

import capstone as cs
from capstone.x86_const import X86_OP_IMM, X86_OP_MEM
from layout import BASE, DB, read_json, require, select_games

# Exact guarded, in-function jump tables in the pinned builds. DrawPrimitive
# uses kind-1 in [0,6], DrawDissolve in [0,5], animation curves in [0,4]
# and Debmess takes a tag in [0,6].
SWITCHES = {
    (0x443100, 0x44316C): (0x4433E8, (0x4432C3, 0x443173, 0x44325C, 0x4431BC,
                                      0x443212, 0x44324C, 0x44339B)),
    (0x442EE0, 0x442F73): (0x443038, (0x442F8F, 0x442FB3, 0x442FD7, 0x442FFB,
                                      0x442F7A, 0x44301F)),
    (0x439F00, 0x439F4E): (0x439FE8, (0x439F55, 0x439F5D, 0x439F65, 0x439F7A,
                                      0x439F94, 0x439F94, 0x439FAE)),
    (0x422BA0, 0x422CAF): (0x423154, (0x422CB6, 0x422D25, 0x422DAF, 0x422E37, 0x422F8F)),
    (0x4231E0, 0x4232CA): (0x423584, (0x4232D1, 0x4232FE, 0x423352, 0x4233AA, 0x423480)),
    (0x4235D0, 0x4236DF): (0x423B80, (0x4236E6, 0x423753, 0x4237DD, 0x423865, 0x4239BD)),
    (0x423C10, 0x423CFA): (0x423FB4, (0x423D01, 0x423D2E, 0x423D82, 0x423DDA, 0x423EB0)),
    (0x427860, 0x427912): (0x427EE4, (0x427919, 0x4279A1, 0x427A4F, 0x427AF3, 0x427C95)),
    (0x438AB0, 0x438B08): (0x438C9C, (0x438B0F, 0x438BE1, 0x438C94, 0x438B54,
                                     0x438C54, 0x438C94, 0x438C83)),
    (0x436FC0, 0x437003): (0x437118, (0x43700A, 0x43703E, 0x437082,
                                     0x4370A0, 0x4370C8, 0x4370EF)),
}


def symbols():
    entries = defaultdict(list)
    for row in read_json("core"):
        entries[BASE + row["rva"]].append(("core", row["name"]))
    for row in read_json("opcodes"):
        entries[BASE + row["handler_rva"]].append(("opcode", "Op::" + row["name"]))
    for row in read_json("syscalls"):
        entries[BASE + row["handler_rva"]].append(("native", "Api::" + row["name"]))
    return entries


def read_function(md, image, names, start, visited):
    todo = [start]
    seen = set()
    unresolved_jumps = set()
    outgoing = {}
    while todo:
        pc = todo.pop()
        if pc in seen:
            continue
        if not start <= pc < start + 0x3000 or (pc != start and pc in names):
            unresolved_jumps.add(pc - BASE)
            continue
        instr = next(md.disasm(image.block(pc, 15), pc, count=1), None)
        require(instr is not None, f"cannot decode at {pc - BASE:#x}")
        seen.add(pc)
        visited.add(pc)
        next_pc = pc + instr.size
        if instr.group(cs.CS_GRP_RET) or instr.mnemonic in ("int3", "ud2"):
            continue
        if instr.group(cs.CS_GRP_CALL) or instr.group(cs.CS_GRP_JUMP):
            arg = instr.operands[0]
            branch = instr.group(cs.CS_GRP_JUMP)
            edge = {"at": pc - BASE}
            if arg.type == X86_OP_IMM:
                target = arg.imm
                if branch and (target == start or target not in names) and start <= target < start + 0x3000:
                    todo.append(target)
                else:
                    edge.update(kind="branch" if branch else "direct", to=target - BASE)
            elif (arg.type == X86_OP_MEM and not arg.mem.index and not arg.mem.base
                  and 0x45D000 <= arg.mem.disp < 0x45D400):
                edge.update(kind="import", symbol=image.import_name(arg.mem.disp))
            else:
                edge.update(kind="indirect_jump" if branch else "indirect_call")
                if (start, pc) in SWITCHES:
                    table, expected = SWITCHES[start, pc]
                    require(branch and arg.type == X86_OP_MEM and arg.mem.scale == 4
                            and arg.mem.disp == table, "unexpected dispatch")
                    cases = image.unpack(table, f"<{len(expected)}I")
                    require(cases == expected, "changed jump table")
                    edge["cases"] = [va - BASE for va in cases]
                    todo.extend(cases)
            if "kind" in edge:
                outgoing[pc] = edge
            if instr.mnemonic == "jmp":
                continue
            if not branch and arg.type == X86_OP_IMM and arg.imm == 0x44837C:
                continue  # throw path does not return
        todo.append(next_pc)
    return dict(rva=start - BASE, kind=names[start][0][0], names=[n for _, n in names[start]],
                edges=[outgoing[pc] for pc in sorted(outgoing)], cut=sorted(unresolved_jumps))


def analyse_image(image):
    # The window procedures first index a small byte map by message ID.
    # Validate every default entry too, before following the target table.
    for at, first, last, keys in (
            (0x443404, 2, 0xA3, (2, 15, 16, 28, 36, 0xA3)),
            (0x443050, 0x201, 0x2A3, (0x201, 0x202, 0x204, 0x205, 0x2A3))):
        lookup = bytes(keys.index(i) if i in keys else len(keys) for i in range(first, last + 1))
        require(image.block(at, len(lookup)) == lookup, "changed window message map")
    entries = symbols()
    md = cs.Cs(cs.CS_ARCH_X86, cs.CS_MODE_32)
    md.detail = True
    visited = set()
    graph = [read_function(md, image, entries, va, visited) for va in sorted(entries)]
    targets = {BASE + edge["to"] for fn in graph for edge in fn["edges"] if "to" in edge}
    for structure in read_json("structures"):
        for field in structure["fields"]:
            if "evidence_rva" not in field:
                continue
            site = BASE + field["evidence_rva"]
            require(site in visited or site in targets,
                    f"unverified evidence site {structure['name']}.{field['name']} {site:#x}")
    return graph


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folders", nargs="+")
    parser.add_argument("--write", action="store_true")
    options = parser.parse_args()
    expected = None if options.write else read_json("functions")
    for p, image, _ in select_games(options.folders, all_seven=options.write):
        rows = analyse_image(image)
        if expected is None:
            expected = rows
        require(rows == expected, "different call sites in " + p["id"])
        print(f"{p['id']:10}  {len(rows)} entries  "
              f"{sum(len(row['edges']) for row in rows)} edges")
    if options.write:
        # One record per line for stable per-function reviews.
        out = "[\n" + ",\n".join("  " + json.dumps(r, ensure_ascii=False) for r in expected) + "\n]\n"
        (DB / "functions.json").write_text(out, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
