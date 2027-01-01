"""Synthetic save slots for the pinned 32-bit test CPU.

Run the native snapshot serializers in both directions. Supply a fixed
time, padded test pixels and an in-memory byte store.
Never pass names to a host file API or read existing save files.
"""
from unicorn import UC_HOOK_CODE
from oracle import (EAX, EBX, ECX, EDX, EIP, ESI, ESP, STACK, ENGINE, MANAGER, VIDEO, RW, require)
from layout import read_json
from graph_oracle import SLOTS, PITCH
from system_oracle import byte_stats

BUFFER = 0x7000000
HEAP = BUFFER + 0x200000
SURFACE = HEAP + 0x200000
STRIDE = 832
NAMES = {"SaveCreate", "SaveData", "SaveWrite", "Load"}

FORMATS = (0x43833D, 0x438509, 0x43889D, 0x43D478, 0x43D49F, 0x43F812, 0x43EEC8)
READ = (0x43837C, 0x43838B, 0x43839A, 0x4383A9, 0x4383B8, 0x4383C7, 0x4383DA, 0x438404,
        0x438422, 0x43844C, 0x43846A, 0x438492, 0x4388E1, 0x4388FF, 0x43891D, 0x438978)
SEEK = (0x4388CA, 0x4388EE, 0x43890C, 0x43892A)
ALLOC = (0x4470EB, 0x447C05)
FREE = (0x4471D2, 0x448371)
SITES = (0x438347, 0x4388A7, 0x4384A0, 0x43897B, 0x438516, 0x43D4B6,
         0x43C151, 0x43DEA5, 0x4255DE, 0x425668, 0x42CE4A, 0x43E17F, 0x43E66F, 0x43F821,
         0x43F837, 0x43F83C, 0x43EED7, 0x43EEDC, 0x43F431, 0x4389AB, 0x447800)
OPEN_FILE = (0x433FD4, 0x433FF0, 0x4344DD)
FILE_IO = OPEN_FILE + (0x434040, 0x434047, 0x434547, 0x434564, 0x43456B)
HEAP_IO = (0x434075, 0x43407C, 0x434096, 0x43409D, 0x4340A8, 0x4340AF, 0x43452A, 0x434531)


# First instruction for every section in the two directions. The example
# offsets in this file belong solely to the initial save_resume snapshot.
LAYOUT = read_json("save_layout")
SECTIONS = [(s["key"], 0x400000 + s["write_rva"], 0x400000 + s["read_rva"]) for s in LAYOUT]


class MemoryFiles:
    """Win32 file and buffer imports shared by the slot and settings probes."""
    def __init__(self, r, file_base):
        self.r, self.file_base = r, file_base
        self.system = file_base is None
        self.buffer = BUFFER + (0x800000 if self.system else 0)
        self.disk = {}
        self.writes = self.loads = 0
        self.opened = self.handle = None
        self.operations = []
        for pc in FILE_IO + HEAP_IO:
            r.cpu.hook_add(UC_HOOK_CODE, self.file_io, begin=pc, end=pc)

    def after_write(self, key):
        pass

    def after_read(self, key):
        pass

    def file_io(self, cpu, pc, size, _):
        """Run both native file wrappers. Mock only imports over an in-memory store."""
        r = self.r
        if getattr(r, "settings_io", False) != self.system:
            return
        if pc in HEAP_IO and cpu.reg_read(ESI) != self.file_base:
            return
        sp = cpu.reg_read(ESP)
        a, b, c, d, e = r.read(sp, "<5I")
        result, drop = 1, 0
        if pc in (0x434075, 0x434096, 0x4340A8, 0x43452A):
            result = 1234
        elif pc in (0x43407C, 0x434531):
            require((a,b,c) == (1234,0,self.buffer), "release slot buffer")
            drop = 3
        elif pc in (0x43409D, 0x4340AF):
            drop = 3 if pc == 0x43409D else 4
            length = c if drop == 3 else d
            require(a == 1234 and not b and (drop == 3 or c == self.buffer)
                    and 0 < length <= HEAP-BUFFER, "slot buffer size")
            result = self.buffer  # same reserved region, including on shrink
        elif pc in OPEN_FILE:
            mode = (1, 5, 3)[OPEN_FILE.index(pc)]
            key = self.index(a)
            access, shared = (0x80000000, 1) if mode == 3 else (0xC0000000, 0)
            require((b,c,d,e,*r.read(sp+20, "<II")) == (access, shared, 0, mode, 0x8000000, 0),
                    "unexpected slot open mode")
            require(self.handle is None and self.opened is None, "overlapping slot handles")
            result, drop = 43, 7
            if mode == 1 and key in self.disk:
                result = 0xFFFFFFFF
            else:
                require(mode == 1 or key in self.disk, "missing slot")
                self.handle = (key, mode)
            self.operations.append([mode, key, int(result == 43)])
        else:
            require(self.handle is not None and a == 43, "missing slot handle")
            key, mode = self.handle
            if pc in (0x434047, 0x43456B):
                require((pc == 0x43456B) == (mode == 3), "close mode")
                self.handle = None
                drop = 1
            elif pc == 0x434547:
                require(mode == 3 and not b, "GetFileSize")
                result, drop = len(self.disk[key]), 2
            else:
                require(not e and b == self.buffer and c == r.word(self.file_base + 4)
                        and 0 < c < HEAP-BUFFER, "slot transfer size")
                if pc == 0x434040:
                    require(mode in (1,5) and c == self.length, "WriteFile length")
                    self.disk[key] = bytes(cpu.mem_read(b, c))
                    self.after_write(key)
                    self.writes += 1
                else:
                    require(pc == 0x434564 and mode == 3 and c == len(self.disk[key]), "ReadFile")
                    cpu.mem_write(b, self.disk[key])
                    self.after_read(key)
                    self.length = c
                    self.loads += 1
                r.pack(d, "<I", c)
                drop = 5
        r.regs([(ESP, sp+4*drop), (EAX, result), (EIP, pc+size)])


