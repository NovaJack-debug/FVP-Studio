"""Read only the code shape, not the story. Offsets are absolute in the HCB."""
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
import struct

from layout import read_json, require

STUDIO_100 = ("nop init call sys ret retv jmp jz nil true i32 i16 i8 f32 str global local "
         "gtable ltable dup result setglobal setlocal setgtable setltable neg add sub "
         "mul div mod bittest and or eq ne gt le lt ge").split()
# FVP implements !(lhs < rhs) at 0x25 and !(lhs > rhs) at 0x27.
NAMES = STUDIO_100.copy()
NAMES[0x25], NAMES[0x27] = "ge", "le"
OPERANDS = ("- i8,i8 target api - - target target - - i32 i16 i8 f32 str g l "
            "g l - - g l g l").split() + ["-"] * 15
ARG_FMT = {"-": "", "i8,i8": "bb", "target": "I", "api": "h", "i32": "i",
           "i16": "h", "i8": "b", "f32": "f", "g": "h", "l": "b"}
WIDTH = [1 + struct.calcsize("<" + ARG_FMT[k]) if k != "str" else 0 for k in OPERANDS]


def u32(data, at):
    return struct.unpack_from("<I", data, at)[0]


def literal_end(data, pos, limit):
    require(pos < limit, "missing string length")
    end = pos + 1 + data[pos]
    require(end <= limit and (data[pos] == 0 or data[end - 1] == 0), "invalid HCB string")
    return end


@dataclass
class Header:
    end: int
    entry: int
    globals: int
    volatile: int
    mode: int
    reserved: int
    calls: list
    call_table: int
    tail: int
    declarations: dict


def declaration_table(data, pos):
    """Retain declaration offsets and raw fields without exporting script strings."""
    require(pos + 2 <= len(data), "missing HCB extension count")
    n = struct.unpack_from("<h", data, pos)[0]
    require(n >= 0, "negative HCB extension count")
    pos += 2
    records, first = [], {}
    for i in range(n):
        require(pos + 6 <= len(data), "truncated HCB extension")
        word, tag = struct.unpack_from("<Ib", data, pos)
        end = literal_end(data, pos+5, len(data))
        name = bytes(data[pos+6:end-1])
        require(name and b"\0" not in name, "bad HCB extension name")
        first.setdefault(name,i)
        records.append([pos+6,len(name),tag,word])
        pos = end
    require(pos == len(data), "unrecognized HCB extension suffix")
    return dict(records=records,order=[first[name] for name in sorted(first)])


def header(data):
    require(17 <= len(data) <= (64 << 20), "unsupported HCB size")
    end = u32(data, 0)
    require(4 < end <= len(data) - 13, "invalid metadata offset")
    entry, ng, nv, mode, reserved = struct.unpack_from("<IhhBB", data, end)
    require(4 <= entry < end and data[entry] == 1, "entry is not init")
    require(ng >= 0 and nv >= 0, "negative variable count")
    start = literal_end(data, end + 10, len(data))
    require(start + 2 <= len(data), "missing syscall count")
    n = struct.unpack_from("<h", data, start)[0]
    require(n >= 0, "negative syscall count")
    calls = []
    pos = start + 2
    for i in range(n):
        require(pos < len(data) and data[pos] < 128, "invalid syscall arity")
        stop = literal_end(data, pos + 1, len(data))
        name = data[pos + 2:stop - 1]
        require(name and name.isascii() and b"\0" not in name, "invalid syscall name")
        calls.append(dict(id=i, name=name.decode("ascii"), arity=data[pos]))
        pos = stop
    return Header(end, entry, ng, nv, mode, reserved, calls, start, pos, declaration_table(data,pos))


def bind(calls, registry):
    """Exact spelling for these ASCII names. No Windows locale emulation."""
    by_name = {r["name"]: r for r in registry}
    result = []
    for item in calls:
        name = item["name"]
        require(name in by_name, "unknown syscall " + name)
        native = by_name[name]
        require(native["arity"] == item["arity"], "wrong arity for " + name)
        result.append(native)
    return result


def read_script(path):
    path = Path(path)
    require(0 < path.stat().st_size <= (64 << 20), "expected HCB up to 64 MiB")
    return path.read_bytes()


def analyse(data, registry=None, graph=False, threads=False):
    """Two linear passes keep the default scan bounded by one byte per code byte."""
    h = header(data)
    link = bind(h.calls, registry if registry is not None else read_json("syscalls"))
    p, limit = 4, h.end
    boundary = bytearray(limit)
    opcounts = [0] * len(NAMES)
    while p < limit:
        op = data[p]
        if op >= len(WIDTH):
            raise ValueError(f"unknown opcode at {p:#x}")
        boundary[p] = 1
        opcounts[op] += 1
        if op == 1:
            require(p + 3 <= limit and max(data[p + 1], data[p + 2]) < 128,
                    "bad frame size")
        p = p + WIDTH[op] if op != 14 else literal_end(data, p + 1, limit)
    require(p == limit and boundary[h.entry], "truncated instruction or bad entry")
    api_hits = [0] * len(link)
    p = 4
    edges = []
    current = None
    while p < limit:
        op = data[p]
        if graph and op == 1:
            current = dict(pc=p, args=data[p + 1], locals=data[p + 2],
                           calls=Counter(), sys=Counter())
            edges.append(current)
        if op in (2, 6, 7):
            target = u32(data, p + 1)
            if not 4 <= target < limit or not boundary[target] or (op == 2 and data[target] != 1):
                raise ValueError(f"invalid control-flow target at {p:#x}")
            if op == 2 and graph and current:
                current["calls"][target] += 1
        elif op == 3:
            index = struct.unpack_from("<h", data, p + 1)[0]
            if not 0 <= index < len(link):
                raise ValueError(f"invalid syscall id at {p:#x}")
            api_hits[index] += 1
            if graph and current:
                current["sys"][link[index]["name"]] += 1
        p += WIDTH[op] or 2 + data[p + 1]
    counts = Counter()
    for item, total in zip(link, api_hits):
        counts[item["name"]] += total
    result = dict(code_bytes=limit - 4, entry=h.entry, globals=h.globals, volatile=h.volatile,
                  mode=h.mode, reserved=h.reserved, functions=opcounts[1],
                  instructions=sum(opcounts), opcodes=dict(zip(NAMES, opcounts)),
                  declared=len(link), referenced=sum(n > 0 for n in counts.values()),
                  syscall_sites=dict(sorted(counts.items())), tail_bytes=len(data) - h.tail)
    if h.declarations["records"]:
        result["declarations"] = h.declarations
    if graph:
        result["direct_call_graph"] = edges
    if graph or threads:
        from entrypoints import build
        result["thread_graph"] = build(data, h, boundary, link)
    return result
