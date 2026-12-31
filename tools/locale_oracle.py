"""Exercise the pinned x86 CRT lead-byte table. All state is private to the reference CPU."""
from oracle import EAX, EIP, ESP, ESI, STACK, UC_HOOK_CODE, RW, require
from controls_oracle import RETURN

TLS, INFO = 0xA300000, 0xA301000
PAGES = (932, 936, 949, 950, 1361, 1252, 65001)


class CodePage:
    def __init__(self, r, page):
        require(page in PAGES, "unverified code page")
        self.r, self.page = r, page
        self.checked, self.locks, self.acp = 0, 0, 0
        r.cpu.mem_map(TLS, 0x2000, RW)
        require(r.word(0x47FBD8) == 0x47F7B0 and not r.word(0x4832B8), "initial code page")
        r.pack(TLS+0x68, "<3I", r.word(0x47FBD8), r.word(0x47FDB8), 0)
        r.pack(0x47F7B0, "<I", 2)
        for addr, function in ((0x45D188, "GetACP"), (0x45D18C, "GetCPInfo"), (0x45D180, "IsValidCodePage"),
                               (0x45D114, "InterlockedIncrement"), (0x45D118, "InterlockedDecrement")):
            require(r.image.import_name(addr) == function, "code page import")
        for pc in (0x44D303, 0x44CFFA, 0x447E17, 0x44D0DE, 0x44D32E, 0x44D1F3, 0x44D1AC,
                   0x44CE7C, 0x44D181, 0x44D194, 0x44D369, 0x44D420, 0x44D38E, 0x44D444,
                   0x44D02A, 0x44D08B, 0x44D3A9, 0x44D456, 0x44D46D, 0x44D473, 0x44844F):
            r.cpu.hook_add(UC_HOOK_CODE, self.service, begin=pc, end=pc)
        r.locale = self
        require(self.invoke(0x44D48D) == 0 and r.word(0x4832B8) == 1 and self.acp == 1 and not self.locks,
                "code page initialization")
        self.address = r.word(TLS+0x68)
        self.effective = r.word(self.address+4)
        require(self.address == r.word(0x47FBD8) and self.effective == r.word(0x481A30), "CRT page")
        self.flags = bytes(r.cpu.mem_read(self.address+0x1D, 256))
        require(self.flags == bytes(r.cpu.mem_read(0x47F9D1, 256)), "CRT flags")
        require(self.invoke(0x44D48D) == 0 and self.acp == 1, "initializer ran twice")

    def invoke(self, pc, *args):
        r = self.r
        r.pack(STACK, "<I"+"I"*len(args), RETURN, *args)
        r.regs([(ESP, STACK)])
        r.run(pc, RETURN, 100000)
        require(r.cpu.reg_read(ESP) == STACK+4, "CRT caller cleanup")
        return r.cpu.reg_read(EAX)

    def service(self, cpu, pc, size, _):
        r, sp = self.r, cpu.reg_read(ESP)
        a, b, c = r.read(sp, "<3I")
        drop, result = 0, 0
        if pc == 0x44844F:
            self.checked += 1
            return
        if pc in (0x44D303, 0x44CFFA, 0x447E17):
            result = TLS
        elif pc == 0x44D0DE:
            self.acp += 1
            result = self.page
        elif pc == 0x44D32E:
            require(a == 0x220, "code page table allocation")
            result = INFO
        elif pc in (0x44D1F3, 0x44D1AC):
            require((a,b,c) == (INFO+0x1C,0,257), "table clear")
            cpu.mem_write(a, bytes(c))
            result = a
        elif pc == 0x44CE7C:
            # Case-conversion table only. The CRT fallback adds ASCII flags
            # 0x10 and 0x20 without changing the lead-byte flag 4.
            require(a == self.page and cpu.reg_read(ESI) == INFO, "case map request")
            drop = 2
        elif pc == 0x44D181:
            require(a == self.page == 1252, "unexpected code page validation")
            result, drop = 1, 1
        elif pc == 0x44D194:
            require(a == self.page == 1252 and STACK-512 < b < STACK, "SBCS request")
            r.pack(b, "<I16s", 1, b"?")
            result, drop = 1, 2
        elif pc in (0x44D369, 0x44D420, 0x44D38E, 0x44D444):
            change = 1 if pc in (0x44D38E, 0x44D444) else -1
            require(a == (INFO if change == 1 else 0x47F7B0), "code page reference")
            result, drop = r.word(a)+change, 1
            r.pack(a, "<I", result)
        elif pc == 0x44D46D:
            require(a == INFO, "failed CRT table release")
        elif pc == 0x44D473:
            result = TLS+0x400
        else:
            require(a == 13, "CRT lock number")
            self.locks += 1 if pc in (0x44D02A, 0x44D3A9) else -1
            require(self.locks in (0, 1), "CRT lock order")
        r.regs([(EIP, pc+size), (ESP, sp+4*drop), (EAX, result)])

    def test(self):
        leads = [self.invoke(0x44844F, n) for n in range(256)]
        require(leads == [int(bool(f & 4)) for f in self.flags] and not self.r.word(TLS+0x70),
                "unexpected lead byte check")
        return dict(requested=self.page, effective=self.effective, lead=leads)
