"""Synthetic DirectShow endpoints for the original movie controller.

A test declares the available names and per-frame events. No host file,
decoder, audio sink, window, or actual COM interface is ever used.
"""
from unicorn import UC_HOOK_CODE
from oracle import EAX, ECX, EIP, ESP, MANAGER, VIDEO, RW, require

OBJ = 0x6900000
BASE = OBJ+0x1000
RENDERER = OBJ+0x2000
GRAPH, SOURCE, PIN, CONTROL, POSITION, EVENTS, AUDIO = [BASE+i*32 for i in range(7)]
TERMINATE = (0x42210B, 0x42211A, 0x42212C, 0x422143, 0x42215A, 0x422171, 0x422188,
             0x4224CA, 0x4224E5, 0x422556, 0x422565, 0x4226D1, 0x4226EC)
QUERY = {0x421DF1: CONTROL, 0x421E11: POSITION, 0x421E31: EVENTS, 0x421E51: AUDIO}


class MovieProbe:
    def __init__(self, r, movies):
        self.r = r
        self.events = {("root/" + key).replace("/", "\\").encode("ascii"): pattern
                       for key, pattern in (movies or {}).items()}
        self.pattern = ""
        self.event = 0
        self.seeks = self.volume = self.requests = self.starts = self.stops = self.completed = 0
        r.cpu.mem_map(OBJ, 0x4000, RW)
        for address in [GRAPH, SOURCE, PIN, CONTROL, POSITION, EVENTS, AUDIO, RENDERER+12]:
            r.pack(address, "<I", BASE+0x400)
        r.cpu.mem_write(OBJ+0x100, b"root\0")
        r.pack(MANAGER+0x6A7E60, "<I", OBJ+0x100)
        r.pack(VIDEO+0x2D4, "<I", OBJ)
        r.controls.invoke(0x422300, OBJ, VIDEO)
        for site in (TERMINATE + tuple(QUERY) +
                     (0x4224AB, 0x4224F3, 0x422515, 0x42257B, 0x4225A1, 0x4225BE,
                      0x4225E0, 0x4225F7, 0x4226BA, 0x4221DB, 0x42228F, 0x4222B7, 0x4222D7,
                      0x42279B)):
            r.cpu.hook_add(UC_HOOK_CODE, self.external, begin=site, end=site)

    def external(self, cpu, pc, size, _):
        r = self.r
        sp = cpu.reg_read(ESP)
        a,b,c,d,f,g = r.read(sp, "<6I")
        drop, result, resume = 0, 0, pc+size
        if pc in TERMINATE:
            if pc == 0x42211A:
                require(a == CONTROL, "movie graph stop")
                self.stops += 1
                self.pattern = ""
            drop = 1
        elif pc in QUERY:
            require(a == GRAPH, "movie graph query")
            r.pack(c, "<I", QUERY[pc])
            drop = 3
        elif pc == 0x4224AB:
            require(f == OBJ+8, "movie graph output")
            r.pack(f, "<I", GRAPH)
            drop = 5
        elif pc == 0x4224F3:
            require(a == 0x1A8, "movie renderer allocation")
            result = RENDERER
        elif pc == 0x422515:
            require(cpu.reg_read(ECX) == RENDERER and a == VIDEO, "movie renderer")
            r.pack(b, "<I", 0)
            r.pack(RENDERER+0x164, "<I", 1)
            r.pack(RENDERER+0x19C, "<B", 0)
            drop, result = 2, RENDERER
        elif pc == 0x42257B:
            require(a == GRAPH and b == RENDERER+12, "movie renderer filter")
            drop = 3
        elif pc == 0x4225A1:
            require(a == b == 0 and d == 0xffffffff and g == 260, "movie name conversion")
            path = r.cstring(c)
            wide = path.decode("ascii").encode("utf-16-le")+b"\0\0"
            cpu.mem_write(f, wide)
            drop, result = 6, len(wide)//2
        elif pc == 0x4225BE:
            path = r.cstring(r.word(OBJ+0x20))
            require(a == GRAPH and bytes(cpu.mem_read(b, 2*len(path))).decode("utf-16-le")
                    == path.decode("ascii"), "movie source path")
            self.requests += 1
            self.pattern = self.events.get(path, "")
            if self.pattern:
                r.pack(d, "<I", SOURCE)
            else:
                result = 0x80004005
            drop = 4
        elif pc == 0x4225E0:
            require(a == SOURCE, "movie source pin")
            r.pack(c, "<I", PIN)
            drop = 3
        elif pc == 0x4225F7:
            require(a == GRAPH and b == PIN, "movie render pin")
            drop = 2
        elif pc == 0x4226BA:
            require(a == AUDIO, "movie volume")
            self.volume = r.read(sp+4, "<i")[0]
            drop = 2
        elif pc == 0x42279B:
            require(a == CONTROL, "movie replay on Load")
            self.starts += 1
            drop = 1
        elif pc == 0x4221DB:
            require(b == CONTROL, "movie run")
            self.starts += 1
            drop, resume = 2, a
        elif pc == 0x42228F:
            require(a == EVENTS and f == 0, "movie event poll")
            if self.event & 2:
                r.pack(b, "<I", 1)
                r.pack(c, "<I", 0)
                r.pack(d, "<I", 0)
            else:
                result = 0x80004004
            drop = 5
        elif pc == 0x4222B7:
            require((a,b,c) == (POSITION,0,0), "movie loop seek")
            self.seeks += 1
            drop = 3
        else:
            require(pc == 0x4222D7 and (a,b,c,d) == (EVENTS,1,0,0), "release event")
            self.completed += 1
            drop = 4
        r.regs([(EAX, result), (ESP, sp+drop*4), (EIP, resume)])

    def supply_event(self, synthetic_arrival=True):
        self.event = int(self.pattern[:1] or "0")
        self.pattern = self.pattern[1:]
        if synthetic_arrival:
            self.r.pack(RENDERER+0x19C, "<B", self.event & 1)

    def advance(self):
        self.supply_event()
        self.r.controls.invoke(0x422260, OBJ)

    def effect(self):
        r = self.r
        path = r.cstring(r.word(OBJ+0x20))
        return [*r.read(OBJ+0x24, "<3B"), int(bool(r.word(OBJ+0x1C))), r.word(VIDEO+0x2D8),
                self.requests, self.starts, self.stops, self.completed, self.seeks, self.volume,
                len(path), sum(i*x for i,x in enumerate(path, 1))]
