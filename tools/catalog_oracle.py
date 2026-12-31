"""Local x86 font enumeration and callback probes. Replay only bounded records."""
from collections import Counter
from oracle import (Reference, RW, EAX, ECX, EDI, ESP, EIP, FONTS, STACK,
                    UC_HOOK_CODE, require)
from controls_oracle import RETURN

POOL, RECORD, DC = 0xA000000, 0xA100000, 0xDECA
JP = "日本語".encode("cp932")


class FontTable:
    def __init__(self, image):
        self.r = r = Reference(image)
        for va, api in ((0x45D210, "GetDC"), (0x45D040, "EnumFontFamiliesExA"), (0x45D1FC, "ReleaseDC")):
            require(image.import_name(va) == api, "unexpected enumeration import")
        require(r.cstring(0x45E560) == JP, "changed script label")
        for a, size in ((0x47F0D0, 16), (0x47F3B0, 4)):
            r.cpu.mem_write(a, image.block(a, size))
        r.cpu.mem_write(FONTS, bytes(28))
        r.cpu.mem_map(POOL, 0x101000, RW)
        self.next, self.memory = POOL, {}
        self.calls = Counter()
        for site in (0x443BD4, 0x443BE5, 0x443C16, 0x43E8B6, 0x443B7C, 0x441DA5,
                     0x4437FD, 0x443C5D, 0x443C86, 0x443CA7, 0x43E6A5):
            r.cpu.hook_add(UC_HOOK_CODE, self.service, begin=site, end=site)
        for site in (0x443B20, 0x443AB0, 0x4438D0, 0x443720, 0x443BC0, 0x443C30,
                     0x443C70, 0x42D1A0, 0x43D250):
            r.cpu.hook_add(UC_HOOK_CODE, self.record, begin=site, end=site)

    def record(self, cpu, pc, size, unused):
        self.calls[pc-0x400000] += 1

    def service(self, cpu, pc, size, unused):
        r, sp = self.r, cpu.reg_read(ESP)
        a, b, c, d = r.read(sp, "<4I")
        result, drop = 0, 0
        if pc == 0x443BD4:
            require(a == 0, "unexpected window")
            result, drop = DC, 1
        elif pc == 0x443BE5:
            require((b, c) == (0, 60) and STACK-512 <= a < STACK, "LOGFONTA initialization")
            cpu.mem_write(a, bytes(c))
            result = a
        elif pc == 0x443C16:
            require((a, b) == (0, DC), "different enumeration DC")
            result, drop = 1, 2
        elif pc in (0x43E8B6, 0x443B7C, 0x441DA5):
            require(0 < a <= 32768 and self.next+a < RECORD, "font allocation limit")
            result = self.next
            self.memory[result] = a
            self.next += (a+15) & ~15
        elif pc == 0x43E6A5:
            require(b == d and a >= POOL and a+d <= self.next and c in self.memory and
                    d <= self.memory[c], "font vector copy")
            cpu.mem_write(a, bytes(cpu.mem_read(c, d)))
        else:
            require(a in self.memory, "unowned font release")
            del self.memory[a]
        r.regs([(EIP, pc+size), (EAX, result), (ESP, sp+drop*4)])

    def invoke(self, pc, this, *args):
        r = self.r
        sp = STACK-0x1000
        r.pack(sp, "<I"+"I"*len(args), RETURN, *args)
        r.regs([(ESP, sp), (ECX, this)])
        r.run(pc, RETURN, 1500000)
        require(r.cpu.reg_read(ESP) == sp+4*(len(args)+1), "font callback stack")
        return r.cpu.reg_read(EAX)

    def collect(self, records):
        r = self.r
        cpu = r.cpu
        r.regs([(ESP, STACK), (EDI, FONTS)])
        r.run(0x444355, 0x443C0D)
        sp = cpu.reg_read(ESP)
        dc, log, callback, obj, flags = r.read(sp, "<5I")
        require((dc, callback, obj, flags) == (DC, 0x443B20, FONTS, 0), "font callback registration")
        cs = r.image.font_charset()
        require(cpu.mem_read(log, 60) == bytes(23)+bytes([cs])+bytes(36), "LOGFONTA fields")
        saved = cpu.context_save()
        require(len(records) <= 4096, "enumeration limit")
        accepted, growth = [], []
        old_capacity = 0
        for i, (name, script, kind, charset) in enumerate(records):
            require(len(name) < 32 and len(script) < 32 and b"\0" not in name+script, "bad enumeration record")
            buf = bytearray(188)
            buf[23] = charset
            buf[28:28+len(name)] = name
            buf[156:156+len(script)] = script
            cpu.mem_write(RECORD, bytes(buf))
            require(self.invoke(callback, 0, RECORD, 0, kind, FONTS) == 1, "enumeration stopped early")
            first, last, end = r.read(FONTS+16, "<3I")
            require(first <= last <= end and (end-first)%4 == 0, "invalid vector")
            count = (last-first)//4
            if count != len(accepted):
                require(count == len(accepted)+1, "unexpected number of insertions")
                addr = r.word(last-4)
                require(self.memory[addr] == len(name)+1 and r.cstring(addr) == name, "name was not copied")
                accepted.append(i)
            if end-first != old_capacity:
                growth.append((end-first)//4)
                old_capacity = end-first
        cpu.context_restore(saved)
        r.regs([(ESP, sp+20), (EAX, 1)])
        r.run(0x443C13, 0x44436F)
        require(cpu.reg_read(ESP) == STACK, "manager stack")
        names = [r.cstring(self.invoke(0x42D1A0, FONTS, i)) for i in range(len(accepted))]
        require(names == [records[j][0] for j in accepted], "catalogue order")
        builtin = [r.cstring(self.invoke(0x42D1A0, FONTS, (-i)&0xFFFFFFFF)) for i in range(1, 6)]
        looked_up = []
        require(builtin[0] == builtin[1], "first two aliases should agree")
        for name in builtin:
            cpu.mem_write(RECORD, name+b"\0")
            looked_up.append(self.invoke(0x43D250, FONTS, RECORD))
        require(self.invoke(0x443C70, FONTS, 0) == FONTS and not self.memory and
                not any(cpu.mem_read(FONTS+16, 12)), "font vector cleanup")
        return dict(charset=cs, records=len(records), accepted=accepted, growth=growth, lookup=looked_up,
                    calls={f"0x{k:X}": v for k, v in sorted(self.calls.items())})


def install_catalog(r, names, gdi=False):
    """Replay copied bytes in a fresh VM, never sharing pointers across emulators."""
    from oracle import ENGINE, TEXT
    require(len(names) <= 4096, "too many names")
    for address, size in ((0x47F0D0, 16), (0x47F3B0, 4)):
        r.cpu.mem_write(address, r.image.block(address, size))
    r.cpu.mem_map(POOL, 0x30000, RW)
    for j, name in enumerate(names):
        dest = POOL + 0x4000 + j*32
        require(len(name) < 32 and b"\0" not in name, "name size")
        r.cpu.mem_write(dest, name + b"\0")
        r.pack(POOL+j*4, "<I", dest)
    first = POOL if names else 0
    r.pack(FONTS+16, "<3I", first, first+4*len(names), first+4*len(names))
    builtin = [r.cstring(r.word(0x47F07C+4*j)) for j in range(4)]
    require(builtin == [r.cstring(r.word(0x47F0D0+4*j)) for j in range(4)] and
            builtin[0] == r.cstring(r.word(0x47F3B0)), "builtin alias tables")
    # Default face in the absence of saved settings.
    r.pack(ENGINE+0x6A66C0, "<2I", r.word(0x47F3B0),
           names.index(builtin[0]) if builtin[0] in names else 0)
    r.text.faces = []
    r.text.detail = True
    if gdi:
        from win_source import WinSource
        cache = {}

        def family(name):
            if name not in cache:
                cache[name] = WinSource(name)
            return cache[name]
        r.text.source.family = family

    def selection(cpu, _pc, _size, _):
        slot, field = divmod(cpu.reg_read(ECX) - TEXT, 0x648)
        require(0 <= slot < 32 and field in (0x524, 0x54C), "invalid font style")
        name = r.cstring(r.word(cpu.reg_read(ESP)+4))
        if name in builtin:
            index = -2-builtin.index(name)
        else:
            index = names.index(name) if name in names else -1
        r.text.faces.append([slot, int(field == 0x54C), index])
    r.cpu.hook_add(UC_HOOK_CODE, selection, begin=0x4259F0, end=0x4259F0)
