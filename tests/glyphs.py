"""Procedural coverage masks and blank targets. These cases contain no game art."""
from dataclasses import dataclass
import json
import struct
import subprocess
from fixtures import require


@dataclass(frozen=True)
class Probe:
    w: int = 6
    h: int = 8
    body: int = 8
    ruby: int = 4
    mode: int = 0
    sx: int = 1
    sy: int = 2
    rx: int = -1
    ry: int = 1
    is_ruby: int = 0
    x: int = 3
    y: int = 2
    width: int = 14
    height: int = 12
    dirty: tuple = (14, 12, 0, 0)
    colors: tuple = (0xFFFFFFFF, 0xFF235889, 0x80000000)
    background: int = 0x67312587
    pattern: str = ""

    def digits(self):
        if self.pattern:
            return self.pattern
        return "".join(str(((x * 7 + y * 11 + x * y) // 5) % 4)
                       for y in range(4 * self.h) for x in range(4 * self.w))

    def record(self):
        return " ".join(map(str, (self.w, self.h, self.body, self.ruby, self.mode,
                                  self.sx, self.sy, self.rx, self.ry, self.is_ruby,
                                  self.x, self.y, self.width, self.height, *self.dirty,
                                  *self.colors, self.background, self.digits())))


def glyph_cases():
    basic = ["1100" * 4, "0011" * 4, *(c * 16 for c in "0123"), "0123321001233210"]
    return [Probe(w=1, h=1, body=1, ruby=1, width=1, height=1, x=0, y=0,
                  dirty=(1, 1, 0, 0), pattern=p) for p in basic] + [
        Probe(), Probe(colors=(0xBA562D9C, 0x81C639FC, 0x109922FF), background=0),
        Probe(x=-4), Probe(y=-6), Probe(x=12), Probe(y=10),
        Probe(x=-6), Probe(x=14), Probe(y=12), Probe(y=-8), Probe(x=-2, y=-2),
        Probe(mode=2), Probe(mode=2, is_ruby=1), Probe(is_ruby=1, sy=-2, ry=-2),
        Probe(sx=-5, sy=-1, dirty=(0, 0, 13, 11)), Probe(dirty=(0, 0, 1, 1)),
        Probe(body=5, sx=-3, sy=0), Probe(w=96, h=68, body=64, ruby=32, x=0, y=0,
                                         width=96, height=68, dirty=(96, 68, 0, 0))
    ]


def predictions(model, probes):
    text = "".join(probe.record() + "\n" for probe in probes)
    proc = subprocess.run([str(model), "glyph-batch"], input=text.encode("ascii"),
                          capture_output=True, timeout=20)
    require(proc.returncode == 0, f"glyph model failed: {proc.stderr[:120]}")
    rows = list(map(json.loads, proc.stdout.splitlines()))
    require(len(rows) == len(probes), "glyph result count differs")
    return rows


def observe(reference, probe):
    # A fixed test allocation inside the simulated memory, separate from the VM.
    from oracle import HEAP, TEXT, STACK, ESP, ECX
    r, p = reference, probe
    font, mask, style, pixels = (HEAP + n for n in (0x40000, 0x50000, 0x71000, 0x72000))
    glyph = font + 0x2C
    r.cpu.mem_write(font, bytes(0x6700))
    r.cpu.mem_write(style, bytes(0x28))
    r.cpu.mem_write(TEXT, bytes(0x648))
    r.pack(font + 0x14, "<I", mask)
    r.pack(font + 0x662C, "<2I", p.w, p.h)
    body, edge, shadow = p.colors
    r.pack(style + 12, "<3I", edge, body, shadow)
    data = bytearray(384 * 272)
    digits = bytes(int(x) for x in p.digits())
    for y in range(4 * p.h):
        data[y * 384:y * 384 + p.w * 4] = digits[y * p.w * 4:(y + 1) * p.w * 4]
    r.cpu.mem_write(mask, bytes(data))
    r.regs([(ECX, font), (ESP, STACK)])
    r.pack(STACK, "<II", 0x41A550, style)
    r.run(0x425B80, 0x41A550, 2500000)
    reduced = [v for y in range(p.h) for v in r.read(glyph + y * 384, f"<{p.w}I")]
    r.pack(TEXT + 0x520, "<I", pixels)
    r.pack(TEXT + 0x5DC, "<hh", p.width, p.height)
    r.pack(TEXT + 0x5E8, "<hh", p.x, p.y)
    r.pack(TEXT + 0x630, "<4i", *p.dirty)
    r.pack(style + 2, "<BxB", p.body, p.ruby)
    r.pack(style + 0x14, "<B", p.mode)
    r.pack(style + 0x18, "<hh", p.sx, p.sy)
    r.pack(style + 0x20, "<hxxh", p.rx, p.ry)
    r.cpu.mem_write(pixels, struct.pack("<I", p.background) * p.width * p.height)
    r.regs([(ECX, TEXT), (ESP, STACK)])
    r.pack(STACK, "<4I", 0x41A550, style, glyph, p.is_ruby)
    r.run(0x424550, 0x41A550, 1500000)
    return dict(cursor=list(r.read(TEXT + 0x5E8, "<hh")), dirty=list(r.read(TEXT + 0x630, "<4i")),
                glyph=reduced, pixels=list(r.read(pixels, f"<{p.width * p.height}I")))
