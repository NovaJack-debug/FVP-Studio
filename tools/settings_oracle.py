"""In-memory save/save.bin test for the pinned player startup and shutdown.

Only original fixtures are accepted. The directory, file handles, fonts and
window metrics are synthetic. No filename is ever forwarded to the host.
"""
from unicorn import UC_HOOK_CODE
from oracle import EAX, EBX, ECX, EDI, EIP, ESI, ESP, ENGINE, MANAGER, VIDEO, STACK, RW, require
from save_oracle import MemoryFiles, BUFFER, HEAP

SYSTEM = b"fixture/save/save.bin"
END = 0x41A560
METRICS = {7: 7, 8: 11, 4: 31}
FOLDER = HEAP + 0x800000
SITES = (0x439220, 0x4396F0, 0x4395F7, 0x439BE5, 0x4392BF, 0x4392F5, 0x433E37, 0x433E46, 0x439493, 0x4394A7, 0x4394AF,
         0x439372, 0x43972F, 0x439BA3, 0x439596, 0x447800)
WINDOW = {
    0x443517: 1, 0x443524: 1, 0x44352C: 1,  # frame border, frame border, caption
    0x44353D: 2, 0x44355B: 6, 0x443566: 2, 0x44357E: 6, 0x443592: 6, 0x4435A6: 6,
    0x4435B3: 0, 0x4435EB: 2, 0x44360E: 2, 0x44361F: 1, 0x443656: 12, 0x443665: 2,
    0x443680: 2, 0x44368E: 0, 0x4436DB: 2, 0x4436E6: 1, 0x44370E: 12,
    0x444493: 2, 0x4444A7: 2, 0x4426FB: 2,
}


