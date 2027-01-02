"""Original tiny test programs. Never load user-supplied HCB into the x86 tests."""
from pathlib import Path
import shlex
import struct
import sys
import zlib

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from hcb import ARG_FMT, NAMES, OPERANDS, STUDIO_100, header  # noqa: E402
from layout import read_json, require  # noqa: E402

ARITIES = {item["name"]: item["arity"] for item in read_json("syscalls")}


def literal(text):
    raw = text.encode("ascii")
    require(len(raw) <= 254, "test string too long")
    return bytes([len(raw) + 1]) + raw + b"\0"


class Fixture:
    def __init__(self, mode=14, counts=(4, 0), title="Probe", imports=()):
        self.mode, self.counts, self.title = mode, counts, title
        self.imports = list(imports)
        self.code = bytearray()
        self.labels = {}
        self.fixups = []

    def label(self, name):
        require(name not in self.labels, "duplicate label")
        self.labels[name] = len(self.code) + 4
        return self

    def emit(self, name, *args):
        op = NAMES.index(name)
        kind = OPERANDS[op]
        self.code.append(op)
        if kind == "target":
            self.fixups.append((len(self.code), args[0]))
            self.code += bytes(4)
        elif kind == "api":
            if args[0] not in self.imports:
                self.imports.append(args[0])
            self.code += struct.pack("<h", self.imports.index(args[0]))
        elif kind == "str":
            self.code += literal(args[0])
        else:
            self.code += struct.pack("<" + ARG_FMT[kind], *args)
        return self

    def push(self, item):
        if item is None:
            return self.emit("nil")
        if item is True:
            return self.emit("true")
        if isinstance(item, str):
            return self.emit("str", item)
        if isinstance(item, float):
            return self.emit("f32", item)
        return self.emit("i32", item)

    def call(self, name, *values):
        require(len(values) == ARITIES[name], "incorrect test arity")
        for v in values:
            self.push(v)
        return self.emit("sys", name)

    def spawn(self, index, label):
        self.push(index).push(0)
        self.fixups.append((len(self.code) - 4, label))
        return self.emit("sys", "ThreadStart")

    def finish(self, start="main"):
        b = bytearray(struct.pack("<I", len(self.code) + 4)) + self.code
        for offset, label in self.fixups:
            struct.pack_into("<I", b, offset + 4, self.labels[label])
        b += struct.pack("<IhhBB", self.labels[start], *self.counts, self.mode, 0)
        b += literal(self.title) + struct.pack("<h", len(self.imports))
        for name in self.imports:
            b += bytes([ARITIES[name]]) + literal(name)
        return bytes(b) + b"\0\0"


def demo():
    """Compile the small ASCII-only subset used by demo.fvas, with Studio 1.00 names."""
    settings = {}
    imports = []
    fixture = None
    for line in (ROOT / "tests" / "demo.fvas").read_text(encoding="utf-8-sig").splitlines():
        if not line.strip():
            continue
        name, *args = shlex.split(line)
        if name == ".api":
            require(ARITIES[args[0]] == int(args[1]), "demo arity")
            imports.append(args[0])
        elif name == ".code":
            require(settings[".fvas"] == ["1"] and settings[".encoding"] == ["936"]
                    and settings[".tail"] == ["0000"] and settings[".mode"][1] == "0",
                    "expected the demo format")
            fixture = Fixture(int(settings[".mode"][0]), tuple(map(int, settings[".globals"])),
                              settings[".title"][0], imports)
        elif name.startswith("."):
            settings[name] = args
        elif name.endswith(":"):
            fixture.label(name[:-1])
        else:
            op = STUDIO_100.index(name)
            if OPERANDS[op] == "target":
                args = [args[0].removeprefix("@")]
            elif name == "sys":
                require(args[0] in imports, "undeclared native")
            else:
                args = list(map(int, args))
            fixture.emit(NAMES[op], *args)
    return fixture.finish(settings[".entry"][0])


def control():
    f = Fixture(0xFF, (4, 2))
    f.label("main").emit("init", 0, 2).emit("nop")
    f.emit("i8", -128).emit("i16", -32768).emit("call", "sub").emit("result")
    f.emit("setlocal", 0).emit("local", 0).emit("setglobal", 0)
    f.emit("call", "clear").emit("result").emit("jz", "next")
    f.emit("jmp", "bad")
    f.label("next").push(0).emit("jz", "bad").push(True)
    f.emit("jz", "bad").push(0.0).emit("jz", "bad").push("").emit("jz", "bad")
    f.push(None).emit("jz", "end").label("bad").emit("i8", -1).emit("retv")
    f.label("end").emit("jmp", "return").emit("nop")
    f.label("return").emit("global", 0).emit("retv")
    f.label("sub").emit("init", 2, 1).emit("local", -3).emit("local", -2)
    f.emit("sub").emit("call", "nested").emit("result").emit("retv")
    f.label("nested").emit("init", 1, 0).emit("local", -2).emit("neg").emit("retv")
    f.label("clear").emit("init", 0, 0).emit("ret")
    return f.finish()


def numeric():
    f = Fixture(15, (1, 0))
    f.label("main").emit("init", 0, 0)
    operands = (None, True, 0, 1, -7, 31, 0.0, 1.0, -2.5, 3.25)
    for a in operands:
        f.push(a).emit("neg").emit("setglobal", 0)
    for op in NAMES[26:]:
        for a in operands:
            for b in operands:
                if op in ("div", "mod") and b == 0:
                    continue
                f.push(a).push(b).emit(op).emit("setglobal", 0)
    for op, a, b in (("add", 2147483647, 1), ("sub", -2147483648, 1),
                     ("mul", -2147483648, -1), ("bittest", -2147483648, -1),
                     ("bittest", 1, 32), ("div", -8, 3), ("mod", -8, 3)):
        f.push(a).push(b).emit(op).emit("setglobal", 0)
    f.emit("global", 0).emit("retv")
    return f.finish()


def tables():
    f = Fixture(0, (3, 1))
    f.label("main").emit("init", 0, 1)
    for get, put in (("gtable", "setgtable"), ("ltable", "setltable")):
        for key, value in ((4, 72), (-15, True), (22, 0.25), (4, 99), (1, "z")):
            f.push(key).push(value).emit(put, 0)
            f.push(key).emit(get, 0).emit("setglobal", 1)
        for key in (4, -15, 1, 22, 0, None, 0.25):
            f.push(key).emit(get, 0).emit("setglobal", 1)
    f.emit("global", 0).emit("setglobal", 2)
    f.push(4).push(888).emit("setgtable", 2)
    f.push(4).emit("gtable", 0).emit("retv")
    return f.finish()


def strings():
    f = Fixture(14, (4, 0))
    f.label("main").emit("init", 0, 0)
    for index, part in enumerate(("ab", "cd")):
        f.push(part[0]).push(part[1]).emit("add").emit("setglobal", index)
    for left, right in (("ab", "ab"), ("ab", "cd"), (0, "ab"), ("cd", 1),
                        (0, 1), (True, 1), (1, True), (None, 0), (0, None)):
        for op in ("eq", "ne", "gt", "ge", "lt", "le", "and", "or", "add"):
            for item in (left, right):
                if type(item) is int:
                    f.emit("global", item)
                else:
                    f.push(item)
            f.emit(op).emit("setglobal", 2)
    f.emit("global", 0).emit("dup").emit("add").push("abab").emit("eq").emit("retv")
    return f.finish()


def scene():
    f = Fixture(14, (3, 0))
    f.label("main").emit("init", 0, 0)
    for i in (0, 1, 4095, 4096, -1, None):
        for api, rest in (
            ("PrimSetSprt", (42, -100, 405)), ("PrimSetXY", (65535, None)),
            ("PrimSetXY", (None, -32769)), ("PrimSetUV", (8, 12)),
            ("PrimSetOP", (-3, 0)), ("PrimSetWH", (3840, 2160)),
            ("PrimSetZ", (50,)), ("PrimSetZ", (15000,)), ("PrimSetZ", (True,)),
            ("PrimSetZ", (None,)), ("PrimSetRS", (-3601, 99)),
            ("PrimSetRS2", (7210, 1001, 10001)), ("PrimSetDraw", (0,)),
            ("PrimSetDraw", (2,)), ("PrimSetBlend", (1,)), ("PrimSetBlend", (None,)),
            ("PrimSetAlpha", (0,)), ("PrimSetAlpha", (256,)), ("PrimSetAlpha", (-1,)),
            ("PrimSetSprt", (-2, None, 200)), ("PrimSetSnow", (1, 30, -30)),
            ("PrimSetTile", (-1, 10, 20, 1000, 600)), ("PrimSetText", (31, 9, -8)),
            ("PrimSetUV", (42, 91)), ("PrimSetOP", (42, 91)),
            ("PrimSetText", (32, 88, None)), ("PrimSetNull", ())):
            f.call(api, i, *rest)
    f.emit("ret")
    return f.finish()


def groups():
    f = Fixture().label("main").emit("init", 0, 0)
    for option in (1, 2, 3, 4, None, 0, 5):
        f.call("ExitMode", option)
    f.call("V3DSet", 12, -6, 10).call("V3DSet", None, 0, None)
    for i in (3, 5, 7, 9):
        f.call("PrimSetSprt", i, 21, i, -i)
        f.call("PrimGroupIn", i, 2)
    f.call("GraphLoad", 21, "art/check")
    f.call("PrimGroupIn", 2, 0).call("PrimSetXY", 2, 25, 75)
    f.call("PrimGroupMove", 9, 3).call("PrimSetDraw", 5, 1)
    f.call("PrimGroupMove", 9, 7).call("PrimGroupOut", 5)
    f.call("PrimGroupIn", 5, 2).call("PrimGroupMove", 7, 12)
    f.call("PrimExitGroup", 7).call("PrimSetDraw", 0, 1)
    f.call("PrimGroupOut", 3).call("PrimSetNull", 2)
    for i in (5, 7, 9):
        f.call("PrimSetDraw", i, 0)
    f.call("PrimExitGroup", 0).call("PrimGroupIn", 0, 8)
    f.call("PrimGroupMove", 5, 0).call("PrimGroupIn", 5, -1)
    f.call("GraphLoad", 21, None).call("GraphLoad", 4095, "art/last")
    f.call("GraphLoad", 4096, "art/no").call("GraphLoad", 4095, None)
    return f.emit("ret").finish()


def layer_demo(overlay=False):
    f = Fixture(mode=17).label("main").emit("init", 0, 0)
    f.call("ExitMode", 1)
    f.call("GraphLoad", 21, "art/check")
    f.call("PrimSetNull", 21).call("PrimSetSprt", 21, 21, 0, 0)
    f.call("PrimGroupIn", 21, 0).call("PrimSetDraw", 21, 1)
    if overlay:
        from pattern import overlay_calls
        for name, *values in overlay_calls():
            f.call(name, *values)
    return f.call("ThreadNext").emit("ret").finish()


def layer_overlay():
    return layer_demo(True)


def projected_card(scale=1000, depth=True):
    f = Fixture(mode=14).label("main").emit("init", 0, 0)
    f.call("ExitMode", 1).call("PrimSetNull", 21).call("GraphLoad", 21, "art/check")
    f.call("PrimSetSprt", 21, 21, 0, 0)
    if depth:
        f.call("PrimSetOP", 21, 1920, 1080).call("PrimSetZ", 21, 2000)
    f.call("PrimSetRS", 21, 0, scale)
    if depth:
        f.call("V3DSet", 0, 0, 0)
    f.call("PrimGroupIn", 21, 0).call("PrimSetDraw", 21, 1)
    return f.call("ThreadNext").emit("ret").finish()


def layer_mix():
    f = Fixture().label("main").emit("init", 0, 0)
    f.call("GraphLoad", 7, "art/side")
    f.call("GraphLoad", 12, "art/second")
    f.call("ColorSet", 27, 120, 210, 55, 150)
    f.call("PrimSetTile", 11, 27, 20, 70, 1127, 81)
    f.call("PrimSetAlpha", 11, 129)
    f.call("PrimSetSprt", 10, 7, 950, 90)
    f.call("PrimSetUV", 10, 234, 156).call("PrimSetWH", 10, 128, 296)
    f.call("PrimSetAlpha", 10, 132).call("PrimSetBlend", 10, 1)
    f.call("PrimSetSprt", 20, 12, 300, -100).call("PrimSetDraw", 20, 0)
    f.call("PrimSetSprt", 30, 12, 45, 50).call("PrimSetOP", 30, 50, 80)
    f.call("PrimSetRS2", 30, 900, 1250, 700)
    f.call("PrimGroupIn", 10, 5).call("PrimGroupIn", 11, 5)
    f.call("PrimGroupIn", 20, 5).call("PrimGroupMove", 11, 20)
    f.call("PrimGroupIn", 5, 2).call("PrimGroupIn", 2, 0)
    f.call("PrimSetXY", 2, 100, 80).call("PrimSetXY", 5, 33, -12)
    f.call("TextBuff", 3, 800, 180)
    f.call("PrimSetText", 40, 3, 70, 221).call("PrimGroupIn", 40, 2)
    f.call("PrimExitGroup", 30)
    return f.call("ThreadNext").emit("ret").finish()


def layer_depth():
    f = Fixture().label("main").emit("init", 0, 0)
    f.call("GraphLoad", 9, "art/near")
    f.call("V3DSet", 45, -18, 200)
    f.call("PrimSetSprt", 7, 9, 44, 66).call("PrimSetZ", 7, 1200)
    f.call("PrimSetRS2", 7, 1800, 1500, 800)
    f.call("PrimGroupIn", 7, 2).call("PrimGroupIn", 2, 0)
    f.call("PrimSetXY", 2, 12, -4)
    return f.call("ThreadNext").emit("ret").finish()


def history(transformed=False):
    f = Fixture(mode=17).label("main").emit("init", 0, 0)
    f.call("PrimSetSprt", 14, -1, 0, 0).call("PrimGroupIn", 14, 0)
    if transformed:
        f.call("PrimSetUV", 14, 60, 40).call("PrimSetWH", 14, 1920, 1080)
        f.call("PrimSetOP", 14, 101, 99).call("PrimSetXY", 14, -10, 40)
        f.call("PrimSetRS2", 14, 600, 1300, 775).call("PrimSetAlpha", 14, 134)
    return f.call("ThreadNext").emit("ret").finish()


def fades():
    f = Fixture().label("main").emit("init", 0, 0)
    f.call("DissolveWait", None).emit("result").emit("setglobal", 0)
    for duration, color in ((0, 35), (1, 35), (300000, 255), (300001, 3),
                            (True, 1), (777, 0), (777, 256), (100, None)):
        f.call("Dissolve", duration, color, None, None, None, None, None)
    f.call("Dissolve", 1000, 1, None, 11, 37, 1000, 222)
    f.call("DissolveWait", None).emit("result").emit("setglobal", 1)
    f.call("Dissolve", 1000, None, None, None, None, None, None)
    return f.call("ThreadNext").emit("ret").finish()


