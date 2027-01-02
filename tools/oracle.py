"""Bounded, offline x86 reference for tests, using the user's pinned local images.

Only synthetic instructions and tiny metadata probes are used. No game process,
file APIs, imports, graphics or audio. The application entry point is never run.
"""
import struct

from unicorn import Uc, UcError, UC_ARCH_X86, UC_MODE_32, UC_PROT_READ, UC_PROT_WRITE
from unicorn import UC_PROT_EXEC, UC_HOOK_CODE
from unicorn.x86_const import (UC_X86_REG_EAX as EAX, UC_X86_REG_ECX as ECX,
                               UC_X86_REG_EBX as EBX,
                               UC_X86_REG_EDX as EDX, UC_X86_REG_ESI as ESI,
                               UC_X86_REG_EDI as EDI, UC_X86_REG_ESP as ESP,
                               UC_X86_REG_EIP as EIP, UC_X86_REG_FPCW as FPCW)
from layout import BASE, require

MANAGER = 0x1000000
ENGINE = MANAGER + 0x45C
THREAD = ENGINE + 0x68DFC0
GLOBALS = 0x1810000
TEXT = 0x1820000
FONTS = 0x1800000
VIDEO = FONTS + 0x1000
ADAPTER = FONTS + 0x2000
NATIVES = 0x1830000
INDEX = 0x1832000
BOUND = 0x1833000
HEAP = 0x1900000
HCB = 0x2000000
STACK = 0x3008000
READER = ENGINE + 0x68DFAC
REGISTRY = ENGINE + 0x6A66D8
LINKS = ENGINE + 0x6A66E8
STEP = 0x4454B0
AFTER = 0x4454D2
RW = UC_PROT_READ | UC_PROT_WRITE


