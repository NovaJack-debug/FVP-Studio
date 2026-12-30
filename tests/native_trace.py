"""Observe only the fields that the C++ trace exports, in the same order."""
from fixtures import header, require
from oracle import Reference, ENGINE, MANAGER, THREAD, GLOBALS, TEXT, VIDEO


def effect(r, name, i):
    if name.startswith("Prim") and 0 <= i <= 4095:
        addr = ENGINE + 0x61DD64 + 0x34 * i
        return [*r.read(addr + 4, "<5B"), *r.read(addr + 12, "<h"),
                *r.read(addr + 18, "<12h"), *r.read(addr + 46, "<3h"),
                *r.read(addr + 10, "<h"), *r.read(addr + 14, "<2h"), *r.read(addr + 42, "<2h"),
                r.word(ENGINE + 0x651D64)]
    if name == "GraphLoad" and 0 <= i <= 4095:
        return list(r.read(ENGINE + 0x101064 + i * 0x51C + 0x508, "<B"))
    if name == "ExitMode":
        return [*r.read(MANAGER + 0x81, "<B"), *r.read(ENGINE + 0x651D68, "<B")]
    if name in ("Dissolve", "DissolveWait"):
        return [*r.read(ENGINE + 0x101010, "<4i"), *r.read(ENGINE + 0x100FF0, "<4h")]
    if name == "V3DSet":
        return list(r.read(ENGINE + 0x6A65F0, "<3i"))
    if name.startswith("Text") and 0 <= i < 32:
        addr = TEXT + i * 0x648
        return [*r.read(addr + 0x590, "<hBbBBBBIII"), r.read(addr + 0x5A5, "<B")[0],
                r.read(addr + 0x5A4, "<B")[0], r.read(addr + 0x5A6, "<B")[0],
                *r.read(addr + 0x5A8, "<5h"), r.read(addr + 0x5B4, "<h")[0],
                r.read(addr + 0x5D7, "<B")[0], r.read(addr + 0x5DA, "<B")[0],
                r.read(addr + 0x5E0, "<i")[0], *r.read(addr + 0x5E8, "<hh"),
                *r.read(addr + 0x5DC, "<hh"), r.read(addr + 0x5D9, "<B")[0], r.print_lengths[i]]
    if name == "WindowMode":
        return [r.word(VIDEO + 0x1FC), r.read(VIDEO + 0x201, "<B")[0],
                r.read(MANAGER + 0x80, "<B")[0]]
    if name == "SaveThumbSize":
        return list(r.read(VIDEO + 0x2C0, "<2i"))
    if name == "ColorSet" and 0 <= i < 256:
        return [r.word(ENGINE + 0x6A44C0 + i * 4)]
    if name in ("FlagGet", "FlagSet") and 0 <= i < 2048:
        return [(r.read(ENGINE + 0x6A48C0 + (i >> 3), "<B")[0] >> (i & 7)) & 1]
    if name in ("ControlMask", "ControlPulse"):
        return [r.read(MANAGER + 0x458, "<B")[0], r.read(ENGINE + 0xFD8, "<B")[0]]
    return []


def native_trace(image, fixture, available=(), limit=20000):
    """Internal tests pass original synthetic programs from fixtures.py only."""
    h = header(fixture)
    r = Reference(image)
    r.display(h.mode, available)
    r.load_fixture(fixture, h)
    r.init_layers()
    r.graph_source()
    r.start_thread(h.entry)
    r.resume()
    for _ in range(limit):
        at, sp, bp = r.read(THREAD + 0x81C, "<3I")
        require(4 <= at < h.end and sp <= 256 and bp <= sp, "unexpected reference state")
        op = fixture[at]
        row = dict(at=at, op=op)
        if op == 3:
            call = h.calls[int.from_bytes(fixture[at + 1:at + 3], "little")]
            require(sp >= call["arity"], "syscall frame")
            first = THREAD + 8 + 8 * (sp - call["arity"])
            row["native"] = call["name"]
            row["index"] = (r.read(first + 4, "<i")[0] if call["arity"]
                            and r.slot(first)[0] == 2 else -1)
        r.step()
        pc, sp, bp = r.read(THREAD + 0x81C, "<3I")
        require(sp <= 256 and bp <= sp, "invalid reference stack")
        stack = [list(r.slot(THREAD + 8 + i * 8)) for i in range(sp)]
        parent = bp
        while parent:
            frame = r.read(THREAD + 8 * parent, "<BBHI")
            stack[parent - 1] = [7, *frame]
            require(frame[2] < parent, "invalid frame chain")
            parent = frame[2]
        row.update(pc=pc, sp=sp, bp=bp, stack=stack,
                   result=list(r.slot(THREAD + 0x814)),
                   globals=[list(r.slot(GLOBALS + 8 * i)) for i in
                            range(min(8, h.globals + h.volatile))])
        row["yield"] = r.read(THREAD + 0x810, "<B")[0]
        if op == 3:
            row["effect"] = effect(r, row["native"], row["index"])
        yield row
        if row["yield"] and not sp:
            return
        if row["yield"]:
            r.resume()
    raise ValueError("reference instruction budget reached")
