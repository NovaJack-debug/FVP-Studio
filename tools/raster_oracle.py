"""Give the original font code a monochrome fixture or measured GDI data."""
from unicorn import UC_HOOK_CODE
from oracle import EAX, ECX, EIP, ESI, ESP, MANAGER, STACK, require

RASTER = 0x5000000
MASK = RASTER+0x10000
GDI = (0x42D1FB, 0x42D24D, 0x432792, 0x4327A6, 0x4327CF, 0x4327EB,
       0x43280D, 0x432819, 0x43288C, 0x43289F, 0x432924)


HEADER = RASTER+0x30000
DC, DIB, PREVIOUS = 0xA0, 0xB1, 0xB2
DEVICE = {
    0x441C98: (0x45D034, "CreateCompatibleDC"),
    0x441D07: (0x45D030, "CreateDIBSection"),
    0x441D15: (0x45D024, "SelectObject"),
    0x441D27: (0x45D02C, "SetTextColor"),
    0x441D33: (0x45D028, "SetBkMode"),
    0x4439FF: (0x45D024, "SelectObject"),
    0x443A14: (0x45D018, "DeleteObject"),
    0x443A29: (0x45D03C, "DeleteDC"),
}


class RasterWorkspace:
    """Run allocation and lifetime code with a bounded in-memory DIB stand-in."""
    def __init__(self, r, heap):
        self.r, self.heap = r, heap
        self.calls, self.growth = [], []
        self.released = False
        for addr, function in DEVICE.values():
            require(r.image.import_name(addr) == function, "raster import")
        for pc in (*DEVICE, 0x444300, 0x441CA3, 0x441CAE, 0x443AA0, 0x430C54, 0x430CA1):
            r.cpu.hook_add(UC_HOOK_CODE, self.api, begin=pc, end=pc)
        # Startup has a pending cdecl argument from an earlier CRT call.
        r.regs([(ESP, STACK-4), (ESI, MANAGER)])
        r.run(0x4442FB, 0x444338, 30000)
        require(r.cpu.reg_read(ESP) == STACK-4 and r.word(STACK-4) == 28, "font object size")
        require(r.word(MANAGER+0x90) == RASTER and
                r.read(RASTER+4, "<3I") == (DC, DIB, PREVIOUS) and
                r.word(RASTER+0x14) == MASK, "raster startup fields")
        require(not any(r.cpu.mem_read(RASTER+0x2C, 0x6600)) and
                not any(r.cpu.mem_read(RASTER+0x6760, 12)), "raster initial state")
        self.proxy = r.word(RASTER+0x6754)
        require(self.heap.get(self.proxy) == 4 and r.word(self.proxy) == RASTER+0x6754,
                "raster vector owner")

    def api(self, cpu, pc, size, _):
        r, sp = self.r, cpu.reg_read(ESP)
        a, b, c, d, e, f = r.read(sp, "<6I")
        result, drop = 0, 0
        if pc in DEVICE:
            self.calls.append(DEVICE[pc][1])
        if pc == 0x444300:
            require(a == 0x676C, "raster allocation")
            cpu.mem_write(RASTER+0x2C, b"\xA5"*0x6600)
            result = RASTER
        elif pc == 0x441C98:
            require(a == 0, "raster screen DC")
            result, drop = DC, 1
        elif pc == 0x441CA3:
            require(a == 48, "bitmap info size")
            cpu.mem_write(HEADER, b"\xA5"*48)
            result = HEADER
        elif pc == 0x441CAE:
            require((a, b, c) == (HEADER, 0, 48), "bitmap info reset")
            cpu.mem_write(a, bytes(c))
            result = a
        elif pc == 0x441D07:
            require((a, b, c, d, e, f) == (DC, HEADER, 0, RASTER+0x14, 0, 0), "DIB arguments")
            self.header = list(r.read(b, "<IiiHHIIiiIIII"))
            require(self.header == [40, 384, -272, 1, 8, 0, 0, 0, 0, 2, 2, 0, 0xFFFFFF],
                    "DIB header or palette")
            r.pack(d, "<I", MASK)
            result, drop = DIB, 6
        elif pc in (0x441D15, 0x4439FF):
            require((a, b) == (DC, DIB if pc == 0x441D15 else PREVIOUS), "DIB selection")
            result, drop = (PREVIOUS if b == DIB else DIB), 2
        elif pc == 0x441D27:
            require((a, b) == (DC, 0xFFFFFF), "DIB text color")
            drop = 2
        elif pc == 0x441D33:
            require((a, b) == (DC, 1), "transparent background")
            result, drop = 2, 2
        elif pc in (0x443A14, 0x443A29):
            require(a == (DIB if pc == 0x443A14 else DC), "DIB/DC cleanup")
            result, drop = 1, 1
        elif pc == 0x443AA0:
            require(a == RASTER and not self.released, "raster release")
            self.released = True
        elif pc == 0x430C54:
            require(b == d and 0 < d <= self.heap.get(c, 0) and d <= self.heap.get(a, 0),
                    "bitmap vector copy")
            cpu.mem_write(a, bytes(cpu.mem_read(c, d)))
        else:
            first, last, end = r.read(RASTER+0x6760, "<3I")
            if cpu.reg_read(ESI) == RASTER+0x6754:
                old = self.growth[-1] if self.growth else 0
                require(self.heap.get(first) == end-first == max(last-first, old+old//2),
                        "bitmap growth")
                self.growth.append(end-first)
            return  # continue the original epilogue
        r.regs([(EIP, pc+size), (EAX, result), (ESP, sp+drop*4)])

    def verify(self, addr, n):
        first, last, end = self.r.read(RASTER+0x6760, "<3I")
        require(first == addr and last-first == n and n <= end-first == self.heap.get(first)
                and 0 < n <= 0x4000, "raster bitmap vector")

    def close(self):
        r = self.r
        first = r.word(RASTER+0x6760)
        r.controls.invoke(0x443A90, RASTER, 1)
        require(self.released and r.cpu.reg_read(EAX) == RASTER and
                self.proxy not in self.heap and first not in self.heap and
                not any(r.cpu.mem_read(RASTER+4, 12)) and not any(r.cpu.mem_read(RASTER+0x6760, 12)),
                "raster shutdown")
        require(self.calls == [call for _, call in DEVICE.values()], "raster device API sequence")
        return dict(object_bytes=0x676C, header=self.header, calls=self.calls, growth=self.growth)


class OutlineSource:
    def __init__(self, r, heap):
        self.r = r
        self.fonts = {}
        self.provider = self.family = None
        self.sources = {}
        self.serial = self.selected = 1
        self.workspace = RasterWorkspace(r, heap)
        for site in GDI:
            r.cpu.hook_add(UC_HOOK_CODE, self.external, begin=site, end=site)
        # Check the font request before the original calls CreateFontA.
        r.cpu.hook_add(UC_HOOK_CODE, self.font, begin=0x42D1F0, end=0x42D1F0)

    def font(self, cpu, pc, size, _):
        self.style = cpu.reg_read(ECX)

    def external(self, cpu, pc, size, _):
        r = self.r
        sp = cpu.reg_read(ESP)
        a, b, c, d, n, out, matrix = r.read(sp, "<7I")
        drop, result = 0, 0
        if pc == 0x42D24D:
            edge, height, shadow = r.read(self.style+0x18, "<3i")
            expected = -(4*height-2*edge-shadow)*95
            require(r.read(sp, "<i")[0] == int(expected/100), "font height formula")
            require(r.read(sp+4, "<12I") == (0,0,0,0,0,0,0,128,0,0,0,0), "font parameters")
            self.serial += 1
            height = -r.read(sp, "<i")[0]
            if self.family:
                self.sources[self.serial] = self.family(r.cstring(r.word(sp+52)))
            self.fonts[self.serial] = height if self.family or self.provider else max(3, height)
            result, drop = self.serial, 14
        elif pc == 0x42D1FB:
            self.fonts.pop(a)
            self.sources.pop(a, None)
            result, drop = 1, 1
        elif pc in (0x432792, 0x43289F):
            require(a == 0xA0 and (b == 1 or b in self.fonts), "select synthetic font")
            result, self.selected, drop = self.selected, b, 2
            if self.family:
                self.provider = self.sources.get(b)
        elif pc == 0x4327A6:
            require(b == RASTER+0x6634, "text metrics address")
            result, drop = 1, 2
        elif pc == 0x4327EB:
            require((b,c) == (0xD4,RASTER+0x6680), "outline metrics address")
            height = self.fonts[self.selected]
            ascent = self.provider.ascent(height) if self.provider else height
            r.pack(c+0x60, "<I", ascent)
            result, drop = b, 3
        elif pc == 0x432819:
            pass  # GetLastError after an empty character
        elif pc == 0x432924:
            require((a,b,c) == (MASK,0,384*272), "mask reset")
            cpu.mem_write(a, bytes(c))
            result = a
        else:
            require(a == 0xA0 and c in (0,1) and d == RASTER+0x666C and matrix == 0x45D8F8,
                    "unexpected GetGlyphOutlineA")
            height = self.fonts[self.selected]
            if out:
                self.workspace.verify(out, n)
            if self.provider:
                _, box, raw = self.provider.get(height, b, c)
                r.pack(d, "<IIiihh", *box)
                if out:
                    require(pc == 0x43288C and 0 < len(raw) == n <= 0x4000,
                            "GDI bitmap bounds")
                    cpu.mem_write(out, raw)
                r.regs([(EAX, len(raw)), (EIP, pc+size), (ESP, sp+28)])
                return
            advance = height if b > 255 else (height+1)//2
            width, rows = max(1,advance-2), height-2
            pitch = ((width+31)//32)*4
            if b == 32:
                width = rows = 0
            r.pack(d, "<IIiihh", width, rows, 1, height-1, advance, 0)
            result, drop = (pitch*rows if c else 0), 7
            if out:
                require(pc == 0x43288C and 0 < result == n <= 0x4000,
                        "outline destination")
                bitmap = bytearray(n)
                for y in range(rows):
                    for x in range(width):
                        if (x//4+3*(y//4)+b) % 5:
                            bitmap[y*pitch+x//8] |= 128 >> (x%8)
                cpu.mem_write(out, bytes(bitmap))
        r.regs([(EAX, result), (EIP, pc+size), (ESP, sp+4*drop)])