class Reference:
    def __init__(self, image):
        self.image = image
        cpu = self.cpu = Uc(UC_ARCH_X86, UC_MODE_32)
        for section, (start, data) in image.sections.items():
            perms = {".text": UC_PROT_READ | UC_PROT_EXEC, ".rdata": UC_PROT_READ,
                     ".data": RW}[section]
            size = (len(data) + 0xFFF) & ~0xFFF
            cpu.mem_map(start, size, perms)
            cpu.mem_write(start, data)
        cpu.mem_map(0x482000, 0x2000, RW)  # .data zero fill
        cpu.mem_map(0, 0x1000, RW)  # scratch FS:[0] for the table reserve prologue
        cpu.mem_map(MANAGER, 0x700000, RW)
        cpu.mem_map(FONTS, 0x50000, RW)
        cpu.mem_map(HEAP, 0x100000, RW)
        cpu.mem_map(HCB, 0x10000, RW)
        cpu.mem_map(STACK - 0x8000, 0x10000, RW)
        cpu.reg_write(FPCW, 0x37F)
        self.pack(0x481368, "<I", MANAGER)
        self.pack(MANAGER + 0x94, "<I", FONTS)
        self.pack(MANAGER + 0x8C, "<I", VIDEO)
        self.locale = None
        self.font_cards()
        self.pack(READER, "<I", HCB)
        self.pack(ENGINE + 0x68DFBC, "<I", GLOBALS)
        for i in range(32):
            self.pack(MANAGER + 0x98 + i * 4, "<I", TEXT + i * 0x648)
        self.run(0x4463E0, 0x446724)
        self.handlers = self.read(0x4815E0, "<40I")
        self.descriptors = self.observe_registration()
        self.setup_binding()
        self.setup_storage()
        self.setup_display()
        self.reset()

    def pack(self, address, fmt, *values):
        self.cpu.mem_write(address, struct.pack(fmt, *values))

    def font_cards(self):
        first = FONTS + 0x4000
        names = [f"Face{i}" for i in range(8)] + ["Absent4", "Absent5"]
        addresses = [first + 0x100 + 32 * i for i in range(len(names))]
        for addr, name in zip(addresses, names):
            self.cpu.mem_write(addr, name.encode("ascii") + b"\0")
        self.pack(first, "<8I", *addresses[:8])
        self.pack(FONTS + 0x10, "<II", first, first + 4 * 8)
        self.pack(0x47F0D0, "<4I", *(addresses[i] for i in (2, 3, 8, 9)))
        self.pack(0x47F3B0, "<I", addresses[2])
        self.pack(ENGINE + 0x6A66C0, "<I", 0x481364)

    def read(self, address, fmt):
        return struct.unpack(fmt, self.cpu.mem_read(address, struct.calcsize(fmt)))

    def word(self, address):
        return self.read(address, "<I")[0]

    def cstring(self, address):
        raw = bytes(self.cpu.mem_read(address, 64))
        require(0 in raw, "unterminated probe name")
        return raw.split(b"\0", 1)[0]

    def regs(self, pairs):
        for reg, value in pairs:
            self.cpu.reg_write(reg, value)

    def run(self, start, stop, limit=10000):
        try:
            if limit is None:
                # Large, generated fixtures can spend hundreds of millions of
                # instructions in the original decompressor. Use a wall bound
                # in microseconds and still require the exact return address.
                self.cpu.emu_start(start, stop, timeout=120000000)
            else:
                self.cpu.emu_start(start, stop, count=limit)
        except UcError as error:
            raise RuntimeError(f"reference stopped at {self.cpu.reg_read(EIP):#x} in "
                               f"{start:#x}..{stop:#x}: {error}") from error
        require(self.cpu.reg_read(EIP) == stop, f"reference did not reach {stop:#x}")

    def observe_registration(self):
        """Observe the arguments just before allocation, bypass only allocation/insertion."""
        self.regs([(ESP, STACK), (ECX, ENGINE)])
        result = []
        pc = 0x43F8D0
        while pc < 0x440E51:
            self.run(pc, 0x4387D0, 100)
            sp = self.cpu.reg_read(ESP)
            pc, name, argc, handler, adjust, a, b = self.read(sp, "<7I")
            require(self.cpu.reg_read(ECX) == REGISTRY and not (a or b or adjust),
                    "unexpected descriptor")
            require(len(result) < 149 and pc <= 0x440E51, "unexpected registration")
            result.append(dict(registration=len(result), name=self.cstring(name).decode("ascii"),
                               arity=argc, handler_rva=handler - BASE, call_rva=pc - 5 - BASE,
                               name_rva=name - BASE))
            self.cpu.reg_write(ESP, sp + 28)
        require(len(result) == 149, "unexpected registration count")
        return result

    def mode(self, raw):
        self.pack(READER + 8, "<I", 12)
        self.pack(HCB + 12, "<B", raw)
        self.cpu.mem_write(MANAGER + 0x60, b"\xCC" * 24)
        self.regs([(ESI, READER), (EDX, 0), (ESP, STACK)])
        self.run(0x438FF3, 0x43906F)
        require(self.word(READER + 8) == 13, "wrong reader advance")
        return self.read(MANAGER + 0x60, "<6i")

    def setup_binding(self):
        # Stub lstrcmpA for these exact ASCII names only. Pre-sort by the same
        # comparison and supply preallocated space in place of vector growth.
        self.native_names = {}
        ordered = sorted(self.descriptors, key=lambda row: row["name"])
        self.pack(REGISTRY, "<4I", len(ordered), len(ordered), INDEX, 16)
        for i, row in enumerate(ordered):
            addr = NATIVES + i * 24
            self.pack(addr, "<6I", row["name_rva"] + BASE, row["arity"],
                      row["handler_rva"] + BASE, 0, 0, 0)
            self.pack(INDEX + i * 4, "<I", addr)
            self.native_names[addr] = row["name"]

        def compare(cpu, pc, size, _):
            sp = cpu.reg_read(ESP)
            lhs, rhs = map(self.cstring, self.read(sp, "<II"))
            cpu.reg_write(EAX, (lhs > rhs) - (lhs < rhs))
            cpu.reg_write(ESP, sp + 8)
            cpu.reg_write(EIP, pc + size)

        def reserve(cpu, pc, size, _):
            if cpu.reg_read(ECX) == ENGINE+0x6A66F8 and getattr(self,"declaration_probe",False):
                return  # execute the original reserve routine
            require(cpu.reg_read(ECX) == LINKS, "unexpected reserve target")
            cpu.reg_write(ESP, cpu.reg_read(ESP) + 4)
            cpu.reg_write(EIP, pc + size)

        for site in (0x43434D, 0x445007, 0x445167, 0x4452C7, 0x445E71, 0x445EB1,
                     0x445EF6, 0x445F41, 0x445F81, 0x445FC6, 0x446011, 0x446051, 0x446096):
            self.cpu.hook_add(UC_HOOK_CODE, compare, begin=site, end=site)
        self.cpu.hook_add(UC_HOOK_CODE, reserve, begin=0x434270, end=0x434270)

        def alloc_globals(cpu, pc, size, _):
            count = self.word(cpu.reg_read(ESP))
            require(count <= 0x10000 and count % 8 == 0, "unexpected globals allocation")
            if count:
                cpu.mem_write(GLOBALS, bytes(count))
            cpu.reg_write(EAX, GLOBALS)
            cpu.reg_write(EIP, pc + size)

        self.cpu.hook_add(UC_HOOK_CODE, alloc_globals, begin=0x438FBE, end=0x438FBE)

    def setup_display(self, *, stub_enumeration=True):
        self.pack(VIDEO + 4, "<I", ADAPTER)
        self.pack(ADAPTER, "<I", ADAPTER + 0x100)
        self.display_modes = []
        self.queried = []
        self.visited = 0

        # Supply deterministic values for the two D3D9 enumeration calls.
        # No COM object, screen or graphics driver is involved.
        def enum(cpu, pc, size, _):
            sp = cpu.reg_read(ESP)
            adapter, index, fmt = self.read(sp, "<III")
            require(adapter == ADAPTER and index == 0 and fmt == 22, "D3D9 arguments")
            if pc == 0x42CACF:
                self.queried.append(fmt)
                cpu.reg_write(EAX, len(self.display_modes))
                cpu.reg_write(ESP, sp + 12)
            else:
                n, dest = self.read(sp + 12, "<II")
                width, height = self.display_modes[n]
                self.pack(dest, "<4I", width, height, 60, fmt)
                self.visited += 1
                cpu.reg_write(EAX, 0)
                cpu.reg_write(ESP, sp + 20)
            cpu.reg_write(EIP, pc + size)

        def zero(cpu, pc, size, _):
            dest, value, count = self.read(cpu.reg_read(ESP), "<III")
            require((dest, value, count) == (VIDEO + 0x1BC, 0, 56), "present fields")
            cpu.mem_write(dest, bytes(count))
            cpu.reg_write(EIP, pc + size)

        if stub_enumeration:
            for site in (0x42CACF, 0x42CAF4):
                self.cpu.hook_add(UC_HOOK_CODE, enum, begin=site, end=site)
        self.cpu.hook_add(UC_HOOK_CODE, zero, begin=0x42CB3D, end=0x42CB3D)

    def display(self, raw, available):
        canvas = self.mode(raw)[:2]
        self.display_modes = available
        self.queried = []
        self.visited = 0
        self.cpu.mem_write(VIDEO + 0x14C, bytes(0xB8))
        self.regs([(ESP, STACK), (ESI, VIDEO), (EDI, VIDEO + 0x14C), (EBX, 0)])
        self.pack(STACK + 0x28, "<I", 0x41A550)
        self.run(0x42CA5B, 0x41A550)
        require(self.queried == [22], "unexpected mode format")
        matched = bool(self.read(VIDEO + 0x201, "<B")[0])
        return dict(mode=raw, canvas=list(canvas), format=self.queried[0],
                    examined=self.visited, matched=matched,
                    fullscreen_request=list(self.read(VIDEO + 0x1BC, "<III")) if matched else None,
                    windowed_request=list(self.read(VIDEO + 0x14C, "<III")))

    def buffer_allowed(self, width, height):
        self.pack(STACK + 4, "<2i", width, height)
        self.regs([(ESP, STACK), (ECX, TEXT)])
        def stop(cpu, pc, size, _):
            cpu.emu_stop()
        hook = self.cpu.hook_add(UC_HOOK_CODE, stop, begin=0x430FF8, end=0x430FF8)
        try:
            self.cpu.emu_start(0x430EA0, 0x430EC6, count=100)
            end = self.cpu.reg_read(EIP)
            require(end in (0x430EC6, 0x430FF8), "unexpected buffer branch")
            return end == 0x430EC6
        finally:
            self.cpu.hook_del(hook)

    def setup_storage(self, stub_thumbnail=True):
        # Small, isolated pools. Substitute allocation and raw copies only.
        # The engine still handles table search, insertion, concatenation and tags.
        self.heap = HEAP
        self.print_lengths = [0] * 32

        # TextProbe opts into real layout and a small in-memory pixel buffer.
        skips = {0x430EDB: 12, 0x430F35: 8, 0x430D66: 0, 0x430DD6: 20,
                 0x430E1C: 20, 0x430E62: 20, 0x42CE5D: 12, 0x430F11: 0,
                 0x43CB01: 4, 0x43CB51: 4}
        if not stub_thumbnail:
            del skips[0x42CE5D]

        def output(cpu, pc, size, _):
            sp = cpu.reg_read(ESP)
            if pc in (0x430EDB, 0x430D66) and getattr(getattr(self, "text", None), "texture", None):
                return  # text texture probes also execute the graph allocator and clear
            if pc == 0x430F11:
                require(self.word(sp) <= 1024 * 1024 * 4, "unexpected buffer request")
                cpu.reg_write(EAX, self.text.allocate(self.word(sp)) if hasattr(self, "text") else 0)
            elif pc in (0x430DD6, 0x430E1C, 0x430E62) and hasattr(self, "text"):
                vec = cpu.reg_read(ECX)
                self.pack(vec+16, "<I", self.word(vec+12))
            elif pc == 0x43CB01:
                cpu.reg_write(EAX, len(self.cstring(self.word(sp))))
            elif pc == 0x43CB51:
                i, off = divmod(cpu.reg_read(ECX) - TEXT, 0x648)
                require(not off and 0 <= i < 32, "unexpected text destination")
                self.print_lengths[i] = len(self.cstring(self.word(sp)))
                if hasattr(self, "text"):
                    return
            cpu.reg_write(ESP, sp + skips[pc])
            cpu.reg_write(EIP, pc + size)

        for site in skips:
            self.cpu.hook_add(UC_HOOK_CODE, output, begin=site, end=site)
        self.pack(ENGINE + 0x6A4BEC, "<128H", *range(128))
        self.pack(ENGINE + 0x6A61F0, "<256H", *range(256))
        self.pack(ENGINE + 0x6A49EC, "<128I", *([0x481364] * 128))
        # The constructor sets a growth step of 16. A final release sets
        # capacity to zero, so preallocated storage alone cannot model reuse.
        self.pack(STACK, "<I", 0x41A550)
        self.regs([(ECX, ENGINE + 0x6A4DF0), (ESP, STACK)])
        self.run(0x441D40, 0x41A550)
        table = bytes(self.cpu.mem_read(ENGINE + 0x6A4DF0, 20))
        self.cpu.mem_write(ENGINE + 0x6A4DF0, table * 256)

        def service(cpu, pc, size, _):
            sp = cpu.reg_read(ESP)
            dst = self.word(sp)
            if pc in (0x433C9E, 0x433CED, 0x433D32, 0x433E8E, 0x433EE0, 0x433F25, 0x44613E,
                      0x437E61, 0x437EB3, 0x442C0F):
                require(dst < 4096 and self.heap + dst < HEAP + 0x100000, "probe allocation too large")
                cpu.reg_write(EAX, self.heap)
                self.heap += (dst + 15) & ~15
            elif pc == 0x4318ED:
                if self.locale:
                    return  # execute the original multibyte check
                cpu.reg_write(EAX, int(0x81 <= dst <= 0x9F or 0xE0 <= dst <= 0xFC))
            elif pc not in (0x433C6E, 0x433D57, 0x433E5E, 0x433F4C, 0x4460FF, 0x446187,
                             0x437E3B, 0x437E8C):
                dst, src, n = self.read(sp, "<III")
                require(n < 4096 and HEAP <= dst and dst+n <= self.heap, "unexpected copy")
                cpu.mem_write(dst, bytes(cpu.mem_read(src, n)))
                cpu.reg_write(EAX, dst)
            cpu.reg_write(EIP, pc + size)

        for site in (0x4460FF, 0x4461EF, 0x44613E, 0x44617E, 0x446187,
                     0x437E61, 0x437EB3, 0x437E3B, 0x437E8C, 0x442C0F, 0x4318ED,
                     0x433C6E, 0x433C9E, 0x433CA8, 0x433CED, 0x433CF8,
                     0x433D32, 0x433D3F, 0x433D4E, 0x433D57, 0x433E5E, 0x433E8E,
                     0x433E9A, 0x433EE0, 0x433EED, 0x433F25, 0x433F32, 0x433F43, 0x433F4C):
            self.cpu.hook_add(UC_HOOK_CODE, service, begin=site, end=site)

    def bind(self, calls, outcome="ok"):
        require(len(calls) <= 149, "probe too large")
        table = bytearray(struct.pack("<h", len(calls)))
        for item in calls:
            name = item["name"].encode("ascii") + b"\0"
            require(1 < len(name) <= 63, "bad probe name")
            table += struct.pack("<bB", item["arity"], len(name)) + name
        self.pack(LINKS, "<4I", 150, 0, BOUND, 150)
        self.cpu.mem_write(HCB + 0x8000, bytes(table))
        self.pack(READER + 8, "<I", 0x8000)
        self.regs([(ESI, READER), (EDI, ENGINE), (ESP, STACK)])
        stop = {"ok": 0x439110, "unknown": 0x4391A7, "arity": 0x4391DE}[outcome]
        self.run(0x4390A7, stop, 150000)
        if outcome == "ok":
            require(self.word(READER + 8) == 0x8000 + len(table), "binding cursor")
        count = self.word(LINKS + 4)
        return [self.native_names[self.word(BOUND + 4 * i)] for i in range(count)]

    def load_fixture(self, fixture, h):
        """Run the metadata loader after file I/O and before the normal epilogue."""
        require(len(fixture) < 0x8000 and
                (fixture[h.tail:] == b"\0\0" or getattr(self,"declaration_probe",False)), "probe format")
        self.cpu.mem_write(HCB, fixture)
        self.pack(MANAGER + 0x6A7E68, "<I", 0x481364)
        self.pack(READER + 8, "<I", 0)
        self.pack(LINKS, "<4I", 150, 0, BOUND, 150)
        self.regs([(ESI, READER), (EDI, ENGINE), (ESP, STACK)])
        self.run(0x438F51, 0x43917F, 150000)
        require(self.word(READER + 8) == len(fixture), "metadata cursor")
        require(self.read(ENGINE + 0x6A66C8, "<II") == (h.globals, h.volatile), "globals")
        require(self.word(ENGINE + 0x6A66D4) == h.entry, "entry point")
        count = self.word(LINKS + 4)
        require([self.native_names[self.word(BOUND + i * 4)] for i in range(count)]
                == [row["name"] for row in h.calls], "script bindings")

    def init_layers(self):
        """Use a zero-backed instance to capture constructor fields, then initialize the roots."""
        first = ENGINE + 0x61DD64
        self.cpu.mem_write(first, bytes(52))
        self.pack(STACK, "<I", 0x41A550)
        self.regs([(ESP, STACK), (ECX, first)])
        self.run(0x441BB0, 0x41A550)
        self.cpu.mem_write(first, bytes(self.cpu.mem_read(first, 52)) * 4096)
        self.pack(ENGINE + 0x651D64, "<I", 0)
        self.regs([(ESP, STACK), (ECX, ENGINE)])
        self.run(0x43D520, 0x41A550, 30000)
        require(self.read(first + 4, "<BB") == (1, 1), "layer root")

    def graph_source(self, prepare=None):
        """Replace only GraphLoad's file-taking call in the synthetic fixtures."""
        def load(cpu, pc, size, _):
            graph = cpu.reg_read(ECX)
            index, extra = divmod(graph - ENGINE - 0x101064, 0x51C)
            sp = cpu.reg_read(ESP)
            name, single = self.read(sp, "<II")
            require(0 <= index < 4096 and extra == 0 and single == 0, "graph arguments")
            require(self.cstring(name).startswith(b"art/"), "test card path")
            if prepare is None:
                self.pack(graph + 0x508, "<B", 1)
            else:
                prepare(graph, index)
            self.regs([(EAX, 1), (ESP, sp + 8), (EIP, pc + size)])
        self.cpu.hook_add(UC_HOOK_CODE, load, begin=0x43A3AA, end=0x43A3AA)

    def reset(self):
        self.cpu.mem_write(THREAD, bytes(0xB28))

    def start_thread(self, entry):
        # The original initialization loop constructs all 32 slots before
        # it reads the entry from the script metadata and starts slot zero.
        require(self.word(ENGINE+0x6A66D4)==entry,"unexpected loaded script entry")
        self.regs([(ESI,ENGINE),(ESP,STACK)])
        self.run(0x440F3F,0x440F71,100000)
        require(self.cpu.reg_read(ESP)==STACK,"unbalanced thread initialization")
        for i in range(32):
            t = THREAD + i*0xB28
            require(self.read(t,"<II")== (ENGINE,HCB) and self.word(t+0x808)==int(i==0),
                    "unexpected slot initialization")
        require(self.word(THREAD+0x81C)==entry,"main thread entry")

    def resume(self):
        self.regs([(ECX, THREAD), (ESP, STACK)])
        self.run(0x445440, STEP)

    def step(self, limit=50000):
        self.regs([(ESI, THREAD), (ESP, STACK)])
        self.run(STEP, AFTER, limit)
        require(self.cpu.reg_read(ESP) == STACK, "unexpected native stack depth")

    def slot(self, at):
        tag, payload = self.read(at, "<B3xI")
        return tag, payload if tag >= 2 else 0