def transition(color=1, alternate=None, mode=17):
    f = Fixture(mode=mode).label("main").emit("init", 0, 0)
    f.call("PrimSetTile", 7, 2, 0, 0, 600, 170).call("PrimGroupIn", 7, 0)
    f.call("PrimSetTile", 8, 2, 173, 191, 234, 78).call("PrimExitGroup", 8)
    f.call("Dissolve", 1000, color, alternate, None, None, None, None)
    return f.call("ThreadNext").emit("ret").finish()


def typography():
    f = Fixture()
    f.label("main").emit("init", 0, 0)
    for i in (0, 255, 256, -1):
        f.call("ColorSet", i, 251, 31, 255, 128)
        f.call("ColorSet", i, 258, None, -3, True)
    for i in (0, 31, 32, -1, None):
        for api, rest in (
            ("TextBuff", (1024, 512)), ("TextBuff", (-1, None)),
            ("TextColor", (255, 0, 255)), ("TextColor", (None, 1, 256)),
            ("TextPos", (-2, 33)), ("TextFormat", (-32, 32, 14, 20, -16, 16)),
            ("TextFormat", (9, 33, 65, 0, -17, 0)), ("TextPos", (65534, None)),
            ("TextSpace", (33, -4)), ("TextSpace", (-24, -33)),
            ("TextFunction", (1, 2, 2)), ("TextFunction", (2, -1, 1)),
            ("TextShadowDist", (20,)), ("TextShadowDist", (None,)),
            ("TextOutSize", (12, 8)), ("TextOutSize", (13, 9)),
            ("TextSize", (64, 8)), ("TextSize", (65, 7)), ("TextSize", (12, 32)),
            ("TextSize", (11, 33)), ("TextSize", (84, 20)),
            ("TextFont", (-5, 7)), ("TextFont", (8, -6)), ("TextFont", (1, -1)),
            ("TextSkip", (3,)), ("TextSkip", (4,)), ("TextPause", (1,)),
            ("TextPause", (None,)), ("TextPause", (0,)), ("TextSpeed", (300000,)),
            ("TextSpeed", (300001,)), ("TextSpeed", (-1,)), ("TextClear", ())):
            f.call(api, i, *rest)
    f.emit("ret")
    return f.finish()


def utility():
    f = Fixture()
    f.label("main").emit("init", 0, 0)
    for i in (0, 7, 8, 2047, 2048, -1, None):
        for state in (0, None, True):
            f.call("FlagSet", i, state).call("FlagGet", i).emit("result").emit("setglobal", 0)
    for number in (1.9, -1.9, 0.01, -4, True, None):
        f.call("FloatToInt", number).emit("result").emit("setglobal", 1)
    for val in (0, None, True):
        f.call("ControlMask", val).call("ControlPulse")
    f.call("BREAKPOINT").call("TitleMenu", 2).call("MenuMessSkip", 1)
    f.call("SysAtSkipName", None, None).call("ThreadNext").emit("ret")
    return f.finish()


def window():
    f = Fixture()
    f.label("main").emit("init", 0, 0)
    for op in (0, 2, 1, 2, -1, 2, 3, 4, 6, 5, 6, -2, 7, None, True):
        f.call("WindowMode", op).emit("result").emit("setglobal", 0)
    for w, h in ((20, 15), (19, 30), (128, 72), (200, 150), (200, 151), (None, None)):
        f.call("SaveThumbSize", w, h)
    return f.emit("ret").finish()


def textflow():
    f = Fixture()
    f.label("main").emit("init", 0, 0)
    f.call("TextFontCount").emit("result").emit("setglobal", 1)
    f.call("TextFontGet").emit("result").emit("setglobal", 2)
    f.call("TextBuff", 0, 320, 180)
    f.push("hello").emit("setglobal", 0)
    for name in ("TextPrint", "TextPrint", "TextTest"):
        if name == "TextPrint":
            f.push(0)
        f.emit("global", 0).emit("sys", name).emit("result").emit("setglobal", 3)
    f.push(0).push("a").push("bc").emit("add").emit("sys", "TextPrint")
    f.call("TextPrint", 0, "hello").call("TextTest", "hello").call("TextClear", 0)
    return f.emit("ret").finish()


def entry_args():
    f = Fixture()
    f.label("main").emit("init", 2, 1)
    f.emit("local", -3).emit("local", -2).emit("eq").emit("retv")
    return f.finish()


def sample(ticks, raw=0, repeat=0, wheel=0, point=(0, 0), client=(3840, 2160), pointer_over=1, events=()):
    return (ticks, raw, repeat, wheel, *point, *client, pointer_over, len(events),
            *(value for record in events for value in record))


FRAMES = {
    "timers": [sample(t) for t in (1, 5, 7, 4, 3, 1, 1, 99987, 100000)],
    "input_frames": [
        sample(16, 0x92, 3, -120, (3839, 2159), events=((5, -9, 18), (255, 92, -32768))),
        sample(16, 0xA2, 0x80, 120, (-1, -1)),
        sample(10, 0x80000042, 0x80000000, 1, (-2, 1080)),
        sample(4, 0x60, 0, -1, (1920, 1080), pointer_over=0),
        sample(15, 0x12, point=(1366, 767), client=(1366, 768)),
        sample(9, 0, point=(1365, 768), client=(1366, 768)),
        sample(1, 0xFF, point=(641, 527), client=(1280, 720), events=((2, 7, 8),)),
    ],
    "event_ring": [sample(1, events=tuple((n, n - 6, -n) for n in range(40))) for _ in range(2)],
}


def timers():
    f = Fixture().label("main").emit("init", 0, 0)
    for i in (None, 1.0, -1, 0, 15, 16):
        f.call("TimerGet", i, None).call("TimerGet", i, 77).call("TimerSet", i, 10)
    f.call("TimerSet", 0, 1).call("TimerSet", 7, 100000)
    for duration in (0, -1, None, True, 100001):
        f.call("TimerSet", 15, duration)
    for i in range(len(FRAMES["timers"])):
        if i in (1, 2, 3):
            f.call("TimerSuspend", [None, 1, True][i - 1])
        if i in (4, 5):
            f.call("ExitMode", i - 1)
        if i == 6:
            f.call("ControlPulse")
        f.call("ThreadNext")
        for slot in (0, 7, 15):
            for scale in (None, 0, 1, 33, 10000, 10001):
                f.call("TimerGet", slot, scale)
    return f.emit("ret").finish()


def input_frames():
    f = Fixture(counts=(4, 16)).label("main").emit("init", 0, 0)
    f.call("InputGetEvent").call("CursorChange", 2).call("CursorShow", True)
    for i in range(len(FRAMES["input_frames"])):
        if i in (1, 4):
            f.call("ControlMask", None if i == 1 else 0)
        f.call("ThreadNext")
        for name in ("State", "Down", "Repeat", "Up", "Wheel", "CursX", "CursY", "CursIn"):
            f.call("InputGet" + name)
        if i < 2:
            f.call("InputGetEvent").emit("result").emit("setglobal", 0)
            for k in (0, 1, 2):
                f.push(k).emit("gtable", 0).emit("setglobal", 1 + k)
            f.push(None).emit("setglobal", 0)
        f.call("CursorChange", i - 1).call("CursorShow", (0, None, True)[i % 3])
        f.call("CursorMove", 10, 11, None).call("CursorMove", 110, None, 1)
        f.call("CursorMove", -57, 541, True).call("InputGetCursX")
        f.push(i % 2).emit("setglobal", 19)
    f.call("InputFlash").call("InputGetEvent").call("InputGetWheel")
    return f.emit("ret").finish()


def event_ring():
    f = Fixture().label("main").emit("init", 0, 0)
    for _ in FRAMES["event_ring"]:
        f.call("ThreadNext")
        for _ in range(41):
            f.call("InputGetEvent")
    return f.emit("ret").finish()


def conversion():
    f = Fixture().label("main").emit("init", 0, 0)
    for v in (-2147483648, -31, 0, 9, 123, 2147483647):
        for n in (None, 0, 1, 5, 9, 10, 11, 3.0):
            width = n if type(n) is int and 1 <= n <= 10 else 0
            f.call("IntToText", v, n).emit("result").push(str(v).zfill(width))
            f.emit("eq").emit("setglobal", 0)
    for v in (None, True, 3.5, "text"):
        f.call("IntToText", v, 4)
    for _ in range(32):
        f.call("Rand")
    return f.emit("ret").finish()


FRAMES["occupied_table"] = [sample(1, events=((25, 111, -99),))]


def occupied_table():
    f = Fixture(counts=(8, 0)).label("main").emit("init", 0, 0)
    f.push(0).push(777).emit("setgtable", 0)
    f.call("ThreadNext").call("InputGetEvent").emit("result").emit("setglobal", 1)
    for table in (0, 1):
        for k in (0, 1, 2):
            f.push(k).emit("gtable", table).emit("setglobal", 2 + table * 3 + k)
    return f.emit("ret").finish()


def table_growth():
    f = Fixture().label("main").emit("init", 0, 0)
    for k in range(40):
        f.push(k).push(-k).emit("setgtable", 0)
    for k in range(40):
        f.push(k).emit("gtable", 0).emit("setglobal", 1)
    f.push(None).emit("setglobal", 0)
    f.push(1).push(106).emit("setgtable", 0)
    return f.push(1).emit("gtable", 0).emit("retv").finish()


TRACKS = ("MotionAlpha", "MotionMove", "MotionMoveR", "MotionMoveS2", "MotionMoveZ")
FRAMES["motion_curves"] = [sample(t) for t in (0, 1, 1, 3, 1, 2, 2, 1, 1)]
FRAMES["motion_pause"] = [sample(4), sample(4), sample(5), sample(3), sample(2), sample(2, 2), sample(15)]
FRAMES["motion_edges"] = [sample(t) for t in (150001, 1, 149997, 1, 3, 6)]
FRAMES["animation_links"] = [sample(t) for t in (0, 5, 1, 3, 7, 2, 15, 9)]
FRAMES["camera_curves"] = [sample(t) for _ in range(5) for t in (0, 3, 2, 1, 4, 1)]
FRAMES["camera_control"] = [sample(t) for t in (2, 3, 4, 1, 5, 3, 7)]


def motion_curves():
    f = Fixture().label("main").emit("init", 0, 0)
    for k in range(1, 6):
        f.call("PrimSetSprt", k, 1, -15, 31)
        f.call("MotionAlpha", k, 244, 9, 11, k - 1, None)
        f.call("MotionMove", k, None, 117, 502, -1390, 11, k, None)
        f.call("MotionMoveR", k, -537, 1234, 11, k, None)
        f.call("MotionMoveZ", k, 1207, 391, 11, k, True)
        f.call("MotionMoveS2", k, 999, 2704, 3282, 177, 11, k, None)
    for _ in FRAMES["motion_curves"]:
        f.call("ThreadNext")
        for k in range(1, 6):
            for name in TRACKS:
                f.call(name + "Test", k)
    return f.emit("ret").finish()


def motion_pause():
    f = Fixture().label("main").emit("init", 0, 0)
    for i, parent in ((1, 6), (2, 7), (3, 8)):
        f.call("PrimSetSprt", i, 5, 0, 50).call("PrimGroupIn", i, parent)
        f.call("PrimGroupIn", parent, 0)
        f.call("MotionMove", i, None, None, 123, -54, 23, 1, True if i == 2 else None)
        f.call("MotionAlpha", i, 0, None, 23, None, 1 if i != 2 else None)
    f.call("MotionPause", 6, 1).call("MotionPause", 2, 1).call("MotionPause", 2, None)
    for i, _ in enumerate(FRAMES["motion_pause"]):
        if i == 1:
            f.call("MotionPause", 2, 0).call("MotionPause", 3, True)
        if i == 2:
            f.call("PrimExitGroup", 6).call("ExitMode", 3)
        if i == 3:
            f.call("PrimExitGroup", 0)
        if i == 4:
            f.call("ExitMode", 4).call("MotionPause", 6, 0).call("ControlPulse")
        if i == 5:
            f.call("ControlMask", None).call("MotionMove", 3, 0, 0, 123, 456, 11, 1, None)
        f.call("ThreadNext")
        for k in range(1, 4):
            f.call("MotionMoveTest", k).call("MotionAlphaTest", k).call("MotionPause", k, None)
    return f.emit("ret").finish()


def motion_edges():
    f = Fixture().label("main").emit("init", 0, 0)
    for i in (None, 1.0, -1, 0, 4096):
        f.call("MotionMove", i, 0, 0, -4, 300, 70, 1, None).call("MotionAlpha", i, 1, 2, 5, 0, 1)
    for duration, curve in ((0, 1), (300001, 3), (None, 3), (1, 6), (2, 0), (5, True)):
        f.call("MotionMove", 1, 0, 0, 60, 30, duration, curve, None)
    f.call("PrimSetSprt", 4095, 5, 71, -12)
    f.call("MotionMove", 4095, 3, 4, 123, 55, 17, 1, None)
    f.call("MotionMove", 4095, -32768, 65537, 32767, -65537, 300000, 2, 0)
    f.call("MotionAlpha", 4095, 256, 60, 300000, 0, 0)
    f.call("MotionMoveS2", 4095, 99, 10000, 100, 10001, 300000, 3, None)
    f.call("MotionMoveZ", 4095, None, -1500, 300000, 5, True)
    f.call("MotionMoveR", 4095, -10000, 4000, 300000, 4, True)
    for i in range(len(FRAMES["motion_edges"])):
        if i == 4:
            f.call("MotionMove", 4095, 3, None, None, 45, 17, 5, 1)
            f.call("MotionAlpha", 4095, None, 111, 15, 0, None)
        if i == 5:
            for track in TRACKS:
                f.call(track + "Stop", 4095)
        f.call("ThreadNext")
        for track in TRACKS:
            f.call(track + "Test", 4095)
    return f.emit("ret").finish()


def animation_links():
    f = Fixture().label("main").emit("init", 0, 0)
    f.call("MotionAnim", 1, 91, 2, None)
    for i in (1, 2, 3):
        f.call("PrimSetSprt", i, 20, 100, 200)
        f.call("MotionAnim", i, 11, 6, i - 1)
        f.call("MotionAnim", i, 12, 3, None)
        f.call("MotionAnim", i, 13, 5, -1)
    for i in range(len(FRAMES["animation_links"])):
        if i == 4:
            f.call("ControlPulse")
        if i == 5:
            f.call("MotionAnimStop", 2)
        f.call("ThreadNext")
        for node in (1, 2, 3):
            f.call("MotionAnimTest", node)
    return f.emit("ret").finish()


def camera_curves():
    f = Fixture().label("main").emit("init", 0, 0)
    for k in range(1, 6):
        f.call("V3DSet", 337, -197, 952).call("V3DMotion", -304, 471, 1555, 11, k, None)
        for _ in range(6):
            f.call("ThreadNext").call("V3DMotionTest")
    return f.emit("ret").finish()


