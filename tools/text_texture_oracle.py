"""Run native text rectangle uploads and independently sample the native masks.

The original x86 graph owns a simulated managed texture with a non-tight
pitch. The second plane is a separate calculation based on Studio 1.00,
never attributed to the unmodified executable. All inputs are synthetic.
"""
from struct import unpack
from oracle import EAX, ECX, EIP, ESP, RW, TEXT, UC_HOOK_CODE, require
from raster_oracle import MASK, RASTER

HANDLE = 0xA000000
SURFACE = HANDLE+0x1000
PADDING = b"\xa7"*20


def sample(mask, colors, x, y, width, height):
    # Work in separate integer channels, clipping to the glyph rectangle.
    total = [0]*4
    for j, wy in enumerate((1, 3, 3, 1), y-1):
        if not 0 <= j < height:
            continue
        for i, wx in enumerate((1, 3, 3, 1), x-1):
            if 0 <= i < width:
                total[mask[j*384+i]] += wx*wy
    return sum(((32+sum(n*(c >> s & 255) for n, c in zip(total, colors)))//64) << s
               for s in (0, 8, 16, 24))


def blend(old, new):
    a = new >> 24
    alpha = 255 - (255-(old >> 24))*(255-a)//255
    return (alpha << 24) + sum((((old >> s & 255)*(255-a)+(new >> s & 255)*a)//255) << s
                               for s in (0, 8, 16))


class TextTexture:
    def __init__(self, r, slot=1, width=241, height=87):
        self.r, self.slot = r, slot
        self.t = TEXT+slot*0x648
        self.w, self.h = width, height
        self.cols, self.rows = 1 << (width-1).bit_length(), 1 << (height-1).bit_length()
        require(1 <= width <= 1024 and 1 <= height <= 1024, "test texture size")
        self.pitch = self.cols*4+len(PADDING)
        r.cpu.mem_map(HANDLE, 4096+((self.pitch*self.rows+4095) & ~4095), RW)
        r.pack(HANDLE, "<I", HANDLE+0x200)
        r.cpu.mem_write(SURFACE, (bytes(self.cols*4)+PADDING)*self.rows)
        self.locked, self.ready = False, False
        self.high = [0]*(4*width*height)
        self.shown = self.high.copy()
        self.history, self.calls = [], []
        self.glyphs = self.ruby = 0
        for pc in (0x428B41, 0x424550, 0x4243D0, 0x42446E, 0x4244BA, 0x4244ED,
                   0x4240ED, 0x424108, 0x424124):
            r.cpu.hook_add(UC_HOOK_CODE, self.step, begin=pc, end=pc)

    def clear_source(self, ptr, size):
        require(ptr == self.r.word(self.t+0x520) and size == self.w*self.h*4, "source clear")
        self.high = [0]*len(self.high)

    def attach(self, slot):
        r = self.r
        require(slot == self.slot and r.read(self.t+0x5DC, "<hh") == (self.w, self.h), "text slot")
        # Verify the descriptor written by the engine itself.
        g = self.t+4
        require(self.ready and r.word(g+4) == HANDLE and r.read(g+0x407, "<B")[0] == 1
                and r.read(g+0x508, "<B")[0] == 1 and r.read(g+0x510, "<hh") == (self.w, self.h)
                and [r.word(g+i) for i in (0x408, 0x448, 0x488, 0x4C8)] ==
                [self.cols, self.rows, self.w, self.h], "texture descriptor")

    def compose(self, style, glyph, ruby):
        r = self.r
        require(glyph == RASTER+0x2C and r.word(RASTER+0x14) == MASK, "glyph source")
        w, h = r.read(glyph+0x6600, "<II")
        x, y = r.read(self.t+0x5E8, "<hh")
        if not ruby and r.read(style+20, "<B")[0] == 2:
            y += r.read(style+4, "<B")[0] + r.read(style+36, "<h")[0]
        require(0 < w <= 96 and 0 < h <= 68, "glyph dimensions")
        self.glyphs += 1
        self.ruby += int(bool(ruby))
        edge, face, shadow = r.read(self.t+(0x54C if ruby else 0x524)+12, "<3I")
        mask = r.cpu.mem_read(MASK, 384*h*4)
        for j in range(max(0, -y), min(h, self.h-y)):
            row = r.read(glyph+j*384, f"<{w}I")
            for i in range(max(0, -x), min(w, self.w-x)):
                if not row[i] >> 24:
                    continue
                for dx, dy in ((0, 0), (1, 0), (0, 1), (1, 1)):
                    v = sample(mask, (0, face, edge, shadow), i*4+2*dx, j*4+2*dy, w*4, h*4)
                    pos = (2*(y+j)+dy)*self.w*2+2*(x+i)+dx
                    self.high[pos] = blend(self.high[pos], v)

    def step(self, cpu, pc, size, _):
        r, sp = self.r, cpu.reg_read(ESP)
        a, b, c, d, e = r.read(sp, "<5I")
        if pc == 0x424550:
            require(cpu.reg_read(ECX) == self.t, "text receiver")
            self.compose(b, c, d & 255)
            return
        if pc == 0x4243D0:
            require(cpu.reg_read(ECX) == self.t+4 and d == r.word(self.t+0x520), "graph receiver")
            self.calls.append(["request", *r.read(sp+4, "<ii"), *r.read(sp+16, "<ii")])
            return
        result, drop = 0, 0
        if pc == 0x428B41:
            fmt, pool, out = r.read(sp+20, "<III")
            require(not self.ready and out == self.t+8 and
                    (b, c, d, e, fmt, pool) == (self.cols, self.rows, 1, 0, 21, 1), "texture allocation")
            self.ready = True
            self.calls.append(["texture", b, c, fmt, pool])
            r.pack(out, "<I", HANDLE)
            drop = 8
        elif pc in (0x42446E, 0x4240ED):
            require(not self.locked and (a, b, d, e) == (HANDLE, 0, 0, 0), "texture lock")
            self.locked = True
            self.calls.append(["clear" if pc == 0x4240ED else "copy", 0, 0])
            r.pack(c, "<II", self.pitch, SURFACE)
            drop = 5
        elif pc in (0x4244ED, 0x424124):
            require(self.locked and (a, b) == (HANDLE, 0), "texture unlock")
            self.locked = False
            drop = 2
        else:
            require(self.locked, "copy outside lock")
            y, x4 = divmod(a-SURFACE, self.pitch)
            x, n = x4//4, c//4
            require(x4 % 4 == c % 4 == 0 and 0 < c <= self.cols*4 and
                    y < self.rows and x+n <= self.cols and y >= 0, "texture row")
            self.calls[-1][1] += 1
            self.calls[-1][2] += c
            if pc == 0x424108:
                require(not b and not x and n == self.cols, "clear row")
                cpu.mem_write(a, bytes(c))
                if y < self.h:
                    start = y*self.w*4
                    self.shown[start:start+self.w*4] = [0]*(self.w*4)
            else:
                require(y < self.h and x+n <= self.w and
                        b == r.word(self.t+0x520)+4*(y*self.w+x), "input pitch")
                cpu.mem_write(a, bytes(cpu.mem_read(b, c)))
                for j in (0, 1):
                    start = (2*y+j)*self.w*2 + x*2
                    self.shown[start:start+n*2] = self.high[start:start+n*2]
            result = a
        r.regs([(EIP, pc+size), (EAX, result), (ESP, sp+4*drop)])

    def pixels(self):
        require(not self.locked, "texture remains locked")
        raw = self.r.cpu.mem_read(SURFACE, self.rows*self.pitch)
        lines = [raw[i:i+self.pitch] for i in range(0, len(raw), self.pitch)]
        require(all(line[-len(PADDING):] == PADDING for line in lines), "pitch padding modified")
        require(all(not any(row[self.w*4:self.cols*4]) for row in lines[:self.h]) and
                all(not any(row[:self.cols*4]) for row in lines[self.h:]), "unused texels modified")
        src = b"".join(row[:self.w*4] for row in lines[:self.h])
        return list(unpack(f"<{self.w*self.h}I", src))

    def snapshot(self):
        low, high = self.pixels(), self.shown.copy()
        changed = detail = 0
        for i, v in enumerate(low):
            y, x = divmod(i, self.w)
            k = 4*y*self.w+2*x
            values = high[k:k+2]+high[k+2*self.w:k+2*self.w+2]
            changed += 4-values.count(v)
            detail += len(set(values)) > 1
        self.history.append(self.calls)
        self.calls = []
        return dict(slot=self.slot, size=[2*self.w, 2*self.h], base=low, sharp=high,
                    visible=sum(x >> 24 != 0 for x in low), detail=detail, different=changed)
