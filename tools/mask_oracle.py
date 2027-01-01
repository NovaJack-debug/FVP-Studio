"""Trace mounted NVSG type 3 through x86 reading, validation, caching and copy.

Only synthetic read-only BIN and surface buffers. No emulator hook replaces
the engine's loader, decoder, transition math or strided alpha-writing loop.
"""
from unicorn import UC_HOOK_CODE

from oracle import EAX, EIP, ESP, VIDEO, RW, require
from render_oracle import MASK, PIXELS
from resources_oracle import ResourceProbe, STORE


class MountedMask:
    def __init__(self, r, canvas, mounts, seed, planes, pitch, files=None):
        self.r, self.canvas, self.seed = r, canvas, seed
        self.planes = planes
        self.reads, self.allocations, self.completed = [], 0, 0
        self.locked = False
        w, h = r.mask_size = canvas
        n = w*h
        r.pitch = pitch
        require(0 < w <= 3840 and 0 < h <= 2160 and 4*w <= pitch <= 16384 and
                len(seed) == pitch*(h+1), "masked test geometry")
        require(all(len(alpha) == n and len(target) == len(seed) for alpha, target in planes),
                "masked test size")
        r.mounted_mask = self
        r.sweep_budget = 400000000 if n > 1920*1080 else 90000000
        self.files = files or ResourceProbe(r, mounts, limit=0x800000 if n > 1920*1080 else 0x400000)
        for ptr, length in ((MASK, n), (PIXELS, len(seed))):
            r.cpu.mem_map(ptr, (length + 4095) & ~4095, RW)
        for site in (0x42CC4D, 0x42CC72):
            r.cpu.hook_add(UC_HOOK_CODE, self.transfer, begin=site, end=site)

    def transfer(self, cpu, pc, size, _):
        r = self.r
        sp = cpu.reg_read(ESP)
        w, h = self.canvas
        n = w*h
        if pc == 0x42CC4D:
            require(self.allocations == 0 and r.word(sp) == n and not r.word(VIDEO + 0x2D0),
                    "unexpected transition plane allocation")
            self.allocations += 1
        else:
            require(not self.locked and len(self.reads) == self.completed < len(self.planes),
                    "unexpected transition plane transfer")
            log = self.files.restoring
            last = self.files.last if log is None else log[-1]
            require(last and r.word(STORE+4) >= 32+n and
                    r.read(sp, "<3I") == (MASK, r.word(STORE)+32, n), "mask source range")
            src = bytes(cpu.mem_read(r.word(STORE)+32, n))
            require(src == self.planes[self.completed][0], "decoded plane mismatch")
            cpu.mem_write(MASK, src)
            self.reads.append(last)
            self.files.last = None
        r.regs([(EAX, MASK), (EIP, pc+size)])

    def lock(self):
        r = self.r
        require(not self.locked and len(self.reads) == self.completed+1 and
                r.word(VIDEO+0x2D0) == MASK and r.word(STORE) == 0 and not self.files.handles,
                "plane lifetime at LockRect")
        r.cpu.mem_write(PIXELS, self.seed)
        self.locked = True

    def unlock(self):
        require(self.locked, "unpaired mask unlock")
        actual = self.r.cpu.mem_read(PIXELS, len(self.seed))
        expected = self.planes[self.completed][1]
        if actual != expected:
            index = next(i for i, pair in enumerate(zip(actual, expected)) if pair[0] != pair[1])
            raise ValueError(f"mask mismatch row/byte {divmod(index, self.r.pitch)} "
                             f"{actual[index]} vs {expected[index]}")
        self.completed += 1
        self.locked = False

    def finish(self):
        require(not self.locked and self.allocations == 1 and self.completed == len(self.planes)
                and not self.files.handles and self.files.last is None and not self.r.word(STORE),
                "unbalanced mask sequence")
        return self.reads
