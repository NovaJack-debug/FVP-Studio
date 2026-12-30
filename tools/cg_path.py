"""Find the common VIS setup inside pinned HCB files and report only geometry.

A static match means the instructions exist. It says nothing about how often
a particular branch runs. No commercial script text is emitted or executed.
"""
import argparse
from collections import Counter, deque
from pathlib import Path
import re
import struct

from hcb import NAMES, OPERANDS, ARG_FMT, WIDTH, header
from layout import DB, json_text, read_json, require, select_games


def functions(data):
    h = header(data)
    block, pc, start = [], 4, None
    while pc < h.end:
        op = data[pc]
        if op == 1:
            if start is not None:
                yield start, block
            start, block = pc, []
        if op == 14:
            stop = pc + data[pc+1] + 2
            # Reduce every literal to one boolean, including paths and labels.
            val = bool(re.search(rb"(?:^|[/_])vis", data[pc+2:stop-1].lower().replace(b"\\", b"/")))
        else:
            stop = pc + WIDTH[op]
            args = struct.unpack_from("<" + ARG_FMT[OPERANDS[op]], data, pc+1)
            val = args[0] if args else None
            if op == 3:
                val = h.calls[val]["name"]
        block.append((NAMES[op], val))
        pc = stop
    if start is not None:
        yield start, block


def route(root, goal, children, api):
    # Only direct script calls. Exclude the root's GraphLoad(slot, nil)
    # cleanup and look for paths to a non-literal-nil load or sprite setup.
    seen = {root}
    queue = deque([[root]])
    while queue:
        path = queue.popleft()
        for child in children[path[-1]]:
            if child in seen:
                continue
            seen.add(child)
            if goal in api[child]:
                return [*path, child]
            queue.append([*path, child])
    raise ValueError("no direct-call path to " + goal)


def f32(x):
    return struct.unpack("<f", struct.pack("<f", x))[0]


def inspect(data):
    callers = Counter()
    children, api, pivot_helpers, setup, thumbnails = {}, {}, {}, [], []
    for start, rows in functions(data):
        children[start] = [v for op, v in rows if op == "call"]
        callers.update(children[start])
        api[start] = {v for i, (op, v) in enumerate(rows) if op == "sys" and
                      not (v == "GraphLoad" and rows[i-1][0] == "nil")}
        if "SaveThumbSize" in api[start]:
            for i, row in enumerate(rows):
                if row == ("sys", "SaveThumbSize") and i >= 2 and all(
                        op in ("i8", "i16", "i32") for op, _ in rows[i-2:i]):
                    thumbnails.append([v for _, v in rows[i-2:i]])
        if "PrimSetOP" in api[start]:
            factors = [v for i, (op, v) in enumerate(rows)
                       if op == "f32" and rows[i+1:i+3] == [("mul", None), ("sys", "FloatToInt")]]
            if len(factors) >= 2:
                pivot_helpers[start] = factors[-2:]
        if (rows[0] == ("init", 10) and ("str", True) in rows and
                {"PrimSetZ", "PrimSetRS"} <= api[start]):
            setup.append((start, rows))
    require(len(setup) == 1, "expected one VIS projection function")
    pc, rows = setup[0]
    z = [i for i, row in enumerate(rows) if row == ("sys", "PrimSetZ")]
    require(all(rows[i-2:i] == [("i16", 191), ("local", -5)] for i in z), "unexpected Z operand")
    require(any(rows[i:i+2] == [("i16", 2000), ("setlocal", -5)] for i in range(len(rows))),
            "missing literal depth")
    scales = [rows[i-1][1] for i, row in enumerate(rows)
              if row == ("sys", "PrimSetRS") and rows[i-3:i-1] == [("i16", 191), ("local", -4)]
              and rows[i-1][0] == "i16"]
    require(1000 in scales and len(scales) == len(z), "unexpected projected scale")
    pivot_at, helper = next((i, v) for i, (op, v) in enumerate(rows)
                            if op == "call" and v in pivot_helpers)
    args = rows[:pivot_at]
    if args[-1][0] == "nil":
        args.pop()
    require(args[-3] == ("i16", 191) and all(op == "i16" for op, _ in args[-2:]), "pivot operands")
    units = [v for op, v in args[-2:]]
    # Two builds use the float32 approximation to 2.4. The script calls
    # FloatToInt after the multiplication, e.g. 1920.00012207 becomes 1920.
    pivot = [int(f32(k * n)) for n, k in zip(units, pivot_helpers[helper])]
    require(pivot == [1920, 1080], "unexpected pivot conversion")
    eye, = [target for target in children[pc] if "V3DSet" in api[target]]
    where = rows.index(("call", eye))
    require(rows[where-3:where] == [("i8", 0)]*3, "missing camera reset")
    return dict(hcb_offset=pc, direct_call_sites=callers[pc], layer=191, depth_literal=2000,
                scale_literals=scales, pivot_helper=helper, pivot_units=units,
                pivot_factors_f32=pivot_helpers[helper], pivot_pixels=list(map(int, pivot)),
                camera_helper=eye, camera_args=[0, 0, 0], thumbnail_literals=thumbnails,
                direct_paths={k: route(pc, k, children, api) for k in ("GraphLoad", "PrimSetSprt")})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folders", type=Path, nargs="+")
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    report = {}
    for p, _, data in select_games(args.folders, all_seven=args.write):
        info = report[p["id"]] = inspect(data)
        print(p["id"], hex(info["hcb_offset"]), info["direct_call_sites"], info["pivot_pixels"])
    if args.write:
        (DB / "cg_path.json").write_text(json_text(report), encoding="utf-8", newline="\n")
    else:
        stored = read_json("cg_path")
        require(all(stored[k] == v for k, v in report.items()), "different CG projection report")


if __name__ == "__main__":
    main()
