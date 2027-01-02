"""Conservatively match a script to another layout with the same instructions.

The caller supplies both inputs. Only isolated i32 operands immediately before
ThreadStart may be recovered. The source and reference files remain untouched.
"""
from array import array
from bisect import bisect_left
from itertools import islice
import struct

from entrypoints import walk
from hcb import analyse, header, u32, WIDTH
from layout import require

MAX_INSTRUCTIONS = 8 << 20


def offsets(data, end):
    result = array("I")
    at = 4
    while at < end:
        result.append(at)
        at += WIDTH[data[at]] or 2 + data[at+1]
    result.append(end)
    return result


def compare(data, reference):
    left, right = header(data), header(reference)
    def signature(h):
        return h.globals, h.volatile, h.mode, h.reserved, h.calls
    require(signature(left) == signature(right), "different script header")
    require(not (left.declarations["records"] or right.declarations["records"]),
            "unsupported extension table")
    a, b = (analyse(d, threads=True) for d in (data, reference))
    size = a["instructions"]
    require(size == b["instructions"] and size <= MAX_INSTRUCTIONS, "different or excessive instruction count")
    x, y = offsets(data, left.end), offsets(reference, right.end)
    require(bisect_left(x, left.entry) == bisect_left(y, right.entry), "different entry")
    start = a["thread_graph"]
    other = b["thread_graph"]
    site_map = {r["at"]: r for r in start["sites"]}
    ref_map = {r["at"]: r for r in other["sites"]}
    fixes, controls = [], dict(call=0, jmp=0, jz=0, moved=0)
    strings = changed = starts = moved = 0
    for i in range(size):
        at, r = x[i], y[i]
        op = data[at]
        require(op == reference[r], "different opcode")
        if op == 14:
            strings += 1
            changed += data[at+1:x[i+1]] != reference[r+1:y[i+1]]
        elif op in (2, 6, 7):
            dest, src = u32(data, at+1), u32(reference, r+1)
            require(bisect_left(x, dest) == bisect_left(y, src), "different control flow")
            controls[{2:"call",6:"jmp",7:"jz"}[op]] += 1
            controls["moved"] += dest != src
        elif op == 10 and x[i+1] in site_map:
            s, t = site_map[x[i+1]], ref_map.get(y[i+1])
            require(t is not None and t["status"] == "entry" and t["slot"] == s["slot"] and
                    s["status"] in ("entry", "instruction", "interior"), "unconfirmed thread pair")
            ordinal = bisect_left(y, t["target"])
            mapped = x[ordinal]
            require(data[mapped] == 1, "expected mapped function")
            if s["status"] == "entry":
                require(mapped == s["target"], "conflicting valid thread")
            else:
                fixes.append(dict(at=s["at"], push=at, slot=s["slot"], old=s["target"],
                                  status=s["status"], reference_at=t["at"], reference=t["target"],
                                  mapped=mapped, ordinal=ordinal, args=data[mapped+1], locals=data[mapped+2]))
            starts += 1
            moved += mapped != t["target"]
        elif x[i+1] != at+1:
            require(data[at+1:x[i+1]] == reference[r+1:y[i+1]], "different operand")
    require(starts == len(site_map) == len(ref_map), "unsupported thread source")
    # Perform the changes only after the entire instruction stream has passed.
    result = bytearray(data)
    applied = site_map.copy()
    for fix in fixes:
        struct.pack_into("<I", result, fix["push"]+1, fix["mapped"])
        at = fix["at"]
        applied[at] = dict(site_map[at], status="entry", target=fix["mapped"])
    seen, after = walk(result, left, applied)
    expected, coverage = walk(reference, right, ref_map)
    require(after == coverage and all(seen[i] == expected[j] for i,j in islice(zip(x,y),size)),
            "different reachable instructions")
    report = dict(instructions=size, functions=a["functions"], strings=strings, changed_strings=changed,
                  controls=controls, starts=starts, moved_starts=moved, fixes=fixes,
                  before=start["summary"]["with_threads"], after=after)
    return report, bytes(result)