def camera_control():
    f = Fixture().label("main").emit("init", 0, 0)
    f.call("V3DSet", 20, 40, 60).call("V3DMotion", 82, None, 17, 10, 1, None)
    for i in range(len(FRAMES["camera_control"])):
        if i in (1, 2):
            f.call("V3DMotionPause", 2 - i).call("V3DMotionPause", None)
        if i == 2:
            f.call("ExitMode", 3)
        if i == 3:
            f.call("ExitMode", 4).call("V3DMotion", None, 512, 305, 80, 3, 0)
        if i == 4:
            f.call("ControlPulse")
        if i == 5:
            f.call("V3DMotionStop").call("V3DMotion", 1, 3, 5, 40, 2, None)
        if i == 6:
            f.call("ControlPulse")
        f.call("ThreadNext").call("V3DMotionTest")
    return f.emit("ret").finish()


def moving_card():
    """One UHD scene that exercises concurrent transforms, redirection and a fade."""
    f = Fixture(mode=17).label("main").emit("init", 0, 0)
    f.call("GraphLoad", 9, "art/moving")
    f.call("PrimSetSprt", 3, 9, 140, 210).call("PrimSetOP", 3, 256, 160)
    f.call("PrimSetZ", 3, 1350).call("PrimGroupIn", 3, 0)
    f.call("V3DSet", 0, 0, 0).call("V3DMotion", 251, 77, 20, 1000, 4, None)
    f.call("MotionMove", 3, None, None, 2650, 1211, 1000, 4, None)
    f.call("MotionMoveZ", 3, None, 950, 1000, 1, None)
    f.call("MotionMoveS2", 3, 1000, 1443, 1000, 1195, 1000, 3, None)
    f.call("MotionMoveR", 3, 0, 315, 1000, 2, None)
    f.call("MotionAlpha", 3, 33, 254, 1000, 0, None)
    f.call("PrimSetTile", 11, 2, 0, 0, 144, 24).call("PrimSetTile", 12, 1, 0, 0, 132, 20)
    f.call("PrimSetTile", 10, 2, 200, 2000, 0, 0).call("PrimGroupIn", 10, 0)
    f.call("MotionAnim", 10, 11, 250, 1).call("MotionAnim", 10, 12, 250, None)
    f.call("MotionMove", 10, None, None, 3500, None, 1000, 1, None)
    return f.call("ThreadNext").emit("ret").finish()


def card(width, height, kind=1, offset=(0, 0), pivot=(0, 0)):
    """Uncompressed test texture with transparent holes at tile corners."""
    header = struct.pack("<4sHHhhhhhh12x", b"NVSG", 1, kind, width, height, *offset, *pivot)
    pixels = bytearray()
    for y in range(height):
        for x in range(width):
            a = (0, 1, 55, 128, 200, 255, 251)[(x + 3 * y) % 7]
            if not (x % 256 or y % 256):
                a = 0
            pixels.extend(((3*x + y) & 255, (x + 7*y) & 255, (255-x-y) & 255))
            if kind:
                pixels.append(a)
    return header + pixels


CARDS = {
    "rgb": {0: card(11, 7, 0, (31, -7), (-1, 9)), 4095: card(25, 9, 1, (-5, 4), (73, -66))},
    "hit_sprite": {12: card(259, 258, 1, (-11, 18), (128, 200))},
    "tile_upload": {17: card(259, 4, 0), 18: card(6, 261, 1)},
}
FRAMES["hit_tiles"] = [sample(1, point=(x, y), client=(1920, 1080)) for x, y in
                       ((12, 28), (112, 78), (111, 78), (127, 85), (128, 85), (127, 86), (0, 0))]
FRAMES["hit_sprite"] = [
    sample(1, point=(2*(x + 119), 2*(y + 278))) for x, y in
    ((-1, 0), (0, 0), (1, 0), (255, 0), (256, 0), (257, 0), (256, 256), (257, 256),
     (258, 257), (259, 257), (258, 258), (1, 1), (2, 2), (3, 0), (4, 0))
] + [sample(1, point=(240, 556), pointer_over=0)]


def rgb():
    f = Fixture().label("main").emit("init", 0, 0)
    f.call("GraphRGB", -1, 100, 100, 100).call("GraphRGB", 7, 0, 0, 0)
    for slot in CARDS["rgb"]:
        f.call("GraphLoad", slot, "art/tint").call("PrimSetSprt", 1, slot, 30, 50)
        for color in ((100, 100, 100), (50, 151, 200), (200, 1, 0), (201, None, -1), (101, 99, 150)):
            f.call("GraphRGB", slot, *color)
        f.call("PrimSetDraw", 1, 1)
        f.call("GraphLoad", slot, "art/restore").call("GraphLoad", slot, None)
    return f.emit("ret").finish()


def tile_upload():
    f = Fixture().label("main").emit("init", 0, 0)
    for slot in CARDS["tile_upload"]:
        f.call("GraphLoad", slot, "art/split").call("GraphRGB", slot, 40, 120, 200)
        f.call("GraphLoad", slot, None)
    return f.emit("ret").finish()


def hit_tiles():
    f = Fixture().label("main").emit("init", 0, 0)
    f.call("PrimSetTile", 2, 1, 12, 28, 16, 8).call("PrimGroupIn", 2, 1)
    f.call("PrimSetXY", 1, 100, 50).call("PrimGroupIn", 1, 0)
    f.call("PrimHit", 2, None).call("PrimHit", 0, 1)
    for _ in FRAMES["hit_tiles"]:
        f.call("ThreadNext").call("PrimHit", 1, None).call("PrimHit", 2, None)
        f.call("PrimSetDraw", 2, 0).call("PrimHit", 2, None).call("PrimHit", 2, 0)
        f.call("PrimHit", 1, None).call("PrimSetDraw", 2, 1)
        f.call("PrimSetDraw", 1, 0).call("PrimHit", 2, True).call("PrimSetDraw", 1, 1)
        f.call("PrimSetAlpha", 2, 0).call("PrimHit", 2, 1).call("PrimSetAlpha", 2, 1)
        f.call("PrimGroupOut", 1).call("PrimHit", 2, True).call("PrimExitGroup", 1)
        f.call("PrimHit", 2, True).call("PrimExitGroup", 0).call("PrimGroupIn", 1, 0)
    return f.emit("ret").finish()


def hit_sprite():
    f = Fixture().label("main").emit("init", 0, 0)
    f.call("GraphLoad", 12, "art/hit").call("PrimSetSprt", 2, 12, 30, 60)
    f.call("PrimGroupIn", 2, 1).call("PrimSetXY", 1, 100, 200).call("PrimGroupIn", 1, 0)
    f.call("PrimSetAlpha", 2, 0).call("PrimSetRS2", 2, 310, 1300, 800)
    f.call("PrimSetZ", 2, 1350).call("PrimSetOP", 2, 256, 256)
    for i in range(len(FRAMES["hit_sprite"])):
        if i == 11:
            f.call("PrimSetWH", 2, 4, 3).call("PrimSetUV", 2, 256, 255)
        if i == 13:
            f.call("PrimSetUV", 2, -2, 0)
        f.call("ThreadNext").call("PrimHit", 2, None)
    return f.emit("ret").finish()


SCHEDULES = {
    "thread_order": [sample(n) for n in (3, 5, 5, 6, 2)],
    "thread_signals": [sample(4) for _ in range(4)],
    "thread_cancel": [sample(n) for n in (1, 1, 2)],
    "thread_overlay": [sample(n) for n in (2, 3, 4, 5, 6)],
    "thread_transition": [sample(n) for n in (3, 4, 3, 2, 1, 1, 1)],
    "thread_replace": [sample(1) for _ in range(3)],
}
FRAMES.update(SCHEDULES)


def thread_order():
    f = Fixture(counts=(8, 0)).label("main").emit("init", 0, 0)
    f.spawn(3, "worker").call("ThreadWait", 10)
    f.emit("global", 0).emit("setglobal", 4).call("ThreadWait", 7)
    f.call("TimerGet", 3, None).emit("result").emit("setglobal", 7).emit("ret")
    f.label("worker").emit("init", 2, 1).emit("local", -2).emit("setglobal", 1)
    f.spawn(1, "lower").spawn(31, "higher")
    f.push(23).emit("setglobal", 0).call("TimerSet", 3, 100).call("ThreadNext")
    f.emit("global", 0).emit("setglobal", 5).call("ThreadExit", None).emit("ret")
    f.label("higher").emit("init", 0, 0)
    f.emit("global", 0).emit("setglobal", 2).push(31).emit("setglobal", 0).emit("ret")
    f.label("lower").emit("init", 0, 0)
    f.emit("global", 0).emit("setglobal", 3).push(1).emit("setglobal", 0).emit("ret")
    return f.finish()


def thread_signals():
    f = Fixture(counts=(8, 0)).label("main").emit("init", 0, 0)
    f.spawn(1, "listener").spawn(2, "sender").spawn(3, "last")
    f.call("ThreadSleep", -77).push(10).emit("setglobal", 0)
    f.call("ThreadRaise", 77).call("ThreadRaise", 99).emit("ret")
    f.label("listener").emit("init", 0, 0).call("ThreadSleep", 77)
    f.emit("global", 0).emit("setglobal", 1).emit("ret")
    f.label("sender").emit("init", 0, 0).call("ThreadRaise", -77).call("ThreadRaise", 99)
    f.call("ThreadWait", 0).call("ThreadWait", -1).call("ThreadSleep", None)
    f.call("ThreadRaise", "ignore").call("ThreadNext").emit("ret")
    f.label("last").emit("init", 0, 0).call("ThreadSleep", 99)
    f.push(99).emit("setglobal", 3).emit("ret")
    return f.finish()


def thread_cancel():
    f = Fixture().label("main").emit("init", 0, 0)
    f.call("ThreadStart", 32, 1).call("ThreadStart", -1, 4).call("ThreadStart", 4, None)
    f.spawn(31, "worker").call("ThreadNext").call("ThreadExit", 31)
    f.call("ThreadExit", 32).call("ThreadExit", 1.0)
    f.push("a").push("b").emit("add").emit("setglobal", 0)
    f.push(0).push(22).emit("setgtable", 1).call("ThreadWait", 2)
    f.call("ThreadExit", None).emit("ret")
    f.label("worker").emit("init", 0, 2)
    f.push("x").push("y").emit("add").emit("setlocal", 0)
    f.push(2).push(9).emit("setltable", 1).call("ThreadSleep", -11).emit("ret")
    return f.finish()


def thread_overlay():
    f = Fixture().label("main").emit("init", 0, 0)
    f.spawn(2, "exit").spawn(3, "child").call("ThreadWait", 8)
    f.push(11).emit("setglobal", 0).emit("ret")
    f.label("exit").emit("init", 0, 0).call("ExitMode", 3).call("ThreadWait", 7)
    f.call("ExitMode", 4).push(22).emit("setglobal", 1).emit("ret")
    f.label("child").emit("init", 0, 0).push(33).emit("setglobal", 2).emit("ret")
    return f.finish()


def thread_transition():
    f = Fixture().label("main").emit("init", 0, 0)
    f.call("Dissolve", 10, None, None, None, None, None, None)
    f.call("DissolveWait", True).call("DissolveWait", None)
    f.call("Dissolve", 30, 1, None, None, None, None, None)
    f.call("ControlPulse").call("DissolveWait", 0)
    f.call("DissolveWait", None).emit("result").emit("setglobal", 0)
    return f.emit("ret").finish()


def thread_replace():
    f = Fixture().label("main").emit("init", 0, 0)
    f.spawn(3, "replace").spawn(4, "ignored").call("ThreadNext").emit("ret")
    f.label("replace").emit("init", 0, 0).spawn(0, "replacement").emit("ret")
    f.label("ignored").emit("init", 0, 0).push(42).emit("setglobal", 1).emit("ret")
    f.label("replacement").emit("init", 0, 0).push(17).emit("setglobal", 2).emit("ret")
    return f.finish()


def backlog():
    f = Fixture().label("main").emit("init", 0, 0)
    f.call("HistoryGet", None, None).call("HistoryGet", 2, 0)
    f.call("HistorySet", 0, "a").call("HistorySet", 0, "speaker")
    f.push(1).push("foo").push("bar").emit("add").emit("sys", "HistorySet")
    f.call("HistorySet", 2, 15).call("HistorySet", 2, -37)
    for k, label in enumerate(("speaker", "foobar")):
        f.call("HistoryGet", k, 0).emit("result").push(label).emit("eq").emit("setglobal", k)
    f.call("HistoryGet", 2, 0).emit("result").emit("setglobal", 2)
    for i in range(1, 104):
        f.call("HistorySet", None, None).call("HistorySet", 2, i)
    for k in (0, 1, 2, 3, None, True):
        for age in (0, 99, 100, -1, None):
            f.call("HistoryGet", k, age)
    return f.call("HistoryGet", 2, 99).emit("result").emit("retv").finish()


def font_selection():
    f = Fixture().label("main").emit("init", 0, 0)
    for i in range(8):
        f.call("TextFontName", i).emit("result").push(f"Face{i}").emit("eq").emit("setglobal", 0)
    for i in (None, -1, 8, 1.0, True):
        f.call("TextFontName", i)
    for i in (7, 8, None, -1, -2, 0, -3, -4, 4, -5, -6, 2.5, True):
        f.call("TextFontSet", i).call("TextFontGet")
    return f.emit("ret").finish()


def packed_characters():
    f = Fixture().label("main").emit("init", 0, 0)
    for slot, text in ((-1, "a"), (32, "!"), (0, "abc"), (0, "xy"), (0, ""), (31, None)):
        f.call("TextSuspendChr", slot, text)
    f.push(31).push("ABC").push("!").emit("add").emit("sys", "TextSuspendChr")
    f.call("TextSuspendChr", 0, "abcdefg")
    f.call("TextSuspendChr", 31, "PAIR")
    return f.emit("ret").finish().replace(b"PAIR", b"\x81\x40\xe1\x45")



