"""Give the original font code a monochrome fixture or measured GDI data."""
from unicorn import UC_HOOK_CODE
from oracle import EAX, ECX, EIP, ESP, require

RASTER = 0x5000000
MASK = RASTER+0x10000
BITS = RASTER+0x30000
GDI = (0x42D1FB, 0x42D24D, 0x432792, 0x4327A6, 0x4327CF, 0x4327EB,
       0x43280D, 0x432819, 0x43288C, 0x43289F, 0x432924)


class OutlineSource:
    def __init__(self, r):
        self.r = r
        self.fonts = {}
        self.provider = None
        self.serial = self.selected = 1
        r.pack(RASTER+4, "<I", 0xA0)
        r.pack(RASTER+0x14, "<I", MASK)
        r.controls.invoke(0x43E890, RASTER+0x6754)
        r.pack(RASTER+0x6760, "<3I", BITS, BITS, BITS+0x4000)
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
            self.fonts[self.serial] = height if self.provider else max(3, height)
            result, drop = self.serial, 14
        elif pc == 0x42D1FB:
            self.fonts.pop(a)
            result, drop = 1, 1
        elif pc in (0x432792, 0x43289F):
            require(a == 0xA0 and (b == 1 or b in self.fonts), "select synthetic font")
            result, self.selected, drop = self.selected, b, 2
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
            if self.provider:
                _, box, raw = self.provider.get(height, b, c)
                r.pack(d, "<IIiihh", *box)
                if out:
                    require(pc == 0x43288C and out == BITS and 0 < len(raw) == n <= 0x4000,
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
                require(pc == 0x43288C and out == BITS and 0 < result == n <= 0x4000,
                        "outline destination")
                bitmap = bytearray(n)
                for y in range(rows):
                    for x in range(width):
                        if (x//4+3*(y//4)+b) % 5:
                            bitmap[y*pitch+x//8] |= 128 >> (x%8)
                cpu.mem_write(out, bytes(bitmap))
        r.regs([(EAX, result), (EIP, pc+size), (ESP, sp+4*drop)])
