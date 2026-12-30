"""Original tiny test programs. Never load user-supplied HCB into the x86 tests."""
from pathlib import Path
import shlex
import struct
import sys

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
    f.call("TextBuff", 0, 1024, 1024)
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


CASES = (demo, control, numeric, tables, strings, scene, typography, utility,
         window, textflow, entry_args, groups, layer_demo, layer_mix, layer_depth, layer_overlay,
         history, fades, transition)


if __name__ == "__main__":
    output = ROOT / "build" / "demo.hcb"
    output.parent.mkdir(exist_ok=True)
    output.write_bytes(demo())
    (output.parent / "layers.hcb").write_bytes(layer_demo())
    (output.parent / "projected.hcb").write_bytes(projected_card())
    (output.parent / "mix.hcb").write_bytes(layer_mix())
    (output.parent / "overlay.hcb").write_bytes(layer_overlay())
    (output.parent / "history.hcb").write_bytes(history())
    (output.parent / "wipe.hcb").write_bytes(transition("art/wipe", True))
    print("build/demo.hcb ready")