class SettingsProbe(MemoryFiles):
    def __init__(self, r):
        super().__init__(r, None)
        r.cpu.mem_map(self.buffer, HEAP + 0x1000 - BUFFER, RW)
        r.pack(MANAGER+0x6A7E64, "<I", FOLDER)
        r.cpu.mem_write(FOLDER, b"fixture\0")
        require(r.image.import_name(0x45D064) == "MultiByteToWideChar" and
                r.image.import_name(0x45D230) == "GetSystemMetrics", "profile settings imports")
        self.metrics = []
        self.checks = []
        self.windows = []
        self.placement_read = False
        self.placement = None
        for pc in SITES:
            r.cpu.hook_add(UC_HOOK_CODE, self.external, begin=pc, end=pc)
        for pc in WINDOW:
            r.cpu.hook_add(UC_HOOK_CODE, self.window, begin=pc, end=pc)

    def window(self, cpu, pc, size, _):
        r, sp = self.r, cpu.reg_read(ESP)
        result, drop = 1, WINDOW[pc]
        a, b, c = r.read(sp, "<3I")
        if pc in (0x443517, 0x443524, 0x44352C):
            result = METRICS[a]
        elif pc in (0x4435B3, 0x44368E):
            require(b == 0 and c == 48 and STACK-1024 <= a < STACK+64, "window class")
            cpu.mem_write(a, bytes(c))
            result = a
        elif pc in (0x443656, 0x44370E):
            result = 101 + len(self.windows)
            self.windows.append(list(r.read(sp+24, "<2I")))
        elif pc == 0x443680:
            require((a, b) == (101, MANAGER+0x2C) and r.word(b) == 44, "placement query")
            self.placement_read = True
            r.pack(MANAGER+0x48, "<4i", 0, 0, *self.windows[0])
        elif pc == 0x444493:
            require((a, b) == r.read(ENGINE+0xFD0, "<2I"), "startup thumbnail dimensions")
            r.pack(VIDEO+0x2C0, "<2I", a, b)
        elif pc == 0x4444A7:
            require((a, b) == (101, MANAGER+0x2C) and r.word(b) == 44, "placement restore")
            self.placement = list(r.read(MANAGER+0x48, "<4i"))
        elif pc == 0x4426FB:
            require((a,b) == (101,MANAGER+0x2C) and r.word(b) == 44, "final placement")
        r.regs([(ESP, sp+4*drop), (EAX, result), (EIP, pc+size)])

    def options(self):
        r = self.r
        return [*r.read(MANAGER+0x80, "<2B"), r.word(MANAGER+0x88)]

    def boot(self, previous=None, origin=None):
        r = self.r
        r.pack(ENGINE+0x6A66C4, "<i", -1)
        r.pack(ENGINE+0xFD0, "<II", 96, 72)
        if previous is not None:
            self.disk["settings"] = previous
        self.read(startup=True)
        self.loaded_options = self.options()
        r.regs([(ESI, MANAGER), (EDI, VIDEO), (EBX, 0), (ESP, STACK)])
        r.run(0x44441E, 0x444432, 2000)  # includes the native window initializer
        require(r.cpu.reg_read(ESP) == STACK and len(self.windows) == 2, "window call stack")
        r.run(0x44447F, 0x4444BC, 80)
        require(r.cpu.reg_read(ESP) == STACK and self.placement is not None, "startup placement")
        require(self.placement_read == (previous is None), "unexpected placement source")
        option, prompt, cursor = self.options()
        self.initial = dict(mode=r.word(VIDEO+0x1FC), option=option, exit=prompt, cursor=cursor,
                            font=r.word(ENGINE+0x6A66C4), thumbnail=list(r.read(VIDEO+0x2C0, "<2I")),
                            normal_rect=None if self.placement_read else self.placement)
        if origin:
            r.pack(MANAGER+0x48, "<ii", *origin)
        return self.initial

    def index(self, ptr):
        require(self.r.cstring(ptr) == SYSTEM, "wrong settings name")
        return "settings"

    def external(self, cpu, pc, size, _):
        r = self.r
        if pc in (0x439220, 0x4396F0, 0x4395F7, 0x439BE5):
            r.settings_io = pc in (0x439220, 0x4396F0)
            return
        if not getattr(r, "settings_io", False):
            return
        sp = cpu.reg_read(ESP)
        result, drop = 0, 0
        if pc in (0x439372, 0x43972F):
            self.file_base = sp+0x14
            return
        if pc in (0x439BA3, 0x439596):
            address, length, position = r.read(self.file_base, "<3I")
            require(address == self.buffer and length == position, "settings cursor")
            self.length = length
            return
        if pc == 0x447800:
            dst, src, n = r.read(sp+4, "<3I")
            require(n in (0x100, 0x100000) or n <= 65536, "unexpected settings copy")
            if n:
                cpu.mem_write(dst, bytes(cpu.mem_read(src, n)))
            r.regs([(ESP, sp+4), (EAX, dst), (EIP, r.word(sp))])
            return
        if pc == 0x4392BF:
            cp, flags, ptr, count, buf, cap = r.read(sp, "<6I")
            require((cp, flags, count, cap) == (0, 0, 0xFFFFFFFF, 260) and
                    r.cstring(ptr) == b"fixture/save", "settings folder")
            wide = "fixture/save\0".encode("utf-16le")
            cpu.mem_write(buf, wide)
            result, drop = len(wide)//2, 6
        elif pc == 0x4392F5:
            owner, ptr = r.read(sp, "<II")
            require(not owner and bytes(cpu.mem_read(ptr, 26)) == "fixture\\save\0".encode("utf-16le"),
                    "virtual directory")
            drop = 2
        elif pc == 0x433E37:
            key = self.index(r.word(sp))
            exists = key in self.disk
            self.checks.append(exists)
            result, drop = 44 if exists else 0xFFFFFFFF, 7
        elif pc == 0x433E46:
            require(r.word(sp) == 44, "settings presence check")
            drop = 1
        else:
            metric = r.word(sp)
            self.metrics.append(metric)
            result, drop = METRICS[metric], 1
        r.regs([(ESP, sp+4*drop), (EAX, result), (EIP, pc+size)])

    def invoke(self, pc):
        r = self.r
        r.pack(STACK, "<I", END)
        r.regs([(ECX, ENGINE), (ESP, STACK)])
        r.run(pc, END, 400000)
        require(r.cpu.reg_read(ESP) == STACK+4 and self.handle is None, "settings call stack")

    def write(self):
        self.invoke(0x4396F0)
        return self.disk["settings"]

    def close(self):
        r = self.r
        if not r.word(VIDEO+0x2D4):
            r.pack(VIDEO+0x2D4, "<I", FOLDER+0x180)  # idle movie, no COM references
        r.regs([(ESI, MANAGER), (ESP, STACK)])
        r.run(0x4426E7, 0x442724, 400000)
        require(r.cpu.reg_read(ESP) == STACK and self.handle is None, "shutdown stack")
        return self.disk["settings"]

    def read(self, startup=False):
        self.invoke(0x439220)
        if startup:
            r = self.r
            r.pack(STACK-4, "<I", 0)  # saved EDI for the two return paths
            r.regs([(ESI, ENGINE), (ESP, STACK-4)])
            r.run(0x440F78, 0x440FAE if r.word(ENGINE+0x6A66C4) == 0xFFFFFFFF else 0x440FD1, 4000)
            require(r.cpu.reg_read(ESP) == STACK, "font selection stack")
