"""Original character packing, external glyph table and text slot probes."""
from unicorn import UC_HOOK_CODE
from oracle import EAX, EIP, ECX, ESP, ENGINE, MANAGER, TEXT, HEAP, RW, require
from raster_oracle import OutlineSource, RASTER

GAIJI = ENGINE+0x6A49CC
ALLOC = (0x43EAD5, 0x43E8B6, 0x43EBC8, 0x429C7A, 0x441DA5, 0x4260D1, 0x425A3B, 0x42606E)
FREE = (0x429BFD, 0x4437FD, 0x43EC87, 0x42F7AE, 0x425A1C, 0x430C88, 0x443A59, 0x443A86)
COPY = (0x429C88, 0x43E6A5)
VECTORS = 0x5040000
TARGETS = 0x5500000
UPLOAD = (0x43090D, 0x430A48, 0x430AEA, 0x4337F8)


class TextProbe:
    def __init__(self, r):
        self.r = r
        self.redrawn = []
        self.detail = False
        self.faces = None
        self.texture = None
        self.heap = {}
        self.next = TARGETS
        self.uploads = []
        r.cpu.mem_map(RASTER, TARGETS-RASTER, RW)
        for site in (ALLOC + FREE + COPY + UPLOAD
                     + (0x433728, 0x425A01, 0x433670, 0x430D8E, 0x43374F, 0x430EED, 0x433BE9,
                        0x42FE3E, 0x42FE51, 0x42FF40, 0x4333BC, 0x4334CF, 0x433591)):
            r.cpu.hook_add(UC_HOOK_CODE, self.external, begin=site, end=site)
        self.source = OutlineSource(r, self.heap)
        r.controls.invoke(0x43E890, GAIJI+4)
        for i in range(32):
            t = TEXT+i*0x648
            r.controls.invoke(0x432290, t)
            base = VECTORS + 0x20000*i
            for off, first, length in ((0x574, 0, 0x8000), (0x5B8, 0x8000, 0xA000),
                                       (0x614, 0x12000, 0xC000)):
                ptr = base+first
                r.pack(t+off+12, "<3I", ptr, ptr, ptr+length)

    def allocate(self, length):
        ptr = self.next
        n = max(0x1000, (length+4095) & ~4095)
        require(ptr+n <= TARGETS+0x2000000, "test text buffer budget")
        self.r.cpu.mem_map(ptr, n, RW)
        self.next += n
        return ptr

    def external(self, cpu, pc, size, _):
        r = self.r
        sp = cpu.reg_read(ESP)
        a, b, c, d = r.read(sp, "<4I")
        result = drop = 0
        if pc == 0x433BE9:
            require(0 < a <= 4*1024*1024, "restored text size")
            result = self.allocate(a)
        elif pc == 0x42FE51:
            result = 1  # GdiFlush
        elif pc in (0x42FE3E, 0x42FF40):
            require(RASTER+0x10000 <= a and a+c <= RASTER+0x29800 and c <= 256, "gaiji mask")
            cpu.mem_write(a, bytes(cpu.mem_read(b, c)) if b else bytes(c))
            result = a
        elif pc in (0x430D8E, 0x43374F):
            require(TARGETS <= a and not b and a+c <= self.next, "text clear")
            if self.texture:
                self.texture.clear_source(a, c)
            if c:
                cpu.mem_write(a, bytes(c))
            result = a
        elif pc == 0x430EED:
            require(TARGETS <= a < self.next, "text release")
        elif pc == 0x433670:
            if r.locale:
                return  # execute the original multibyte check
            result = int(0x81 <= a <= 0x9F or 0xE0 <= a <= 0xFC)
        elif pc in ALLOC:
            require(0 < a <= 65536 and r.heap + a < HEAP+0x100000, "text probe allocation")
            result = r.heap
            self.heap[result] = a
            r.heap += (a+15) & ~15
        elif pc == 0x425A01:
            left, right = r.cstring(a), r.cstring(b)
            result = ((left > right) - (left < right)) & 0xFFFFFFFF
        elif pc in FREE or pc in (0x4333BC, 0x4334CF, 0x433591):
            if a:
                self.heap.pop(a)
        elif pc in COPY:
            if pc == 0x43E6A5:
                require(b == d and b <= 256, "glyph table copy")
                b, c = c, d
            else:
                require(self.heap.get(a) == c and b == r.word(MANAGER+0x6A6B98)+32,
                        "external glyph destination or source")
            cpu.mem_write(a, bytes(cpu.mem_read(b, c)))
            result = a
        else:
            slot, delta = divmod(cpu.reg_read(ECX) - TEXT - 4, 0x648)
            require(not delta and 0 <= slot < 32, "text target")
            if pc == 0x433728:
                self.redrawn.append(slot)
                if self.texture:
                    self.texture.attach(slot)
                    return
            else:
                t = TEXT+slot*0x648
                x, y, pixels, w, h = r.read(sp, "<iiIii")
                require(pixels == r.word(t+0x520), "text texture pixels")
                if pc == 0x4337F8:
                    require(self.redrawn[-1] == slot and (x, y, w, h) ==
                            (0, 0, *r.read(t+0x5DC, "<hh")), "repaint dimensions")
                self.uploads.append([slot, x, y, w, h])
                if self.texture:
                    self.texture.attach(slot)
                    return  # execute Graph::UploadTextRect instead of acknowledging the request
                drop = 5
        r.regs([(EIP, pc+size), (ESP, sp+4*drop), (EAX, result)])

    def snapshot(self):
        import struct
        r, rows = self.r, []
        surfaces, packed = [], []
        for slot in range(32):
            t = TEXT+slot*0x648
            if not r.read(t+0x5D4, "<B")[0]:
                continue
            w, h = r.read(t+0x5DC, "<hh")
            if r.locale:
                a, b, c, n = r.read(t+0x580, "<4I")
                require(n <= 16384 and a+2*n == b <= c, "packed history")
                packed.append([slot, list(r.read(a, f"<{n}H")) if n else []])
            start, end = r.read(t+0x620, "<2I")
            require(0 <= end-start <= 0xC000 and (end-start) % 12 == 0, "text rectangle queue")
            queue = [list(r.read(k, "<4hi")) for k in range(start, end, 12)]
            ptr = r.word(t+0x520)
            pixels = r.cpu.mem_read(ptr, w*h*4)
            if self.detail:
                surfaces.append([slot, w, h, list(struct.unpack(f"<{w*h}I", pixels))])
            total = weighted = 0
            for i, (word,) in enumerate(struct.iter_unpack("<I", pixels), 1):
                total += word
                weighted += i*word
            rows.append([slot, *r.read(t+0x5E8, "<hh"), *r.read(t+0x5D5, "<bBBBxB"),
                         *r.read(t+0x640, "<2i"), r.word(t+0x58C), r.word(t+0x5D0),
                         r.read(t+0x62C, "<i")[0], total & 0xFFFFFFFF, weighted & 0xFFFFFFFF, queue])
        events, self.uploads = self.uploads, []
        result = {"slots": rows, "uploads": events}
        if r.locale:
            result["packed"] = packed
        if self.faces is not None:
            result["faces"], self.faces = self.faces, []
        if self.detail:
            result["surfaces"] = surfaces
        if self.texture:
            result["layers"] = [self.texture.snapshot()]
        return result

    def repaint(self):
        r, rows = self.r, []
        for slot in range(32):
            t = TEXT + slot*0x648
            if r.read(t+0x5D4, "<B")[0]:
                rows.append([slot, *r.read(t+0x5E8, "<hh"), *r.read(t+0x5D6, "<BxBxB"),
                             r.word(t+0x640)])
        require(self.redrawn == [v[0] for v in rows], "missing or misordered redraw")
        self.redrawn.clear()
        return rows

    def gaiji(self):
        def items(address):
            start, end = self.r.read(address+12, "<2I")
            require(0 <= end-start <= 256 and not (end-start) % 4, "glyph vector")
            return self.r.read(start, f"<{(end-start)//4}I") if start != end else []
        r, rows = self.r, []
        for index, group in enumerate(items(GAIJI+4)):
            length, capacity = r.read(group+20, "<2I")
            require(length <= capacity < 256, "gaiji key")
            words = r.read(group+4 if capacity < 8 else r.word(group+4), f"<{length}H")
            key = sum(i*w for i, w in enumerate(words, 1))
            for glyph in items(group+0x1C):
                size, w, h, x, y = r.read(glyph+4, "<5h")
                path = r.cstring(r.word(glyph+16))
                ptr = r.word(glyph+20)
                require(self.heap[ptr] == w*h, "external glyph size")
                pixels = r.cpu.mem_read(ptr, w*h)
                rows.append([index, length, key, size, w, h, x, y,
                             sum(i*v for i, v in enumerate(path, 1)),
                             sum(i*v for i, v in enumerate(pixels, 1)) & 0xFFFFFFFF])
        return rows