def parts_card(width, height, frames, offset):
    header = struct.pack("<4sHHhhhh4xh10x", b"NVSG", 1, 2, width, height, *offset, frames)
    pixels = bytes((i * 77 + z * 39 + (i // 4 + z) * (z + 7)) & 255
                   for z in range(frames) for i in range(width * height * 4))
    return header + pixels


CARDS["parts_select"] = {
    12: card(261, 259), 13: card(7, 7, 0), 1: parts_card(7, 6, 3, (254, 253)),
    2: parts_card(6, 5, 2, (-3, -2)), 3: parts_card(6, 5, 2, (256, 255)),
}
CARDS["parts_motion"] = {14: card(261, 9), 63: parts_card(8, 4, 3, (252, 4))}
CARDS["parts_pool"] = {22: card(2, 2)}
FRAMES["parts_motion"] = [sample(t) for t in (0,1,3,3,2,1,2,1,7,3,1)]
FRAMES["parts_pool"] = [sample(10), sample(1), sample(9)]


def parts_select():
    f = Fixture().label("main").emit("init", 0, 0)
    f.call("GraphLoad", 12, "art/front").call("PrimSetSprt", 1, 12, 10, 20)
    f.call("GraphLoad", 13, "art/bgr")
    for i in range(1, 4):
        f.call("PartsSelect", i, 1).call("PartsAssign", i, 12).call("PartsLoad", i, "art/frames")
        for frame in (0, 1, 2, 255, None, -1):
            f.call("PartsSelect", i, frame)
        f.call("PartsRGB", i, 30, 145, 100).call("PartsRGB", i, -1, None, 201)
        f.call("PartsSelect", i, 0).call("PartsAssign", i, 13).call("PartsSelect", i, 1)
        f.call("PartsMotionPause", i, 1).call("PartsLoad", i, "art/reset").call("PartsLoad", i, None)
    f.call("PartsRGB", 0, 10, 15, 200).call("PartsLoad", -1, None).call("PartsAssign", 64, 3)
    return f.call("PrimSetDraw", 1, 1).emit("ret").finish()


def parts_motion():
    f = Fixture().label("main").emit("init", 0, 0)
    f.call("GraphLoad", 14, "art/face").call("PartsAssign", 63, 14)
    f.call("PartsLoad", 63, "art/expressions").call("PartsSelect", 63, 1)
    f.call("PartsMotion", 63, 2, 10)
    for i, _ in enumerate(FRAMES["parts_motion"]):
        if i == 3:
            f.call("PartsMotionPause", 63, 1)
        elif i == 4:
            f.call("PartsMotionPause", 63, 0)
        elif i == 7:
            f.call("PartsMotion", 63, 0, 15).call("ControlPulse")
        elif i == 8:
            f.call("PartsMotion", 63, 2, 10).call("ExitMode", 3)
        elif i == 9:
            f.call("ExitMode", 4)
        elif i == 10:
            f.call("PartsMotionStop", 63)
        f.call("ThreadNext").call("PartsMotionTest", 63)
    return f.emit("ret").finish()


def parts_pool():
    f = Fixture().label("main").emit("init", 0, 0)
    for i in range(10):
        f.call("PartsMotion", i, i, 10 if i % 2 else 20).call("PartsMotionTest", i)
    f.call("PartsMotionStop", 0).call("PartsMotionStop", 3).call("PartsMotion", 8, 1, 11)
    f.call("PartsMotion", 1, -1, 10).call("PartsMotion", 1, 255, 300001)
    f.call("PartsMotionPause", 1, True).call("PartsMotion", 2, 1, 15)
    for step in range(3):
        f.call("ThreadNext")
        if step == 0:
            f.call("PartsMotion", 10, 1, 20).call("PartsMotion", 11, 1, 15)
            f.call("PartsAssign", 4, -1).call("PartsSelect", 6, None)
        elif step == 1:
            f.call("PartsLoad", 11, 0).call("PartsMotionStop", 10)
        for i in range(12):
            f.call("PartsMotionTest", i)
    return f.emit("ret").finish()



SNOW = (0, 0, 0, 555, 16, 20, 4, 500, 1000, 5, 100, -200, 50, 0, 42, 46, 800, 103)
FRAMES["snow_motion"] = [sample(t) for t in (0, 10, 50, 100, 4, 350, 11, 0)]
FRAMES["snow_recycle"] = [sample(t) for t in (0, 13, 40, 511, 41, 10, 215)]


def snow_motion():
    f = Fixture().label("main").emit("init", 0, 0)
    f.call("Snow", *SNOW).call("SnowStart", 0, None)
    for i in range(len(FRAMES["snow_motion"])):
        if i == 4:
            f.call("ControlPulse")
        if i == 5:
            f.call("SnowStop", 0, True)
        f.call("ThreadNext").call("SnowStart", 0, i)
    return f.call("Rand").call("SnowStop", 0, 0).emit("ret").finish()


def snow_setup():
    f = Fixture().label("main").emit("init", 0, 0)
    f.call("SnowStart", 1, 0).call("SnowStart", 2, 1).call("SnowStop", -1, 0)
    f.call("Snow", 1, 48, 40, 1, 32, 31, 4, 900, 900, 8, 0, 0, 0, 0, 43, 256, None, -1)
    f.call("Snow", *SNOW[:14], None, None, None, None)
    for i, val in enumerate((2, 4097, -1, 4096, 1, 65, 17, 9, 150, 1025, -4097, 4097, None, 1025)):
        f.call("Snow", *SNOW[:i], val, *SNOW[i+1:])
    return f.call("SnowStop", 1, 1).emit("ret").finish()


def snow_recycle():
    f = Fixture().label("main").emit("init", 0, 0)
    f.call("Snow", 1, 90, 50, 27, 11, 19, 5, 880, 930, 12, 100, 100, -30, 21, 0, 255, 900, 55)
    f.call("Snow", 0, 140, 85, 31, 8, 10, 2, 500, 600, 6, -330, 100, 0, 0, None, 128, 510, None)
    f.call("SnowStart", 1, 1).call("SnowStart", 0, 1)
    for i in range(len(FRAMES["snow_recycle"])):
        if i == 3:
            f.call("ControlPulse")
        f.call("ThreadNext").call("SnowStart", 1, i).call("SnowStart", 0, i)
    return f.call("Rand").emit("ret").finish()



FRAMES["snow_limit"] = [sample(16)]


def snow_limit():
    f = Fixture().label("main").emit("init", 0, 0)
    f.call("Snow", 1, 0, 0, 2, 16, 16, 4, 100, 2000, 1024, 50, 100, 5, 10, 10, None, 500, 200)
    f.call("SnowStart", 1, None).call("ThreadNext").call("SnowStop", 1, 12)
    return f.emit("ret").finish()


def snow_layer(mode=17, enabled=True, flat=False):
    f = Fixture(mode=mode).label("main").emit("init", 0, 0)
    f.call("GraphLoad", 555, "art/atlas").call("PrimGroupIn", 1, 0)
    f.call("PrimSetXY", 1, 55, 100).call("PrimSetSnow", 2, 0, 31, -9)
    f.call("PrimSetAlpha", 2, 117).call("PrimGroupIn", 2, 1)
    params = SNOW if not flat else (0, 500, 500, 555, 13, 19, 8, 750, 750, 4, 120, -70, 0, 0,
                                    53, 200, None, None)
    f.call("Snow", *params)
    if enabled:
        f.call("SnowStart", 0, 0)
    return f.call("ThreadNext").emit("ret").finish()



SCHEDULES["stage"] = FRAMES["stage"] = [
    sample(t, point=(i*291, 300 + i*70), client=(2560, 1440))
    for i, t in enumerate((0, 17, 16, 17, 50, 51, 100, 12, 20))
]


def stage():
    """Cooperative script with a moving layer and a cursor under a transition."""
    f = Fixture(mode=17).label("main").emit("init", 0, 0)
    f.call("WindowMode", 1).call("GraphLoad", 8, "art/stage")
    f.call("PrimSetSprt", 2, 8, 1024, 90).call("PrimGroupIn", 2, 0)
    f.call("PrimSetTile", 3, 2, 0, 0, 12, 12).call("PrimGroupIn", 3, 0)
    f.call("Dissolve", 100, None, None, None, None, None, None)
    f.spawn(1, "cursor").spawn(7, "actor").call("DissolveWait", True)
    f.call("PrimSetTile", 4, 2, 85, 1900, 945, 30).call("PrimGroupIn", 4, 0)
    f.call("ThreadWait", 120).call("ThreadExit", 1).call("PrimSetDraw", 3, 0).emit("ret")
    f.label("cursor").emit("init", 0, 0).label("next")
    f.push(3).call("InputGetCursX").emit("result").call("InputGetCursY").emit("result")
    f.emit("sys", "PrimSetXY").call("ThreadNext").emit("jmp", "next")
    f.label("actor").emit("init", 0, 0)
    f.call("MotionMove", 2, None, None, 3320, 1600, 250, 1, None)
    f.call("MotionAlpha", 2, 0, 255, 110, 0, None).call("ThreadWait", 49)
    f.call("MotionPause", 2, 1).call("ThreadWait", 50).call("MotionPause", 2, 0)
    f.call("ThreadWait", 100).call("ControlPulse").emit("ret")
    return f.finish()



def messages():
    f = Fixture().label("main").emit("init", 0, 0)
    f.call("SysProjFolder", "sample").call("SysProjFolder", None)
    f.push("a").push("bc").emit("add").emit("sys", "SysProjFolder")
    f.call("SysProjFolder", 4).call("SysProjFolder", "").call("SysProjFolder", "probe")
    for value in (None, True, 0, -1, 2147483647, -2147483648, 0.25, -17.125, 'a"b', ""):
        f.call("Debmess", "test%", value)
    f.call("Debmess", 1, None)
    f.push("probe").push("test").emit("add").push("p").push("q").emit("add").emit("sys", "Debmess")
    f.push(1).push(2).emit("setgtable", 1)
    f.push("table").emit("global", 1).emit("sys", "Debmess")
    return f.emit("ret").finish()


def click_option():
    f = Fixture().label("main").emit("init", 0, 0)
    f.call("InputSetClick")
    for value in (1, None, 4, -1, 0, True, 1.0, "text", 1, 0):
        f.call("CursorChange", value).call("InputSetClick")
    f.push(1).emit("setglobal", 0).call("InputSetClick")
    f.push(0).emit("setglobal", 0).call("InputSetClick")
    return f.emit("ret").finish()


SCHEDULES["dialog_no"] = FRAMES["dialog_no"] = [
    sample(10, 8, 3, 120, events=((1, 7, 23),)), sample(50, 1, 4, -120)]
SCHEDULES["dialog_yes"] = FRAMES["dialog_yes"] = FRAMES["dialog_no"]


def dialog_no():
    f = Fixture().label("main").emit("init", 0, 0)
    f.call("InputGetState").call("ExitDialog").call("InputGetState").call("InputGetWheel")
    return f.call("InputGetEvent").emit("ret").finish()


def dialog_yes():
    return dialog_no()



FRAMES["input_messages"] = [
    sample(16, events=(("KeyDown", 16, 1), ("KeyDown", 17, 1), ("KeyDown", 13, 2),
                       ("KeyDown", 65, 3), ("LeftDown", 10, 10), ("LeftUp", 23, 45))),
    sample(4, 0x83, events=(("KeyUp", 16, 0), ("KeyDown", 13, 0x40000001),
                            ("RightDown", 0, 0), ("RightUp", -7, 150))),
    sample(9, events=(("LeftDown", 2, 8), ("LeftUp", 30, 40), ("RightDown", 56, 70))),
    sample(1, events=(("KeyDown", 32, 68),)),
    sample(1, events=(("KeyDown", 9, 1), ("KeyDown", 0x70, 2))),
]


def input_messages():
    f = Fixture().label("main").emit("init", 0, 0)
    for i, n in enumerate((4, 3, 3, 64, 4)):
        if i == 2:
            f.call("CursorChange", 1).call("InputSetClick")
        f.call("ThreadNext").call("InputGetState").call("InputGetRepeat")
        for j in range(n):
            f.call("InputGetEvent").emit("result").emit("setglobal", 0)
            if j + 1 < n:
                for field in range(3):
                    f.push(field).emit("gtable", 0).emit("setglobal", 1+field)
            f.push(None).emit("setglobal", 0)
    return f.emit("ret").finish()


FRAMES["key_map"] = [sample(1, events=(("KeyDown", vk, 1),)) for vk in range(256)]


def key_map():
    f = Fixture().label("main").emit("init", 0, 0)
    for _ in range(256):
        f.call("ThreadNext").call("InputGetState").call("InputGetRepeat").call("InputGetEvent")
    return f.emit("ret").finish()


def compressed(raw, level=6, strategy=zlib.Z_DEFAULT_STRATEGY):
    encoder = zlib.compressobj(level, zlib.DEFLATED, 15, 8, strategy)
    stream = encoder.compress(raw[32:]) + encoder.flush()
    return struct.pack("<4sII", b"hzc1", len(raw)-32, 32) + raw[:32] + stream


def archive(items):
    names, data, offsets = bytearray(), bytearray(), []
    for key, raw in sorted(items.items(), key=lambda pair: pair[0].lower()):
        offsets.append((len(names), len(data), len(raw)))
        names.extend(key.encode("ascii") + b"\0")
        data.extend(raw)
    base = 8 + len(items)*12 + len(names)
    entries = b"".join(struct.pack("<III", name, base+start, n) for name, start, n in offsets)
    return struct.pack("<II", len(items), len(names)) + entries + bytes(names + data)


def stripes(w, h, kind=1):
    return card(w, h, kind, (-3, 7), (2, -1))[:32] + b"".join(
        bytes((7, y // 4, 55, 250)[:3+kind])*w for y in range(h))


def asset_pack():
    sheet = parts_card(10, 4, 3, (250, 2))[:32]
    sheet += b"".join(bytes((i*25, 21, 9, 255))*40 for i in range(3))
    return archive({"Apple": compressed(stripes(262, 34)), "bean": card(17, 9, 0),
                    "lime": compressed(sheet), "seed": card(1, 1), "Yellow": compressed(stripes(41, 8, 0))})


MOUNTS = {
    "resources": [("--bin", "art", asset_pack()), ("--loose", "art/seed", compressed(stripes(12, 9))),
                  ("--fallback-bin", "project/art", archive({"Apple": card(9, 3)})),
                  ("--bin", "alt", archive({"top": card(11, 13)}))],
    "alternate": [("--fallback-bin", "probe/cards", asset_pack()),
                  ("--fallback-bin", "project/art", archive({"one": card(4, 2)}))],
    "resource_layer": [("--bin", "art", asset_pack())],
}


def resources():
    f = Fixture().label("main").emit("init", 0, 0)
    f.call("GraphLoad", 7, "ART/Seed").call("GraphLoad", 12, "art/apple")
    f.call("GraphLoad", 6, "alt/top").call("GraphLoad", 7, "Art/BEAN")
    f.call("GraphLoad", 8, "art/Yellow").call("GraphLoad", 7, "art/seed")
    f.call("PartsAssign", 1, 12).call("PartsLoad", 1, "art/lime").call("PartsSelect", 1, 2)
    f.call("PartsLoad", 1, None).call("GraphRGB", 12, 160, 70, 30).call("GraphLoad", 12, None)
    return f.emit("ret").finish()


def alternate():
    f = Fixture().label("main").emit("init", 0, 0)
    f.call("GraphLoad", 5, "art/one").call("SysProjFolder", "probe")
    f.call("GraphLoad", 6, "cards/apple").call("GraphLoad", 7, "cards/Yellow")
    return f.emit("ret").finish()


def resource_layer():
    f = Fixture().label("main").emit("init", 0, 0)
    f.call("GraphLoad", 12, "art/apple")
    f.call("PrimSetSprt", 1, 12, 500, 200).call("PrimGroupIn", 1, 0)
    return f.emit("ret").finish()


MOUNTS["switch_folder"] = [
    ("--fallback-bin", "project/art", archive({"one": card(3, 4, 1)})),
    ("--fallback-bin", "second/art", archive({"two": card(4, 3, 1)})),
]
MOUNTS["index_cache"] = [("--bin", f"pack{i}", archive({"item": card(1+i, 1)})) for i in range(16)]


def switch_folder():
    f = Fixture().label("main").emit("init", 0, 0)
    f.call("GraphLoad", 2, "art/one").call("SysProjFolder", "second")
    f.call("GraphLoad", 2, "art/one")
    return f.emit("ret").finish()


def index_cache():
    f = Fixture().label("main").emit("init", 0, 0)
    for i in (*range(16), 0, 15, 8):
        f.call("GraphLoad", 2, f"pack{i}/item")
    return f.emit("ret").finish()


def glyph_card(w, h, offset):
    header = struct.pack("<4sHHhhhh16x", b"NVSG", 1, 4, w, h, *offset)
    return header + bytes((x+2*y) % 3 != 0 for y in range(h) for x in range(w))


MOUNTS["gaiji"] = [("--bin", "art", archive({
    "a": compressed(glyph_card(16, 9, (1, -2))), "b": glyph_card(4, 7, (0, 0)),
    "c": compressed(glyph_card(32, 32, (-3, 4)))}))]


def gaiji():
    f = Fixture().label("main").emit("init", 0, 0)
    for key, size, path in ((None,16,"art/a"), ("tag",11,"art/a"), ("tag",12,False),
                            ("tag",12,"art/a"), ("tag",64,"art/c"), ("tag",65,"art/a"),
                            ("Tag",12,"art/b"), ("tag",12,"art/b"), ("PAIR",24,"art/c"),
                            ("tag",64,"art/a"), ("bound-string",30,"art/b")):
        f.call("GaijiLoad", key, size, path)
    f.push("t").push("ag").emit("add").push(12)
    f.push("art/").push("c").emit("add").emit("sys", "GaijiLoad")
    return f.emit("ret").finish().replace(b"PAIR", b"\x81\x40\xe1\x45")


def repaint():
    f = Fixture().label("main").emit("init", 0, 0)
    f.call("TextRepaint").call("TextPos", 25, 99, -10)
    for slot in (31, 0, 13):
        f.call("TextBuff", slot, 124, 96).call("TextFormat", slot, 2, 3, 4, slot, 6, 7)
        f.call("TextPos", slot, 34, 42).call("TextRepaint")
    f.call("TextPause", 13, 1).call("TextRepaint").call("TextPause", 13, None)
    f.call("TextClear", 31).call("TextRepaint").call("TextPos", 25, None, None)
    return f.emit("ret").finish()


def layout_lines():
    f = Fixture().label("main").emit("init", 0, 0)
    f.call("ColorSet", 7, 13, 39, 71, 199).call("TextBuff", 1, 58, 124)
    f.call("TextColor", 1, 7, 0, 0).call("TextSize", 1, 16, 8)
    f.call("TextFormat", 1, 1, 2, 5, 3, 1, 2).call("TextSuspendChr", 1, "!")
    f.call("TextPrint", 1, "ABCDEF!~end").call("TextRepaint")
    f.call("TextSize", 1, 12, 8).call("TextColor", 1, 1, 0, 0)
    f.call("TextPrint", 1, "again").call("TextRepaint").call("TextClear", 1)
    f.call("TextPrint", 1, "PAIR").call("TextRepaint")
    return f.emit("ret").finish().replace(b"PAIR", b"\x81\x40\xe1\x45")


def ruby_lines():
    f = Fixture().label("main").emit("init", 0, 0)
    f.call("TextBuff", 1, 58, 128).call("TextSize", 1, 16, 10)
    f.call("TextFormat", 1, 1, 2, 4, 3, 1, 2)
    for mode in (2,1,0):
        f.call("TextClear", 1).call("TextFunction", 1, 0, mode, 0)
        f.call("TextPrint", 1, "a[bc|DEF]G[too long|hi]i")
        f.call("TextRepaint")
    return f.emit("ret").finish()


MOUNTS["gaiji_print"] = MOUNTS["gaiji"]


def gaiji_print():
    f = Fixture().label("main").emit("init", 0, 0)
    f.call("GaijiLoad", "star", 12, "art/a").call("GaijiLoad", "star", 24, "art/c")
    f.call("GaijiLoad", "star", 18, "art/b")
    f.call("TextBuff", 3, 80, 76).call("TextFunction", 3, 1, 0, 0)
    for size in (12, 16, 18, 20, 24, 32):
        f.call("TextClear", 3).call("TextSize", 3, size, None).call("TextPrint", 3, "A<star>Z")
    return f.emit("ret").finish()


SCHEDULES["text_wait"] = FRAMES["text_wait"] = [
    sample(t, key) for t, key in ((2,0), (1,0), (0,0), (15,0), (90,0), (40,0), (7,0), (7,0),
                                 (1,0), (4,1), (6,16), (3,0), (1,0), (5,0), (10,0), (10,0))]
SCHEDULES["text_pulse"] = FRAMES["text_pulse"] = [
    sample(t, key) for t, key in ((16,0), (20,0), (20,0), (3,0), (10,0), (2,0), (1,2), (2,0), (1,0))]


def text_wait():
    f = Fixture().label("main").emit("init", 0, 0)
    f.call("TextBuff", 7, 110, 92).call("TextSize", 7, 12, 8)
    f.call("TextFunction", 7, 0, 0, 2).call("TextSpeed", 7, 500).call("TextSkip", 7, 1)
    f.call("TextPrint", 7, "AB{1}C{}EF~G").call("TextRepaint").call("TextClear", 7)
    return f.emit("ret").finish()


def text_pulse():
    f = Fixture(counts=(4,1)).label("main").emit("init", 0, 0)
    f.push(4).emit("setglobal", 4)
    f.call("TextBuff", 0, 110, 80).call("TextSpeed", 0, -1).call("TextPause", 0, 1)
    f.spawn(2, "other").call("TextPrint", 0, "abcd").call("TextClear", 0)
    f.call("TextPrint", 0, "quick").emit("ret")
    f.label("other").emit("init", 0, 0).call("ThreadNext").call("ThreadNext")
    f.call("TextPause", 0, 0).call("ThreadNext").call("ControlPulse").emit("ret")
    return f.finish()


def text_edges():
    f = Fixture().label("main").emit("init", 0, 0)
    f.call("ColorSet", 1, 238, 244, 252, 255).call("ColorSet", 2, 40, 130, 203, 215)
    f.call("ColorSet", 3, 72, 59, 91, 98).call("TextBuff", 2, 154, 112)
    f.call("TextColor", 2, 1, 2, 3).call("TextFunction", 2, 0, 2, 0)
    for size, edge, shadow in ((16,1,2), (22,4,5), (30,0,5), (24,7,0), (36,12,12)):
        f.call("TextClear", 2).call("TextPos", 2, -3, 0)
        f.call("TextSize", 2, size, 13).call("TextOutSize", 2, edge, min(4,edge))
        f.call("TextShadowDist", 2, shadow).call("TextPrint", 2, "[ab|C] D")
    return f.emit("ret").finish()


def text_clips():
    f = Fixture().label("main").emit("init", 0, 0)
    f.call("TextBuff", 1, 53, 52).call("TextSize", 1, 17, 9)
    f.call("TextFormat", 1, -2, 1, 4, 5, 2, -1).call("TextSuspendChr", 1, "!?")
    for mode, value in ((0,"ABCDE!?~Z"), (1,"[abc|d]abc![x|ab]"), (2,"[t|word]?!~~~"),
                        (2,"abc[no bar"), (1,"[left|bad"), (0, "")):
        f.call("TextClear", 1).call("TextFunction", 1, 0, mode, 0).call("TextPrint", 1, value)
    return f.emit("ret").finish()


def silence(channels=1, rate=8000, padding=False):
    metadata = b"JUNK\x03\0\0\0abc\0" if padding else b""
    align = 2*channels
    fmt = struct.pack("<4sIHHIIHH", b"fmt ", 16, 1, channels, rate, rate*align, align, 16)
    samples = bytes(rate*align//100)
    chunks = metadata + fmt + struct.pack("<4sI", b"data", len(samples)) + samples
    return struct.pack("<4sI4s", b"RIFF", 4+len(chunks), b"WAVE") + chunks


MOUNTS["audio_alias"] = [("--bin", "s", archive({
    "mono": silence(), "pair": silence(2, 44100, True), "invalid": bytes(24)}))]


def audio_alias():
    f = Fixture().label("main").emit("init", 0, 0)
    f.call("AudioState", 0).call("AudioPlay", 0, True).call("AudioType", 0, 4)
    f.call("AudioLoad", 0, "s/mono").call("SoundVol", 36, 50, 0)
    f.call("SoundPlay", 36, None, 0).call("AudioState", 0).call("AudioSilentOn", 0)
    f.call("AudioState", 0).call("SoundStop", 36, 0).call("AudioState", 0)
    f.push(39).push("s/").push("pair").emit("add").emit("sys", "SoundLoad")
    f.call("SoundType", 39, 9).call("AudioVol", 3, 67, 1).call("AudioPlay", 3, 0)
    f.call("SoundTypeVol", 9, 90).call("SoundMasterVol", 80).call("AudioState", 3)
    f.call("SoundSilentOn", 39).call("AudioStop", 3, None).call("AudioState", 3)
    f.call("SoundLoad", 39, None).call("AudioState", 3).call("AudioLoad", 1, "s/invalid")
    f.call("AudioPlay", 1, 1).call("AudioState", 1)
    return f.emit("ret").finish()


for _sound in ("sound_bounds", "sound_fades", "sound_levels", "sound_skip", "sound_groups"):
    MOUNTS[_sound] = MOUNTS["audio_alias"]


def sound_bounds():
    f = Fixture().label("main").emit("init", 0, 0)
    for prefix, limit in (("Audio",4), ("Sound",256)):
        for key in (None, True, 0.0, -1, limit, limit-1):
            f.call(prefix+"Load", key, "s/mono").call(prefix+"Type", key, 8)
            f.call(prefix+"Vol", key, 91, 0).call(prefix+"SilentOn", key)
            if prefix == "Audio":
                f.call("AudioPlay", key, 0).call("AudioState", key)
            else:
                f.call("SoundPlay", key, 1, 300001)
            f.call(prefix+"Stop", key, -1)
        for n in (None, True, 0.0, -1, 10, 101):
            f.call(prefix+"Type", limit-1, n).call(prefix+"Vol", limit-1, n, 300000)
        f.call(prefix+"Load", limit-1, 1)
    for n in (None, True, 0.0, -1, 101):
        f.call("SoundMasterVol", n).call("SoundTypeVol", n, 15).call("SoundTypeVol", 0, n)
    return f.emit("ret").finish()


def sound_levels():
    f = Fixture().label("main").emit("init", 0, 0)
    f.call("AudioLoad", 0, "s/mono").call("AudioPlay", 0, True)
    for master, group in ((100, 100), (70, 89), (1, 100), (20, 5), (10, 3), (0, 0)):
        f.call("SoundMasterVol", master).call("SoundTypeVol", 0, group)
        for level in range(101):
            f.call("SoundVol", 36, level, None)
    return f.emit("ret").finish()


def sound_groups():
    f = Fixture().label("main").emit("init", 0, 0)
    for slot in range(10):
        f.call("SoundLoad", slot, "s/mono").call("SoundType", slot, slot)
        f.call("SoundPlay", slot, slot, 0).call("SoundTypeVol", slot, 70+slot*3)
        f.call("SoundVol", slot, 23+slot, 0)
    f.call("SoundMasterVol", 31)
    for slot in range(10):
        f.call("SoundSilentOn", slot).call("SoundStop", slot, 0)
    return f.emit("ret").finish()


SCHEDULES["sound_fades"] = FRAMES["sound_fades"] = [
    sample(t) for t in (1, 0, 19, 13, 0, 30, 70, 41, 23, 7, 4, 1, 9, 300000, 10)]


def sound_fades():
    f = Fixture().label("main").emit("init", 0, 0)
    f.call("AudioLoad", 2, "s/mono").call("SoundPlay", 38, 0, 100)
    for i in range(len(FRAMES["sound_fades"])):
        if i:
            f.call("ThreadNext")
        if i == 2:
            f.call("SoundMasterVol", 60).call("AudioVol", 2, 13, 90)
        if i == 3:
            f.call("SoundTypeVol", 0, 80).call("SoundVol", 38, 64, 0)
        if i == 6:
            f.call("AudioStop", 2, 80)
        if i == 7:
            f.call("SoundVol", 38, 100, 100)
        if i == 9:
            f.call("AudioStop", 2, 5)
        if i == 11:
            f.call("SoundPlay", 38, None, 9)
        if i == 12:
            f.call("AudioVol", 2, 37, 300000)
        if i == 13:
            f.call("SoundStop", 38, 300001)
        f.call("AudioState", 2)
    return f.emit("ret").finish()


SCHEDULES["sound_skip"] = FRAMES["sound_skip"] = [
    sample(1, 2), sample(10, 0), sample(1, 2), sample(1, 2), sample(10, 0)]


def sound_skip():
    f = Fixture().label("main").emit("init", 0, 0)
    f.call("AudioLoad", 0, "s/mono").call("AudioPlay", 0, None)
    f.call("AudioType", 1, 1).call("AudioLoad", 1, "s/mono").call("AudioPlay", 1, None)
    f.call("ThreadNext").call("AudioPlay", 0, True).call("AudioState", 0).call("AudioState", 1)
    f.call("AudioLoad", 0, "s/mono").call("ThreadNext").call("AudioPlay", 0, True)
    f.call("ControlMask", True).call("ThreadNext")
    f.call("AudioLoad", 0, "s/mono").call("AudioPlay", 0, True).call("AudioState", 0)
    f.call("ThreadNext").call("SoundStop", 36, 0).call("SoundStop", 37, 0)
    return f.emit("ret").finish()


def lip_pool():
    f = Fixture().label("main").emit("init", 0, 0)
    for n in (1, 2, 3, 4, 5):
        f.call("LipAnim", n, n-1 if n < 5 else 0, 4, 6, 5, 7, 6, 9)
    for n in (3, 1):
        f.call("LipAnim", n, None, None, None, None, None, None, None)
    for n in (6, 4, 7):
        f.call("LipAnim", n, 2, 4, 300000, 5, 11, None, 77)
    for pair in ((0, 11), (77, None), (23, 0), (24, 2)):
        f.call("LipAnim", 4, 3, 1, 3, 2, 7, *pair)
    for i in range(6):
        args = [4, 0, 1, 3, 2, 7, 3, 9]
        args[i] = 300001
        f.call("LipAnim", *args)
    f.call("LipSync", 34, 0).call("LipSync", 4, True).call("LipSync", 4, None)
    return f.emit("ret").finish()


MOUNTS["lip_cycle"] = MOUNTS["audio_alias"]
SCHEDULES["lip_cycle"] = FRAMES["lip_cycle"] = [
    sample(t) for t in (1, 2, 3, 4, 18, 32, 7, 3, 2, 5, 8, 1, 0, 0, 13, 1, 1)]


def lip_cycle():
    f = Fixture().label("main").emit("init", 0, 0)
    f.call("AudioLoad", 2, "s/mono").call("SoundPlay", 38, 0, 0)
    for n in (1, 2):
        f.call("PrimSetSprt", n, 3, 10, 20)
        f.call("LipAnim", n, 2, 10, 3, 11, 2, 12 if n == 1 else None, 4)
        f.call("LipSync", n, 0)
    for i in range(1, len(FRAMES["lip_cycle"])):
        f.call("ThreadNext")
        if i in (5, 7):
            f.call("MotionPause", 1, 1 if i == 5 else 0)
        if i == 8:
            f.call("AudioStop", 2, 6)
        if i == 12:
            f.call("AudioPlay", 2, 1)
        if i == 14:
            f.call("ControlPulse")
        if i == 15:
            f.call("LipSync", 1, None).call("LipAnim", 2, None, None, None, None, None, None, None)
        f.call("LipSync", 7, None)
    return f.emit("ret").finish()


MOVIES = {"movie_cycle": {"clips/test": "0102", "loop": "132"}, "movie_fail": {"ok": "1"}}
SCHEDULES["movie_cycle"] = FRAMES["movie_cycle"] = [sample(10)]*10


def movie_cycle():
    f = Fixture().label("main").emit("init", 0, 0)
    f.call("MovieState", 0).call("MovieState", 1)
    f.call("SoundTypeVol", 1, 85).call("SoundMasterVol", 70)
    f.push("clips/").push("test").emit("add").push(None).emit("sys", "Movie")
    for i in range(10):
        if i:
            f.call("ThreadNext")
        if i == 5:
            f.call("SoundMasterVol", 0).call("Movie", "loop", 0)
        if i == 9:
            f.call("MovieStop")
        f.call("MovieState", 0).call("MovieState", 1)
    return f.emit("ret").finish()


def movie_fail():
    f = Fixture().label("main").emit("init", 0, 0)
    for bad in (None, 1, True, "missing"):
        f.call("Movie", bad, None).call("MovieState", 1).call("MovieState", 0)
    f.call("Movie", "ok", True).call("Movie", 0, None).call("MovieState", 1)
    f.call("Movie", "absent", None).call("MovieState", None).call("MovieState", 2)
    f.call("MovieStop").call("MovieStop")
    return f.emit("ret").finish()


def movie_layer(kind="plain", mode=17):
    f = Fixture(mode=mode).label("main").emit("init", 0, 0)
    f.call("PrimSetSprt", 14, -2, 0, 0).call("PrimGroupIn", 14, 0)
    if kind == "transform":
        f.call("PrimSetUV", 14, 60, 40).call("PrimSetWH", 14, 621, 313)
        f.call("PrimSetOP", 14, 101, 99).call("PrimSetXY", 14, -10, 40)
        f.call("PrimSetRS2", 14, 600, 1300, 775).call("PrimSetAlpha", 14, 134)
        f.call("PrimSetBlend", 14, 1)
    if kind == "stretch":
        f.call("PrimSetUV", 14, 200, 100).call("PrimSetWH", 14, 3840, 2160)
    if kind == "hidden":
        f.call("PrimSetAlpha", 14, 0)
    return f.call("ThreadNext").emit("ret").finish()


FRAMES["movie_stage"] = [sample(10, client=(2560,1440))]*8


def movie_stage():
    f = Fixture(mode=17).label("main").emit("init", 0, 0)
    f.call("WindowMode", 1).call("PrimSetSprt", 14, -2, 0, 0).call("PrimGroupIn", 14, 0)
    f.call("Movie", "clip", None)
    for i in range(2, 9):
        f.call("ThreadNext")
        if i == 4:
            f.call("PrimSetWH", 14, 3840, 2160)
        if i == 5:
            f.call("MovieStop")
        if i == 6:
            f.call("Movie", "clip", True)
        if i == 8:
            f.call("PrimSetAlpha", 14, 120)
    return f.emit("ret").finish()


FRAMES["window_stage"] = [
    sample(10, client=(2560, 1440) if fit else (3840, 2160))
    for fit in (0, 0, 1, 1, 0, 0, 1, 0)
]


def window_stage():
    f = Fixture(mode=17).label("main").emit("init", 0, 0)
    f.call("WindowMode", 0).call("GraphLoad", 1, "art/tiles")
    f.call("PrimSetSprt", 5, 1, 13, 27).call("PrimGroupIn", 5, 0)
    f.call("ThreadNext").call("WindowMode", 1)
    f.call("Dissolve", 500, None, None, None, None, None, None)
    f.call("DissolveWait", True)
    f.call("PrimSetXY", 5, 105, 71).call("WindowMode", -1)
    f.call("ThreadNext").call("WindowMode", 0)
    f.call("ThreadNext").call("PrimSetXY", 5, 197, 101)
    f.call("ThreadNext").call("WindowMode", 1)
    f.call("ThreadNext").call("WindowMode", 0)
    return f.call("ThreadNext").emit("ret").finish()


def window_loop(mode=None, background=None, prompt=True, revert=True, overlay=False,
                exit_after=False, click=False, pop=False, sound=False, ruler=False):
    """A visible color tile, a frame counter and states observed before yielding."""
    f = Fixture(17, (8, 32)).label("main").emit("init", 0, 0)
    f.call("ColorSet", 27, 120, 210, 55, 255 if ruler else 150)
    f.call("PrimSetTile", 11, 27, 25, 31, 468, 175).call("PrimGroupIn", 11, 0)
    if ruler:
        f.call("ColorSet", 30, 55, 196, 210, 255)
        f.call("PrimSetTile", 12, 30, 3839, 0, 1, 2160).call("PrimGroupIn", 12, 0)
    f.call("TimerSet", 0, 100000)
    if mode is not None:
        f.call("WindowMode", mode)
    if background is not None:
        f.push(background).emit("setglobal", 8+18)
    if not prompt:
        f.call("ExitMode", 2)
    if not revert:
        f.call("WindowMode", 5)
    if overlay:
        f.call("ExitMode", 3)
    if click:
        f.push(1).emit("setglobal", 0).call("InputSetClick")
    f.push(0).emit("setglobal", 0).label("loop")
    f.emit("global", 0).push(1).emit("add").emit("setglobal", 0)
    f.push(11).emit("global", 0).push(7).emit("sys", "PrimSetXY")
    for i, (name, *args) in enumerate((("ExitMode", 0), ("InputGetWheel",), ("InputGetCursIn",),
                                       ("InputGetRepeat",), ("InputGetState",), ("TimerGet", 0, None),
                                       ("ExitMode", 0)), 1):
        f.call(name, *args).emit("result").emit("setglobal", i)
    if pop:
        f.call("InputGetEvent")
    if sound:
        for frame in (2, 5):
            label = "after" + str(frame)
            f.emit("global", 0).push(frame).emit("eq").emit("jz", label)
            f.call("SoundLoad", 1, "s/mono").call("SoundPlay", 1, True, 100).label(label)
    f.call("ThreadNext")
    if exit_after:
        f.call("ThreadExit", 0)
    return f.emit("jmp", "loop").finish()


def save_limits():
    f = Fixture().label("main").emit("init", 0, 0)
    for i in (None, -1, 1000, 1.0, True, "wrong"):
        f.call("SaveWrite", i).call("Load", i)
        f.call("SaveData", 1, i, None).call("SaveData", 3, 1, i)
    for i in (-1, 4, None, 0.0, True):
        f.call("SaveCreate", i, "skip")
    for i in (-1, 14, None, 0.0, True):
        f.call("SaveData", i, 2, 1)
    for i in range(1, 14):
        f.call("SaveData", i, 999, 4096)
    for i in range(3):
        f.call("SaveCreate", i, "keep").call("SaveCreate", i, None)
    f.call("SaveData", 0, None, None).call("SaveWrite", 999)
    return f.emit("ret").finish()


SCHEDULES["save_catalog"] = FRAMES["save_catalog"] = [sample(7)]*5


def save_catalog():
    f = Fixture().label("main").emit("init", 0, 0)
    f.call("SaveThumbSize", 23, 15)
    f.push(0).push("Ch").push(".1").emit("add").emit("sys", "SaveCreate")
    f.call("SaveCreate", 1, "First").call("SaveCreate", 2, "Note")
    f.call("SaveCreate", 3, 0).call("SaveData", 1, 0, None).call("ThreadNext")
    for i in (1, *range(4, 13)):
        f.call("SaveData", i, 0, None)
        if 4 <= i <= 6:
            f.emit("result").push(("Ch.1", "First", "Note")[i-4]).emit("eq").emit("setglobal", i-4)
    f.call("SaveData", 13, 0, 4095).call("SaveData", 13, 0, 4096)
    f.call("SaveData", 3, 0, 999).call("SaveData", 2, 0, None).call("ThreadNext")
    f.call("SaveData", 0, None, None).call("SaveData", 1, 0, None).call("SaveData", 1, 999, None)
    f.call("SaveData", 13, 999, 0).call("SaveData", 4, 999, None)
    f.call("SaveCreate", 1, "Second").call("SaveCreate", 2, "").call("SaveCreate", 3, None)
    f.call("ThreadNext").call("SaveWrite", 9).call("SaveData", 1, 9, None)
    f.call("SaveData", 13, 9, 1).call("SaveData", 5, 9, None)
    f.emit("result").push("Second").emit("eq").emit("setglobal", 3)
    f.call("SaveData", 0, 0, 0).call("SaveData", 1, 9, None).call("ThreadNext")
    f.call("SaveData", 1, 9, None).call("SaveData", 13, 9, 1)
    f.call("SaveData", 3, 9, 9).call("SaveData", 1, 9, None)
    f.call("SaveData", 3, 8, 999).call("SaveData", 1, 999, None)
    return f.emit("ret").finish()


SCHEDULES["save_resume"] = FRAMES["save_resume"] = [sample(5)]*6


FRAMES["settings_cycle"] = [sample(16) for _ in range(5)]


def settings_cycle(seed=777):
    """The same text address and flags can be revisited with a cold or warm VM."""
    f = Fixture(14, (2, 6)).label("main").emit("init", 0, 0)
    f.call("TextTest", "again").emit("result").emit("setglobal", 1)
    f.emit("global", 2).emit("jz", "first")
    for slot in (0, 7, 8, 2047):
        f.call("FlagGet", slot)
    f.call("WindowMode", 2).call("WindowMode", 6).call("TextFontGet")
    f.emit("global", 2).emit("setglobal", 0).call("ThreadNext").emit("ret")
    f.label("first").push(111).emit("setglobal", 0)
    for i, value in enumerate((True, -193, 0.25, None, 6445), 3):
        f.push(value).emit("setglobal", i)
    # Write the marker after the comparisons. A tag-only push would retain
    # its raw bits in the next slot even though the boolean stayed true.
    f.push(seed).emit("setglobal", 2)
    for slot in (0, 7, 8, 2047):
        f.call("FlagSet", slot, True)
    f.call("WindowMode", -1).call("WindowMode", 5).call("ExitMode", 2)
    f.call("TextFontSet", 6).call("CursorChange", 3).call("SaveThumbSize", 160, 90)
    f.call("SaveCreate", 3, 25).call("ThreadNext").emit("result").emit("jz", "change")
    f.call("FlagGet", 7).call("FlagGet", 128).call("TextFontGet").call("WindowMode", 2)
    f.call("ThreadNext").emit("ret")
    f.label("change").push(222).emit("setglobal", 0).push(999).emit("setglobal", 2)
    f.call("FlagSet", 7, None).call("FlagSet", 128, True).call("TextTest", "extra")
    f.call("TextFontSet", -4).call("WindowMode", 0).call("CursorChange", 1)
    return f.call("Load", 25).emit("ret").finish()


def settings_count(ordinary, system, mode, font):
    f = Fixture(14, (ordinary, system)).label("main").emit("init", 0, 0)
    if ordinary:
        f.push(4321).emit("setglobal", ordinary-1)
    for i in sorted({0, 1, 15, 255, 256, system//2, system-1}):
        if 0 <= i < system:
            f.push(21000+i).emit("setglobal", ordinary+i)
    f.call("FlagSet", 255, True).call("FlagSet", 2047, True).call("TextTest", "first")
    f.call("WindowMode", mode).call("TextFontSet", font)
    return f.call("ThreadNext").emit("ret").finish()


def save_resume(first=111):
    f = Fixture(14, (5, 1)).label("main").emit("init", 0, 1)
    f.push(first).emit("setglobal", 0).push(9).emit("setlocal", 0)
    f.push(5).push(42).emit("setgtable", 1)
    f.push("ab").push("cd").emit("add").emit("setglobal", 2)
    f.push(1).emit("setglobal", 5).call("TimerSet", 3, 1000)
    f.call("SaveThumbSize", 20, 15).call("SaveCreate", 0, "Before")
    f.spawn(1, "worker").call("SaveCreate", 3, 7).call("ThreadNext")
    f.emit("result").emit("jz", "mutate")
    f.emit("local", 0).emit("setglobal", 3)
    f.push(5).emit("gtable", 1).emit("setglobal", 4)
    f.emit("global", 2).push("abcd").emit("eq").emit("setglobal", 2)
    f.call("TimerGet", 3, None).call("SaveData", 4, 7, None)
    f.call("ThreadRaise", 8).call("ThreadNext").emit("ret")
    f.label("mutate").push(222).emit("setglobal", 0).push(33).emit("setlocal", 0)
    f.push(5).push(17).emit("setgtable", 1)
    f.push(88).emit("setglobal", 2).push(2).emit("setglobal", 5)
    f.call("SaveCreate", 0, "After").call("TimerSet", 3, 2000)
    f.call("ThreadExit", 1).call("Load", 7).push(-1).emit("setglobal", 0).emit("ret")
    f.label("worker").emit("init", 0, 0).call("ThreadSleep", 8)
    f.push(333).emit("setglobal", 0).emit("ret")
    return f.finish()


SCHEDULES["save_pending"] = FRAMES["save_pending"] = [sample(2)]*4


def save_pending():
    f = Fixture().label("main").emit("init", 0, 0)
    f.call("SaveWrite", 5).call("SaveWrite", 8).call("ThreadNext")
    f.call("SaveCreate", 3, -1).call("ThreadNext")
    f.call("SaveData", 1, 5, None).call("SaveData", 1, 8, None)
    f.call("SaveData", 13, 8, 123).call("SaveWrite", 999).call("SaveWrite", 0)
    f.call("ThreadNext").call("SaveData", 0, 0, 0)
    f.call("SaveData", 1, 999, None).call("SaveData", 1, 0, None)
    return f.emit("ret").finish()


SCHEDULES["save_scene"] = FRAMES["save_scene"] = [sample(13)]*6


def save_scene():
    f = Fixture().label("main").emit("init", 0, 0)
    f.call("SaveThumbSize", 31, 27).call("SaveCreate", 0, "Motion")
    f.call("HistorySet", 0, "Saved").call("HistorySet", 2, 42)
    f.call("HistorySet", None, None).call("HistorySet", 1, "Next")
    f.call("ColorSet", 5, 255, 3, 5, 7)
    f.call("PrimSetTile", 10, 5, 21, 42, 100, 300).call("PrimGroupIn", 10, 0)
    f.call("PrimSetDraw", 10, True)
    f.call("MotionMove", 10, 21, 42, 121, 242, 100, 1, None)
    f.call("MotionAlpha", 10, 255, 0, 100, 0, None)
    f.call("V3DSet", 33, 44, 55).call("V3DMotion", 133, 244, 355, 100, 1, None)
    f.call("Snow", *SNOW).call("SnowStart", 0, 1)
    f.call("ControlMask", True).call("CursorShow", True)
    f.call("SaveCreate", 3, 23).call("ThreadNext").emit("result").emit("jz", "edit")
    f.call("HistoryGet", 0, 1).emit("result").push("Saved").emit("eq").emit("setglobal", 0)
    f.call("HistoryGet", 2, 1).emit("result").emit("setglobal", 1)
    f.call("HistoryGet", 1, 0).emit("result").push("Next").emit("eq").emit("setglobal", 2)
    f.call("CursorChange", 1).call("ControlPulse")
    f.call("PrimSetDraw", 10, True).call("ColorSet", 5, None, None, None, None)
    f.call("MotionMoveTest", 10).call("MotionAlphaTest", 10).call("V3DMotionTest")
    f.call("SnowStart", 0, 0).call("Rand").call("ThreadNext")
    f.call("PrimSetDraw", 10, True).call("V3DSet", None, None, None)
    f.call("SnowStop", 0, None).emit("ret")
    f.label("edit").call("ColorSet", 5, 17, 39, 111, 71).call("V3DMotionStop")
    f.call("MotionMove", 10, 0, 0, 701, 555, 12, 1, None).call("PrimSetDraw", 10, None)
    f.call("SnowStop", 0, True).call("HistorySet", 1, "Changed")
    f.call("CursorShow", None).call("ControlMask", None).call("Load", 23).emit("ret")
    return f.finish()


SCHEDULES["save_switch"] = FRAMES["save_switch"] = [sample(3)]*8


def save_switch():
    f = Fixture().label("main").emit("init", 0, 0)
    f.call("SaveThumbSize", 200, 150).call("SaveCreate", 0, "A")
    f.call("SaveCreate", 3, 1).call("ThreadNext").emit("result").emit("jz", "new")
    f.call("SaveWrite", 3).call("SaveData", 4, 3, None)
    f.emit("result").push("A").emit("eq").emit("setglobal", 0)
    f.call("SaveData", 5, 3, None).emit("result").push("").emit("eq").emit("setglobal", 1)
    f.call("ThreadNext").call("SaveData", 13, 3, 3).emit("ret")
    f.label("new").call("SaveCreate", 0, "B").call("SaveCreate", 1, "Later")
    f.call("SaveCreate", 3, 2).call("ThreadNext")
    f.call("SaveData", 3, 1, 4).call("SaveData", 2, 1, None)
    f.call("Load", 4).emit("ret")
    return f.finish()


SCHEDULES["save_tracks"] = FRAMES["save_tracks"] = [sample(11)]*6


def save_tracks():
    f = Fixture(14, (6, 0)).label("main").emit("init", 0, 0)
    f.call("SaveThumbSize", 160, 90).call("SaveCreate", 1, "Phase")
    for i in (18, 19, 20):
        f.call("PrimSetTile", i, 2, 15, -20, 42, 17).call("PrimGroupIn", i, 0)
    f.call("MotionAnim", 18, 19, 7, 1).call("MotionAnim", 18, 20, 40, None)
    f.call("MotionMove", 19, 7, -11, 57, 65, 189, 2, True)
    f.call("MotionMoveS2", 19, 1000, 1750, 700, 850, 191, 3, None)
    f.call("MotionMoveR", 19, -10, 379, 173, 4, True)
    f.call("MotionMoveZ", 19, 20, 660, 203, 5, None)
    f.call("MotionAlpha", 20, 70, 149, 317, 1, True)
    f.call("SaveCreate", 3, 42).call("ThreadNext").emit("result").emit("jz", "change")
    for i, (op, target) in enumerate((("Anim",18), ("Move",19), ("MoveS2",19),
                                      ("MoveR",19), ("MoveZ",19), ("Alpha",20))):
        f.call("Motion"+op+"Test", target).emit("result").emit("setglobal", i)
    f.call("ThreadNext").call("PrimSetDraw", 19, 1).call("PrimSetDraw", 18, 1).emit("ret")
    f.label("change").call("MotionAnimStop", 18).call("MotionMoveStop", 19)
    f.call("MotionMoveRStop", 19).call("MotionAlphaStop", 20)
    f.call("Load", 42).emit("ret")
    return f.finish()


MOUNTS["save_images"] = MOUNTS["resource_layer"]
MOUNTS["save_media"] = MOUNTS["audio_alias"]
MOUNTS["save_words"] = MOUNTS["gaiji"]
MOVIES["save_media"] = {"clip": "10000000001"}
for _save in ("save_images","save_media","save_words"):
    SCHEDULES[_save] = FRAMES[_save] = [sample(11)]*6


def save_images():
    f = Fixture().label("main").emit("init", 0, 0)
    f.call("SaveThumbSize", 200, 113)
    f.call("GraphLoad", 12, "art/apple").call("GraphRGB", 12, 160, 70, 30)
    f.call("GraphLoad", 3, "art/bean").call("PrimSetSprt", 1, 12, 5, 7).call("PrimGroupIn", 1, 0)
    f.call("PartsAssign", 1, 12).call("PartsLoad", 1, "art/lime")
    f.call("PartsRGB", 1, 50, 80, 120).call("PartsSelect", 1, 1)
    f.call("PartsMotion", 1, 2, 300).call("SaveCreate", 3, 54).call("ThreadNext")
    f.emit("result").emit("jz", "change")
    f.call("PartsMotionTest", 1).call("PartsMotionStop", 1)
    f.call("GraphRGB", 3, None, None, None).call("GraphRGB", 12, None, None, None)
    f.call("PartsSelect", 1, 2).call("ThreadNext").emit("ret")
    f.label("change").call("PartsLoad", 1, None).call("GraphLoad", 12, None)
    f.call("GraphLoad", 3, None).call("Load", 54).emit("ret")
    return f.finish()


def save_media():
    f = Fixture().label("main").emit("init", 0, 0)
    f.call("SoundLoad", 7, "s/mono").call("SoundType", 7, 1).call("SoundVol", 7, 63, 0)
    f.call("SoundPlay", 7, True, 0).call("AudioLoad", 1, "s/pair").call("AudioPlay", 1, None)
    f.call("Movie", "clip", True)
    f.call("SaveCreate", 3, 55).call("ThreadNext").emit("result").emit("jz", "change")
    f.call("MovieState", 0).call("MovieState", 1).call("SoundType", 7, None)
    f.call("AudioState", 1).call("SoundVol", 7, None, None).call("ThreadNext").emit("ret")
    f.label("change").call("SoundLoad", 7, None).call("AudioLoad", 1, None)
    f.call("MovieStop").call("Load", 55).emit("ret")
    return f.finish()


def save_words():
    f = Fixture().label("main").emit("init", 0, 0)
    f.call("GaijiLoad", "star", 12, "art/a").call("GaijiLoad", "star", 24, "art/c")
    f.call("TextBuff", 3, 160, 76).call("TextFunction", 3, 1, 0, 0)
    f.call("TextSize", 3, 12, 10).call("TextPrint", 3, "A<star>Z")
    f.call("SaveCreate", 3, 56).call("ThreadNext").emit("result").emit("jz", "change")
    f.call("TextRepaint").call("TextPrint", 3, "OK").call("ThreadNext").emit("ret")
    f.label("change").call("TextClear", 3).call("Load", 56).emit("ret")
    return f.finish()


MOUNTS["save_voices"] = MOUNTS["audio_alias"]
for _save in ("save_voices", "save_styled", "save_threads", "save_overwrite", "save_typing"):
    SCHEDULES[_save] = FRAMES[_save] = [sample(13)]*7


def save_voices():
    f = Fixture().label("main").emit("init", 0, 0)
    for n in range(4):
        f.call("AudioLoad", n, "s/mono").call("AudioType", n, int(n >= 2))
        f.call("AudioPlay", n, True if n == 3 else None)
    f.call("AudioSilentOn", 1).call("AudioSilentOn", 3)
    f.call("SoundLoad", 17, "s/pair").call("SoundType", 17, 3)
    f.call("SoundLoad", 18, "s/pair").call("SoundPlay", 18, True, 100).call("SoundStop", 18, 0)
    f.call("SaveCreate", 3, 57).call("ThreadNext").emit("result").emit("jz", "remove")
    for n in range(4):
        f.call("AudioState", n).emit("result").emit("setglobal", n)
    for i in (17, 18):
        f.call("SoundType", i, None)
    f.call("ThreadNext").call("AudioVol", 0, None, 0).call("AudioVol", 3, None, 0).emit("ret")
    f.label("remove")
    for n in (17, 18, 36, 37, 38, 39):
        f.call("SoundLoad", n, None)
    return f.call("Load", 57).emit("ret").finish()


def save_styled():
    f = Fixture().label("main").emit("init", 0, 0)
    f.call("ColorSet", 5, 255, 180, 97, 128).call("TextBuff", 4, 128, 220)
    f.call("TextFormat", 4, 1, -1, 6, 3, 2, -2).call("TextFunction", 4, 0, 2, 1)
    f.call("TextFont", 4, -3, -4).call("TextSize", 4, 15, 11)
    f.call("TextColor", 4, 5, 1, 0).call("TextSuspendChr", 4, ".,!?")
    f.call("TextPrint", 4, "[ab|XYZ]Q").call("TextFunction", 4, 0, 0, 0)
    f.call("TextSpace", 4, 2, 3).call("TextColor", 4, 1, 5, 0)
    f.call("TextOutSize", 4, 1, 2).call("TextShadowDist", 4, 2)
    f.call("TextPrint", 4, "ABC").call("TextSkip", 4, 2).call("TextPause", 4, 1)
    f.call("TextPos", 4, 41, 37).call("TextBuff", 9, 128, 96).call("TextPrint", 9, "Z")
    f.call("SaveCreate", 3, 58).call("ThreadNext").emit("result").emit("jz", "remove")
    f.call("TextPause", 4, None).call("TextRepaint").call("TextPrint", 4, "Q!")
    f.call("ThreadNext").emit("ret")
    f.label("remove").call("TextClear", 4).call("TextClear", 9)
    f.call("TextColor", 4, 0, 0, 0).call("TextSuspendChr", 4, "a")
    return f.call("Load", 58).emit("ret").finish()


def save_threads():
    f = Fixture(14, (7, 0)).label("main").emit("init", 0, 1)
    f.push("ab").push("cd").emit("add").emit("setglobal", 0)
    f.push(1).push(42).emit("setgtable", 1)
    f.spawn(6, "worker").spawn(31, "last").call("SaveCreate", 3, 59).call("ThreadNext")
    f.emit("result").emit("jz", "remove")
    f.call("ThreadRaise", 11).call("ThreadRaise", 73).call("ThreadNext").emit("ret")
    f.label("remove").call("ThreadExit", 6).call("ThreadExit", 31)
    f.call("Load", 59).emit("ret")
    f.label("worker").emit("init", 0, 2)
    f.emit("global", 0).emit("setlocal", 0).emit("global", 1).emit("setlocal", 1)
    f.push("xy").push("zw").emit("add").emit("call", "nested")
    f.emit("result").emit("setglobal", 2).emit("local", 0).push("abcd").emit("eq")
    f.emit("setglobal", 3).push(1).emit("ltable", 1).emit("setglobal", 4).emit("ret")
    f.label("nested").emit("init", 1, 1)
    for k in (11, -9, 13, 4):
        f.push(k).push(3*k).emit("setltable", 0)
    f.push(11).emit("ltable", 0).emit("setglobal", 5)
    f.call("ThreadSleep", 11).emit("local", -2).push("xyzw").emit("eq").emit("retv")
    f.label("last").emit("init", 0, 1)
    f.push("3").push("1").emit("add").emit("setlocal", 0).call("ThreadSleep", 73)
    f.emit("local", 0).push("31").emit("eq").emit("setglobal", 6)
    return f.emit("ret").finish()


def save_overwrite():
    f = Fixture().label("main").emit("init", 0, 0)
    f.call("SaveCreate", 1, "First").call("SaveCreate", 3, 60).call("ThreadNext")
    f.call("SaveCreate", 1, "B").call("SaveCreate", 3, 60).call("ThreadNext")
    f.emit("result").emit("jz", "remove")
    f.call("SaveData", 5, 60, 0).emit("result").push("B").emit("eq").emit("setglobal", 0)
    f.call("ThreadNext").emit("ret")
    f.label("remove").call("SaveCreate", 1, "C")
    return f.call("Load", 60).emit("ret").finish()


SCHEDULES["save_stage"] = FRAMES["save_stage"] = [
    sample(t, client=(2560,1440)) for t in (0, 100, 50, 60, 40, 100, 250, 200)
]


def save_stage(layered=False):
    """Move an opaque tile in the far quarter of a Studio UHD scene, save and restore."""
    f = Fixture(mode=17).label("main").emit("init", 0, 0)
    f.call("WindowMode", 1).call("ColorSet", 30, 55, 196, 210, 255)
    f.call("ColorSet", 31, 240, 60, 50, 255)
    f.call("PrimSetTile", 7, 30, 3100, 1800, 150, 90).call("PrimGroupIn", 7, 0)
    f.call("PrimSetTile", 8, 30, 3839, 0, 1, 2160).call("PrimGroupIn", 8, 0)
    if layered:
        f.call("PrimSetTile", 9, 31, 135, 75, 12, 6).call("PrimExitGroup", 9)
    f.call("MotionMove", 7, 3100, 1800, 3600, 2050, 500, 1, None).call("ThreadNext")
    f.call("SaveThumbSize", 160, 90).call("SaveCreate", 3, 62).call("ThreadNext")
    f.emit("result").emit("jz", "remove")
    f.call("MotionMoveTest", 7).call("ThreadNext").call("ThreadNext").emit("ret")
    f.label("remove").call("MotionMoveStop", 7).call("PrimSetDraw", 8, 0)
    if layered:
        f.call("PrimSetXY", 9, 19, 23)
        f.call("Dissolve", 1000, 30, None, 11, 37, 1000, 222)
    f.call("PrimSetTile", 7, 31, 31, 18, 150, 90).call("Load", 62)
    return f.emit("ret").finish()


FRAMES["load_layers"] = FRAMES["save_stage"]


def load_layers():
    return save_stage(layered=True)


def stage_header():
    """Embed only this original fixture in the fixed-input Windows probe."""
    data = save_stage()
    rows = ["    " + ", ".join(f"0x{b:02x}" for b in data[i:i+16]) + ","
            for i in range(0, len(data), 16)]
    ticks = ", ".join(str(row[0]) for row in FRAMES["save_stage"])
    return "\n".join(("// Generated by tests/fixtures.py stage_header() from the original save_stage script.",
                      "#pragma once", "constexpr unsigned char save_stage_hcb[] = {", *rows,
                      "};", "constexpr int save_stage_ticks[] = {" + ticks + "};", ""))


FONT_TICKS = (8, 13, 26, 250, 1, 2, 1, 3)


def font_stage():
    """One original layer at the bottom right of a 1920x1080 script canvas."""
    f = Fixture().label("main").emit("init", 0, 0)
    f.call("ColorSet", 1, 245, 250, 255, 255).call("ColorSet", 2, 46, 158, 208, 225)
    f.call("ColorSet", 3, 15, 53, 93, 135).call("TextBuff", 1, 241, 87)
    f.call("PrimSetText", 40, 1, 1679, 993).call("PrimGroupIn", 40, 0)
    f.call("TextColor", 1, 1, 2, 3).call("TextSize", 1, 28, 12)
    f.call("TextFormat", 1, 1, 2, 3, 0, 0, 1).call("TextFunction", 1, 0, 2, 0)
    f.call("TextOutSize", 1, 2, 1).call("TextShadowDist", 1, 2)
    f.call("TextSpeed", 1, 1000).call("TextPrint", 1, "Wi[ab|@@] 4K##")
    f.call("TextSpeed", 1, 0).call("TextRepaint").call("ThreadNext")
    f.call("TextClear", 1).call("ThreadNext")
    f.call("TextPos", 1, -3, 49).call("TextFunction", 1, 0, 0, 0)
    f.call("TextPrint", 1, "jT~").call("ThreadNext").call("ThreadNext")
    return f.emit("ret").finish().replace(b"@@", "日".encode("cp932")).replace(b"##", "月".encode("cp932"))


def font_header():
    data = font_stage()
    rows = ["    " + ", ".join(f"0x{b:02x}" for b in data[i:i+16]) + ","
            for i in range(0, len(data), 16)]
    ticks = ", ".join(map(str, FONT_TICKS))
    return "\n".join(("// Generated by tests/fixtures.py font_header() from an original test.",
                      "#pragma once", "constexpr unsigned char font_stage_hcb[] = {", *rows,
                      "};", "constexpr int font_ticks[] = {" + ticks + "};", ""))


def window_header():
    """Fixed 4K scene with a moving tile and one pixel at the right boundary."""
    data = window_loop(ruler=True)
    rows = ["    " + ", ".join(f"0x{b:02x}" for b in data[i:i+16]) + ","
            for i in range(0, len(data), 16)]
    return "\n".join(("// Generated by tests/fixtures.py window_header() from an original test.",
                      "#pragma once", "constexpr unsigned char window_hcb[] = {", *rows, "};", ""))


def save_typing():
    f = Fixture().label("main").emit("init", 0, 0)
    f.call("TextBuff", 2, 160, 96).call("TextSpeed", 2, 1000)
    f.spawn(8, "other").call("SaveCreate", 3, 61).call("ThreadNext")
    f.emit("result").emit("jz", "remove")
    f.call("TextSkip", 2, None).call("ThreadNext").call("ThreadNext").emit("ret")
    f.label("remove").call("TextClear", 2).call("Load", 61).emit("ret")
    f.label("other").emit("init", 0, 0).call("TextPrint", 2, "STILL TYPING")
    return f.push(88).emit("setglobal", 0).emit("ret").finish()


CASES = (demo, control, numeric, tables, strings, scene, typography, utility,
         save_voices, save_styled, save_threads, save_overwrite, save_typing,
         save_images, save_media, save_words, save_stage,
         save_scene, save_switch, save_tracks,
         save_limits, save_catalog, save_resume, save_pending,
         movie_cycle, movie_fail,
         lip_pool, lip_cycle,
         sound_bounds, sound_fades, sound_skip, sound_levels, sound_groups,
         audio_alias,
         text_edges, text_clips,
         layout_lines, ruby_lines, gaiji_print, text_wait, text_pulse,
         gaiji, repaint,
         switch_folder, index_cache,
         resources, alternate, resource_layer,
         input_messages, key_map,
         messages, click_option, dialog_no, dialog_yes,
         stage,
         snow_limit, snow_layer,
         snow_motion, snow_setup, snow_recycle,
         parts_select, parts_motion, parts_pool,
         backlog, font_selection, packed_characters,
         thread_order, thread_signals, thread_cancel, thread_overlay, thread_transition, thread_replace,
         rgb, tile_upload, hit_tiles, hit_sprite,
         moving_card,
         motion_curves, motion_pause, motion_edges, animation_links, camera_curves, camera_control,
         occupied_table, table_growth,
         conversion, timers, input_frames, event_ring,
         window, textflow, entry_args, groups, layer_demo, layer_mix, layer_depth, layer_overlay,
         history, fades, transition)


def frame_text(frames):
    return "".join(" ".join(map(str, row)) + "\n" for row in frames)


if __name__ == "__main__":
    output = ROOT / "build" / "demo.hcb"
    output.parent.mkdir(exist_ok=True)
    output.write_bytes(demo())
    import cell_cases
    for name,data,steps in (("cells",cell_cases.script(),3),
                            ("cells-slot",cell_cases.slot_script(),4)):
        (output.parent / (name+".hcb")).write_bytes(data)
        (output.parent / (name+".frames")).write_text(frame_text([sample(8)]*steps), encoding="ascii", newline="\n")
    import thread_cases
    (output.parent / "thread-tree.hcb").write_bytes(thread_cases.tree())
    (output.parent / "thread-tree.frames").write_text(frame_text([sample(8)]*3), encoding="ascii", newline="\n")
    import pair_cases
    target,reference,_,_,pair_frames = pair_cases.sample_pair("inside")
    (output.parent / "thread-target.hcb").write_bytes(target)
    (output.parent / "thread-reference.hcb").write_bytes(reference)
    (output.parent / "thread-target.frames").write_text(frame_text(pair_frames), encoding="ascii", newline="\n")
    import pool_cases
    for name, probe in (("pool", pool_cases.chain(3, True)), ("pool-resume", pool_cases.resume()),
                        ("pool-event", pool_cases.event_after_call())):
        (output.parent / (name + ".hcb")).write_bytes(probe.data)
        (output.parent / (name + ".frames")).write_text(frame_text(probe.frames), encoding="ascii", newline="\n")
    import declaration_cases
    (output.parent / "names.hcb").write_bytes(
        declaration_cases.fixture(declaration_cases.cases()["order"]))
    (output.parent / "window-loop.hcb").write_bytes(window_loop())
    (output.parent / "font-stage.hcb").write_bytes(font_stage())
    import catalog_cases
    import codepage_cases
    import mask_cases
    import plate_cases
    plate_cases.write_plate(output.parent)
    import session_cases
    (output.parent / "session-start.hcb").write_bytes(session_cases.setup())
    (output.parent / "session-start.steps").write_bytes(session_cases.messages([session_cases.idle(),("quit",)]))
    (output.parent / "session.hcb").write_bytes(session_cases.scene(save=True))
    (output.parent / "session.steps").write_bytes(session_cases.messages([
        session_cases.idle(),session_cases.idle(),session_cases.idle(),session_cases.child(15),
        session_cases.idle(),session_cases.idle(),("quit",)]))
    import film_cases
    clip = film_cases.cases()["restore"]
    (output.parent / "movie-reload.hcb").write_bytes(clip.script)
    (output.parent / "movie-reload.steps").write_bytes(film_cases.messages(clip.steps))
    (output.parent / "movie-rgb24.bin").write_bytes(clip.clips["clip"].raw())
    import timed_movies
    (output.parent / "wmv-once.hcb").write_bytes(timed_movies.play_once())
    clock = timed_movies.cases()["skip"][0]
    (output.parent / "wmv-clock.hcb").write_bytes(clock.script)
    (output.parent / "wmv-clock.steps").write_bytes(film_cases.messages(clock.steps))
    (output.parent / "wmv-clock.bin").write_bytes(clock.clips["clip"].raw())
    (output.parent / "wmv-clock.frames").write_text(" ".join(map(str,timed_movies.TIMES)),encoding="ascii")
    import wmv_streams
    uhd,_ = wmv_streams.full(wmv_streams.TestClip(output.parent,*wmv_streams.SIZES["uhd"]),film_cases.HD)
    (output.parent / "wmv-uhd.hcb").write_bytes(uhd.script)
    (output.parent / "wmv-uhd.steps").write_bytes(film_cases.messages(uhd.steps))
    import slider_cases
    slider_cases.write_demo(output.parent)
    import mixed_cases
    for name, save in (("mixed",False), ("mixed-load",True)):
        (output.parent/f"{name}.hcb").write_bytes(mixed_cases.scene(14,save))
        (output.parent/f"{name}.bin").write_bytes(mixed_cases.assets(14,save))
        (output.parent/f"{name}.frames").write_text(frame_text(mixed_cases.timeline(14,save)),
                                                   encoding="ascii",newline="\n")
    import idle_cases
    idle_stage = idle_cases.cases()["switch"]
    (output.parent / "idle.hcb").write_bytes(idle_stage.script)
    (output.parent / "idle.bin").write_bytes(idle_stage.mounts[0][2])
    (output.parent / "idle.steps").write_bytes(idle_cases.messages(idle_stage.steps))
    import cycle_cases
    (output.parent / "cycle.hcb").write_bytes(cycle_cases.stage())
    (output.parent / "cycle.bin").write_bytes(cycle_cases.assets())
    (output.parent / "cycle.frames").write_text(frame_text(cycle_cases.timeline()),
                                                 encoding="ascii", newline="\n")
    (output.parent / "window.nvsg").write_bytes(card(399,150))
    import reload_cases
    (output.parent / "reload.hcb").write_bytes(reload_cases.restore_stage())
    (output.parent / "reload.bin").write_bytes(reload_cases.assets())
    (output.parent / "reload.frames").write_text(frame_text(reload_cases.timeline()),
                                                  encoding="ascii", newline="\n")
    import graph_cases
    (output.parent / "tiles.hcb").write_bytes(graph_cases.stage())
    (output.parent / "tiles.bin").write_bytes(graph_cases.pack())
    (output.parent / "tiles.frames").write_text(frame_text(graph_cases.timeline(14)),
                                                 encoding="ascii", newline="\n")
    (output.parent / "alpha.hcb").write_bytes(graph_cases.ramp())
    (output.parent / "alpha.nvsg").write_bytes(graph_cases.ramp_asset())
    (output.parent / "masks.hcb").write_bytes(mask_cases.stage())
    (output.parent / "masks.bin").write_bytes(mask_cases.pack(mask_cases.HD))
    (output.parent / "masks.frames").write_text(frame_text(mask_cases.timeline(mask_cases.HD)),
                                                 encoding="ascii", newline="\n")
    (output.parent / "font-catalog.hcb").write_bytes(catalog_cases.mixed())
    (output.parent / "font-catalog.txt").write_bytes(catalog_cases.encoded(catalog_cases.tables()["mixed"]))
    (output.parent / "codepage.hcb").write_bytes(codepage_cases.script())
    (output.parent / "font-stage.frames").write_text(frame_text([sample(t) for t in FONT_TICKS]),
                                                      encoding="ascii", newline="\n")
    (output.parent / "layers.hcb").write_bytes(layer_demo())
    (output.parent / "resources.hcb").write_bytes(resource_layer())
    (output.parent / "art.bin").write_bytes(asset_pack())
    (output.parent / "moving.hcb").write_bytes(moving_card())
    for name, make in (("input", input_frames), ("schedule", thread_order), ("hit", hit_sprite),
                       ("parts", parts_motion), ("snow", snow_motion), ("stage", stage),
                       ("text", text_wait), ("text-pulse", text_pulse), ("voice", sound_fades),
                       ("lip", lip_cycle), ("movie", movie_cycle), ("film", movie_stage),
                       ("settings", settings_cycle),
                       ("save", save_resume), ("catalog", save_catalog), ("save-scene", save_scene),
                       ("save-tracks", save_tracks),
                       ("save-images", save_images), ("save-media", save_media), ("save-words", save_words),
                       ("save-stage", save_stage), ("load-layers", load_layers), ("save-threads", save_threads),
                       ("save-styled", save_styled), ("save-typing", save_typing),
                       ("save-voices", save_voices), ("save-overwrite", save_overwrite),
                       ("window", window_stage)):
        (output.parent / (name + ".hcb")).write_bytes(make())
        (output.parent / (name + ".frames")).write_text(frame_text(FRAMES[make.__name__]), encoding="ascii")
        for slot, raw in CARDS.get(make.__name__, {}).items():
            (output.parent / f"{name}-{slot}.nvsg").write_bytes(raw)
    import rotation_cases, preview_cases
    (output.parent / "dial.hcb").write_bytes(rotation_cases.script())
    (output.parent / "dial-4k.hcb").write_bytes(rotation_cases.script(17))
    (output.parent / "dial-target.hcb").write_bytes(rotation_cases.script(style="inside"))
    (output.parent / "dial-reference.hcb").write_bytes(rotation_cases.script(reference=True))
    (output.parent / "dial.bin").write_bytes(rotation_cases.assets())
    (output.parent / "dial.frames").write_text(frame_text(rotation_cases.timeline()), encoding="ascii")
    (output.parent / "previews.hcb").write_bytes(preview_cases.series(14))
    (output.parent / "previews-4k.hcb").write_bytes(preview_cases.series(17))
    (output.parent / "previews.frames").write_text(frame_text(preview_cases.frames()), encoding="ascii")
    (output.parent / "flakes.hcb").write_bytes(snow_layer())
    (output.parent / "ruby.hcb").write_bytes(ruby_lines())
    (output.parent / "gaiji.hcb").write_bytes(gaiji_print())
    (output.parent / "glyphs.bin").write_bytes(MOUNTS["gaiji"][0][2])
    (output.parent / "sound.bin").write_bytes(MOUNTS["audio_alias"][0][2])
    from silence import blank
    (output.parent / "silence.ogg").write_bytes(blank(tags=("LOOPSTART=22050", "LOOPEND=44100")))
    (output.parent / "projected.hcb").write_bytes(projected_card())
    (output.parent / "mix.hcb").write_bytes(layer_mix())
    (output.parent / "overlay.hcb").write_bytes(layer_overlay())
    (output.parent / "history.hcb").write_bytes(history())
    (output.parent / "movie-layer.hcb").write_bytes(movie_layer())
    (output.parent / "wipe.hcb").write_bytes(transition("art/wipe", True))
    print("build/demo.hcb ready")
