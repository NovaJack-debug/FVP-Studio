"""Trace the x86 texture lifecycle with interleaved text, graphics and masks."""
from unicorn import UC_HOOK_CODE
from graph_render_oracle import GraphRender, GraphTrace
from graph_oracle import EBP
from oracle import EAX, EIP, ECX, ESP, TEXT, RW, require
from text_oracle import TextProbe

# Separate from the pinned executable, the VM, graph tiles, mask and resource heaps.
TABLE = 0xA000000
SURFACES = TABLE + 4096


class MixedTrace(GraphTrace):
    """Only substitute the D3D memory, COM calls and C row-copy primitives."""

    def __init__(self, r):
        super().__init__(r)
        self.textures, self.text_events = {}, []
        self.ptr = SURFACES
        self.locked = self.pending = None
        self.serial = self.rows = self.clears = 0
        self.order = []
        self.sizes = {}
        r.cpu.mem_map(TABLE, 0x1000, RW)
        for site in (0x4289F0, 0x4243D0, 0x42446E, 0x4244BA, 0x4244ED):
            r.cpu.hook_add(UC_HOOK_CODE, self.external, begin=site, end=site)

    def clear_source(self, ptr, size):
        r = self.r
        require(any(r.word(TEXT+i*0x648+0x520) == ptr and
                    size == 4*t["w"]*t["h"] for i, t in self.textures.values()),
                "unexpected text pixel array")
        self.clears += 1

    def attach(self, slot):
        t = TEXT+slot*0x648
        obj = self.r.word(t+8)
        i, desc = self.textures[obj]
        require(i == slot and self.r.read(t+0x5DC, "<hh") == (desc["w"], desc["h"]),
                "upload slot and dimensions")

    def event(self, action, obj, region=None, data=None):
        slot, desc = self.textures[obj]
        self.order.append(("text", len(self.text_events)))
        self.text_events.append((action, len(self.r.calls), slot, desc["id"], region, data))

    def create(self, cpu, sp):
        r = self.r
        _, w, h, level, usage, fmt, pool, out = r.read(sp, "<8I")
        slot, delta = divmod(cpu.reg_read(EBP)-TEXT-4, 0x648)
        t = TEXT+slot*0x648
        require(not delta and 0 <= slot < 32 and out == t+8 and
                all(i != slot for i, _ in self.textures.values()), "text receiver or ownership")
        v, u = self.sizes[slot]
        require(0 < v <= 1024 and 0 < u <= 1024 and
                (w, h, level, usage, fmt, pool) ==
                (1 << (v-1).bit_length(), 1 << (u-1).bit_length(), 1, 0, 21, 1), "text surface")
        self.serial += 1
        obj = TABLE + self.serial*4
        pitch = w*4+28
        span = (pitch*h+4095) & ~4095
        require(obj < SURFACES and self.ptr+span <= TABLE+0x4000000, "mixed texture budget")
        cpu.mem_map(self.ptr, span, RW)
        cpu.mem_write(self.ptr, b"\xcc"*span)
        r.pack(obj, "<I", TABLE)
        r.pack(out, "<I", obj)
        r.count += 1
        self.textures[obj] = (slot, dict(id=r.count, w=v, h=u, tw=w, th=h, pitch=pitch,
                                         address=self.ptr, span=span))
        self.ptr += span
        r.event("alloc", r.count, w, h, usage, pool)

    def external(self, cpu, pc, size, _):
        r, sp = self.r, cpu.reg_read(ESP)
        a, b, c, d, e = r.read(sp, "<5I")
        if pc == 0x4289F0:
            base = cpu.reg_read(ECX)
            if TEXT <= base < TEXT+32*0x648:
                slot, delta = divmod(base-TEXT-4, 0x648)
                require(not delta and d & 255 == 1, "expected single text surface")
                self.sizes[slot] = (b, c)
            return
        if pc == 0x4243D0:
            base = cpu.reg_read(ECX)
            obj = r.word(base+4)
            slot, desc = self.textures[obj]
            x, y = r.read(sp+4, "<ii")
            w, h = r.read(sp+16, "<ii")
            require(base == TEXT+slot*0x648+4 and d == r.word(base+0x51C),
                    "text rectangle source")
            self.pending = (obj, (max(0, x), max(0, y), min(x+w, desc["w"]), min(y+h, desc["h"])))
            return
        drop = result = 0
        if pc == 0x428B41 and TEXT <= cpu.reg_read(EBP) < TEXT+32*0x648:
            self.create(cpu, sp)
            drop = 8
        elif pc == 0x424181 and a in self.textures:
            require(self.locked is None, "text release during a write")
            self.event("release", a)
            del self.textures[a]
            drop = 1
        elif pc in (0x4240ED, 0x42446E) and a in self.textures:
            _, desc = self.textures[a]
            require(self.locked is None and (b,d,e) == (0,0,0), "text LockRect")
            if pc == 0x4240ED:
                op, box = "clear", (0, 0, desc["tw"], desc["th"])
            else:
                require(self.pending and self.pending[0] == a, "unpaired text write")
                op, box = "publish", self.pending[1]
                self.pending = None
            self.locked = (a, op, box, [])
            r.pack(c, "<II", desc["pitch"], desc["address"])
            drop = 5
        elif pc in (0x424108, 0x4244BA) and SURFACES <= a < self.ptr:
            obj, op, box, rows = self.locked
            slot, desc = self.textures[obj]
            x, y, right, bottom = box
            row = y+len(rows)
            require(row < bottom and c == 4*(right-x) > 0 and
                    a == desc["address"]+row*desc["pitch"]+4*x, "text destination pitch")
            if pc == 0x424108:
                require(op == "clear" and not b, "unexpected text clear")
                data = bytes(c)
            else:
                src = r.word(TEXT+0x648*slot+0x520)
                require(op == "publish" and b == src+4*(row*desc["w"]+x), "text source pitch")
                data = bytes(cpu.mem_read(b, c))
            cpu.mem_write(a, data)
            rows.append(data)
            self.rows += 1
            result = a
        elif pc in (0x424124, 0x4244ED) and a in self.textures:
            obj, op, box, rows = self.locked
            require(obj == a and not b and len(rows) == box[3]-box[1], "text UnlockRect")
            self.event(op, obj, box, b"".join(rows))
            self.locked = None
            drop = 2
        else:
            start = len(self.events)
            super().external(cpu, pc, size, _)
            if len(self.events) != start:
                self.order.append(("graph", start))
            return
        r.regs([(EIP, pc+size), (EAX, result), (ESP, sp+4*drop)])


class MixedRender(GraphRender):
    trace_type = MixedTrace

    def __init__(self, image, mounts, family=None):
        super().__init__(image, mounts)
        self.family = family

    def graph_source(self):
        super().graph_source()
        self.text = TextProbe(self)
        self.text.texture = self.graph
        if self.family:
            from win_source import WinSource
            self.text.source.provider = WinSource(self.family)

    def resource(self, address, surface=True):
        if not surface and hasattr(self, "graph") and address in self.graph.textures:
            return self.graph.textures[address][1]["id"]
        return super().resource(address, surface)
