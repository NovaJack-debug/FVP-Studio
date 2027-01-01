"""Decode only generated measurement packets with the pinned x86 player."""
from array import array
from collections import Counter
from functools import lru_cache
import math
import struct

from layout import require
from oracle import UC_HOOK_CODE, EAX, ESP
from stream_oracle import SilentStream
from silence import build


PROBES = (0x406800, 0x407F30, 0x40A2D0, 0x4171B0, 0x419780, 0x419AC0, 0x417EA0,
          0x415E70, 0x415AF0, 0x415FE0, 0x412230, 0x413BF0, 0x412460, 0x413990, 0x4095F0)
SIZES = tuple(1 << k for k in range(6, 14))
PI = 3.1415927410125732421875


def windows(image):
    require(image.unpack(0x472E20, "<d") == (PI,), "unexpected transform pi")
    require(image.unpack(0x472E10, "<d") == (4.,), "normalization numerator")
    count = 0
    for n, at in zip(SIZES, image.unpack(0x4695E8, "<8I")):
        values = [round(math.sin(math.pi/2 * math.sin(math.pi*(j+.5)/n)**2), 10)
                  for j in range(n//2)]
        require(image.block(at, n*2) == struct.pack(f"<{n//2}f", *values), f"window {n}")
        count += n//2
    return count


@lru_cache(maxsize=8)
def tables(n):
    # Three groups of interleaved cosine/sine pairs and two indices per butterfly.
    trig = []
    for count, base, sign, factor, offset, step in (
            (n//4, PI/n, -1, 1, 0, 4), (n//4, PI/(2*n), 1, 1, 1, 2),
            (n//8, PI/n, -1, .5, 2, 4)):
        for i in range(count):
            a = base*(i*step+offset)
            trig.extend((math.cos(a)*factor, sign*math.sin(a)*factor))
    indices = []
    for j in range(n//8):
        r = int(format(j, f"0{n.bit_length()-2}b")[::-1], 2)
        indices.extend((((~r)&(n//2-1))-1, r))
    return struct.pack(f"<{len(trig)}f", *trig), struct.pack(f"<{len(indices)}i", *indices)


class SignalStream(SilentStream):
    run_limit = None  # Reference.run still bounds each invocation and checks the return PC.

    def __init__(self, image, cfg, block, scale, large=0, coupled=False, paired=False):
        self.params = block, scale, large, coupled, paired
        self.pcm = bytearray()
        self.counts_pcm, self.blocks = Counter(), Counter()
        self.checked = set()
        super().__init__(image, *cfg)
        for pc in PROBES:
            self.r.cpu.hook_add(UC_HOOK_CODE, self.hit, begin=pc, end=pc)

    def observe_rounding(self):
        self.scaled = []
        # The direct little-endian signed PCM16 path stores the double
        # immediately before x87 FLD / FISTP. Enable only for mono_round.
        def sample(cpu, pc, size, _):
            self.scaled.append(self.r.read(cpu.reg_read(ESP)+0x24, "<d")[0])
        self.r.cpu.hook_add(UC_HOOK_CODE, sample, begin=0x408112, end=0x408112)

    def source_bytes(self, samples, rate, channels, comments):
        return build(samples, rate, channels, comments, *self.params)

    def hit(self, cpu, pc, size, _):
        self.counts_pcm[pc] += 1
        if pc != 0x413BF0:
            return
        table, data = self.r.read(cpu.reg_read(ESP)+4, "<II")
        n, log2, trig, indices, scale = self.r.read(table, "<iiIIf")
        require(n in SIZES and log2 == n.bit_length()-1 and scale == 4/n, "MDCT layout")
        require(data == cpu.reg_read(EAX), "unexpected out-of-place transform")
        self.blocks[n] += 1
        key = table, n, trig, indices
        if key not in self.checked:
            for addr, pattern in zip((trig, indices), tables(n)):
                require(cpu.mem_read(addr, len(pattern)) == pattern, f"MDCT table {n}")
            self.checked.add(key)

    def unlocked(self, raw):
        self.pcm.extend(raw)
        self.nonzero += sum(x != 0 for x in array("h", raw))