class SaveProbe(MemoryFiles):
    def after_write(self, key):
        self.headers[key] = self.prefix
        self.layouts[key] = self.sections.copy()

    def after_read(self, key):
        self.prefix = self.headers[key]
        self.sections = self.layouts[key].copy()

    def __init__(self, r, check_layout=False, render=False, load_samples=None):
        self.render = render
        self.fade = None
        if load_samples:
            from load_oracle import LoadProbe
            require(render, "load phases require a render target")
            self.fade = LoadProbe(r, load_samples)
        self.check_layout = check_layout
        self.r, self.heap = r, HEAP
        super().__init__(r, ENGINE)
        self.headers = {}
        self.sections, self.layouts = {}, {}
        self.prefix = b""
        self.writes = self.loads = 0
        self.last = [-1, 0, 0, 0]
        self.opened = None
        self.cursor = 0
        self.reloads = []
        r.cpu.mem_map(BUFFER, SURFACE + 0x20000 - BUFFER, RW)
        r.pack(ENGINE, "<4I", BUFFER, HEAP-BUFFER, 0, 4096)
        r.pack(ENGINE+0xFB4, "<3I", *([0x481364]*3))
        r.pack(ENGINE+0xFD0, "<II", 96, 72)
        r.pack(MANAGER+0x458, "<B", 1)
        r.pack(VIDEO+0x2C0, "<II", 96, 72)
        if not render:
            r.pack(VIDEO+0x23C, "<I", SURFACE+0x1FF00)
            r.pack(SURFACE+0x1FF00, "<I", SURFACE+0x1FF00)
        r.pack(MANAGER+0x6A7E64, "<I", SURFACE+0x1FF80)
        r.cpu.mem_write(SURFACE+0x1FF80, b"fixture\0")
        for pc in SITES + FORMATS + READ + SEEK + ALLOC + FREE:
            r.cpu.hook_add(UC_HOOK_CODE, self.external, begin=pc, end=pc)

        for name, writer, reader in SECTIONS:
            r.cpu.hook_add(UC_HOOK_CODE, self.mark, name, begin=writer, end=writer)
            r.cpu.hook_add(UC_HOOK_CODE, self.compare, name, begin=reader, end=reader)

    def mark(self, cpu, pc, size, name):
        self.sections[name] = self.r.word(ENGINE+8)
        if name == "end":
            require(list(self.sections) == [row[0] for row in SECTIONS], "save section order")
            offsets = list(self.sections.values())
            for field, a, b in zip(LAYOUT, offsets, offsets[1:]):
                require(b >= a, "save cursor regression")
                if field["fixed"]:
                    require(b - a == field["sample_length"], "wrong " + field["key"] + " size")
            if self.check_layout:
                require(offsets == [s["sample_offset"] for s in LAYOUT], "save_resume layout drift")

    def compare(self, cpu, pc, size, name):
        if name == "date":
            self.seen = set()
        if name in self.seen and name == "text":  # shared loop head for all 32 text slots
            return
        cursor = 0 if name == "date" else self.r.word(ENGINE+8)
        if name == "globals":  # EDX already includes the skipped thumbnail
            cursor = cpu.reg_read(EDX)
        require(cursor == self.sections[name], f"{name} position {cursor} != {self.sections[name]}")
        self.seen.add(name)
        if name == "end":
            require(self.seen == set(self.sections), "load section coverage")

    def index(self, ptr):
        name = self.r.cstring(ptr)
        require(name.startswith(b"fixture/save/s") and name.endswith(b".bin")
                and len(name) == 21 and name[-7:-4].isdigit(), "unexpected slot name")
        return int(name[-7:-4])

    def external(self, cpu, pc, size, _):
        r, sp = self.r, cpu.reg_read(ESP)
        drop, result, target = 0, 0, pc+size
        if getattr(r, "settings_io", False):
            return
        if pc in ALLOC + FREE + (0x447800,):
            target = r.word(sp)
            drop = 1
            if pc in ALLOC:
                n = r.word(sp+4)
                result = self.heap
                self.heap += (n+15) & ~15
                require(n <= 150*200*4 and self.heap <= SURFACE, "slot allocation budget")
            elif pc == 0x447800:
                dst, src, n = r.read(sp+4, "<III")
                require(n <= 0x40000, "slot copy budget")
                if n:
                    cpu.mem_write(dst, bytes(cpu.mem_read(src, n)))
                result = dst
        elif pc in FORMATS:
            dst, fmt, root, slot = r.read(sp, "<4I")
            require(r.cstring(fmt) == b"%s/save/s%03d.bin" and r.cstring(root) == b"fixture"
                    and slot <= 999, "slot arguments")
            data = b"fixture/save/s%03d.bin" % slot
            cpu.mem_write(dst, data+b"\0")
            result = len(data)
        elif pc in (0x438347, 0x4388A7):
            key = self.index(r.word(sp))
            require(self.opened is None, "nested open")
            self.opened = self.disk.get(key)
            self.cursor = 0
            result = 42 if self.opened is not None else 0xFFFFFFFF
        elif pc in READ:
            handle, dst, n, done, ov = r.read(sp, "<5I")
            require(handle == 42 and not ov and self.opened is not None, "slot read")
            raw = self.opened[self.cursor:self.cursor+n]
            require(len(raw) == n, "short fixture read")
            if n:
                cpu.mem_write(dst, raw)
            r.pack(done, "<I", n)
            self.cursor += n
            result, drop = 1, 5
        elif pc in SEEK:
            handle, n, high, mode = r.read(sp, "<4I")
            require((handle, high) == (42, 0) and mode <= 1, "slot seek")
            self.cursor = self.cursor + n if mode else n
            result, drop = self.cursor, 4
        elif pc in (0x4384A0, 0x43897B):
            require(r.word(sp) == 42 and self.opened is not None, "slot close")
            self.opened = None
            result, drop = 1, 1
        elif pc == 0x438516:
            key = self.index(r.word(sp))
            self.headers.pop(key, None)
            self.layouts.pop(key, None)
            result = int(self.disk.pop(key, None) is not None)
            drop = 1
        elif pc == 0x43D4B6:
            a, b, exist = r.read(sp, "<3I")
            require(not exist, "copy policy")
            src, dst = self.index(a), self.index(b)
            if src in self.disk:
                self.disk[dst] = self.disk[src]
                self.headers[dst] = self.headers[src]
                self.layouts[dst] = self.layouts[src]
                result = 1
            drop = 3
        elif pc == 0x43C151:
            require(cpu.reg_read(ECX) == VIDEO and r.word(sp) == 1, "capture mode")
            if self.render:
                return
            result, drop = 1, 1  # successful preview readback
        elif pc == 0x43DEA5:
            self.sections = {}
            r.pack(r.word(sp), "<8H", 2004, 2, 0, 29, 16, 37, 59, 123)
            drop = 1
        elif pc == 0x4255DE:
            surface, level, out, rect, flags = r.read(sp, "<5I")
            require((surface, level, rect, flags) == (r.word(VIDEO+0x23C), 0, 0, 16), "preview lock")
            w, h = r.read(VIDEO+0x2C0, "<2I")
            require(20 <= w <= 200 and 15 <= h <= 150, "preview size")
            for y in range(h):
                row = bytes(c & 255 for x in range(w) for c in (5*x+y, y*7, x ^ y, 73))
                cpu.mem_write(SURFACE+y*STRIDE, row.ljust(STRIDE, b"\xcd"))
            r.pack(out, "<2I", STRIDE, SURFACE)
            drop = 5
        elif pc == 0x42CE4A:
            require(r.word(sp) == r.word(VIDEO+0x23C), "preview release")
            drop = 1
        elif pc == 0x425668:
            drop = 2
        elif pc == 0x43E17F:
            self.prefix = bytes(cpu.mem_read(BUFFER, r.word(ENGINE+8)))
            return
        elif pc == 0x43E66F:
            self.length = r.word(ENGINE+8)
            require(r.word(sp) == self.length < HEAP-BUFFER, "final slot size")
            return
        elif pc == 0x43F821:
            require(cpu.reg_read(ECX) == ENGINE, "write buffer")
            return
        elif pc == 0x43F837 and hasattr(r, "settings"):
            return  # run the real system writer on the second memory store
        elif pc in (0x43F837, 0x43F83C):
            pass  # separate system settings write and wall clock
        elif pc == 0x43EED7:
            if r.mounted:
                require(r.mounted.last is None, "pending script read at Load")
                r.mounted.restoring = self.reloads
            require(cpu.reg_read(ECX) == ENGINE, "read buffer")
            return
        elif pc == 0x43EEDC:
            require(self.handle is None and r.word(ENGINE+4) == self.length, "slot readback")
            if self.fade:
                return self.fade.start(0)
            target = 0x43EFCC  # skip sound/transition device loops
        elif pc == 0x43F431:
            if hasattr(r, "text"):
                r.text.repaint()  # also assert the order of slots repainted by Load
            if r.mounted:
                require(not r.mounted.handles and r.mounted.source is None, "unfinished reload")
                r.mounted.restoring = None
            require(r.word(ENGINE+8) == self.length, "save/load cursor mismatch")
            if self.fade:
                return self.fade.start(1)
            target = 0x43F4C8  # skip the fade-in loop
        elif pc == 0x4389AB:
            i = self.r.word(sp+0x130)
            graph = SLOTS + i * 0x51C
            require(i < 4096 and r.read(graph+0x508, "<BB") == (1, 0), "thumbnail flags")
            addr = r.cards.live[r.word(graph+4)]
            w, h = r.read(graph+0x510, "<hh")
            weighted = 0
            for y in range(h):
                words = r.read(addr+y*PITCH, f"<{w}I")
                weighted += sum((1+x+w*y)*v for x, v in enumerate(words))
            self.last = [i, w, h, weighted & 0xFFFFFFFF]
            return
        else:
            raise ValueError("unexpected save boundary")
        r.regs([(ESP, sp+4*drop), (EAX, result), (EIP, target)])

    def finish(self):
        r = self.r
        self.reloads = []
        for a, b in ((0x43F7C2, 0x43F844), (0x43F876, 0x43F89E)):
            r.regs([(ESP, STACK), (ESI, ENGINE), (EBX, 0)])
            budget = 12000000 if self.fade else 3500000
            r.run(a, b, max(budget, getattr(r, "restore_budget", 0)))
            require(r.cpu.reg_read(ESP) == STACK, "save sweep stack")
        require(self.opened is None and self.handle is None, "slot handle")

    def effect(self):
        r = self.r
        slots = [i+1 for i, ptr in enumerate(r.read(ENGINE+0x14, "<1000I")) if ptr]
        settings = r.read(ENGINE+0xFC8, "<4BI")
        labels = [v for p in r.read(ENGINE+0xFB4, "<3I") for v in byte_stats(r.cstring(p))]
        return [*settings, len(slots), sum(slots), len(self.disk), sum(k+1 for k in self.disk),
                *labels, *byte_stats(self.prefix), *self.last, self.writes, self.loads,
                r.read(ENGINE+0xFD9, "<B")[0]]
