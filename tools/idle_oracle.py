"""Run the original outer loop across in-memory snapshots and texture uploads."""
from unicorn import UC_HOOK_CODE
from graph_oracle import EBP
from mixed_oracle import MixedTrace
from movie_oracle import MovieProbe
from oracle import EAX, ECX, ESP, STACK, MANAGER, ENGINE, require
from save_oracle import SaveProbe
from text_oracle import TextProbe
from window_oracle import WindowReference

START = 0xFFFFFFF8


class InlineSave(SaveProbe):
    def external(self, cpu, pc, size, arg):
        if pc == 0x43EED7 and self.r.mounted:
            self.r.end_lookup(require_read=False)
            self.r.mounted.last = None
        super().external(cpu, pc, size, arg)
        if pc == 0x43F83C:
            self.r.event("clock", self.r.saved)
            cpu.reg_write(EAX, (START + self.r.saved) & 0xffffffff)


class InteractiveReference(WindowReference):
    step_budget = 60000000

    def __init__(self, image, case):
        super().__init__(image, case.script, case.canvas, case.monitor, case.hold, case.mounts)
        self.mounted = getattr(self, "mounted", None)
        self.saves = InlineSave(self, render=True)
        self.movie = MovieProbe(self, None)
        self.cards = self.graph = MixedTrace(self)
        self.text = TextProbe(self)
        self.text.texture = self.graph
        self.resumes = 0
        for pc in (0x43F570, 0x43F61C, 0x43F84F):
            self.cpu.hook_add(UC_HOOK_CODE, self.timing, begin=pc, end=pc)
        self.regs([(ESP, STACK), (ECX, MANAGER)])

    def timing(self, cpu, pc, size, _):
        sp = cpu.reg_read(ESP)
        if pc == 0x43F570:
            self.resuming = bool(self.read(ENGINE+0xFD9, "<B")[0])
            if self.resuming:
                # Control the *previous* stack contents. The resume path does
                # not initialize this slot before the clock subtraction.
                self.pack(sp-0x10C, "<I", (START+self.baseline) & 0xffffffff)
                self.resumes += 1
        elif pc == 0x43F61C:
            require(self.resuming and self.word(sp+16) == (START+self.baseline) & 0xffffffff,
                    "resume stack slot")
        elif self.resuming:
            require(cpu.reg_read(EBP) == (START+self.baseline) & 0xffffffff, "resume base")

    def resource(self, address, surface=True):
        if not surface and hasattr(self, "graph"):
            if address in self.graph.textures:
                return self.graph.textures[address][1]["id"]
            if address in self.graph.handles:
                return self.graph.handles[address]
        return super().resource(address, surface)

    def end_lookup(self, require_read=True):
        require(not self.mounted.handles and self.mounted.source is None, "unfinished read")
        if require_read:
            require(self.mounted.last or self.saves.reloads, "missing resource")

    def step(self, row):
        self.saved = self.baseline = 0
        if row[0] == "idle" and row[4:5] == ("time",):
            self.saved, self.baseline = row[5:]
            row = row[:4]
        self.saves.reloads.clear()
        self.graph.events.clear()
        self.graph.text_events.clear()
        self.graph.order.clear()
        result = super().step(row)
        result["checkpoint"] = [self.saves.writes, self.saves.loads,
                                self.read(ENGINE+0xFD9,"<B")[0],
                                1-self.read(MANAGER+0x6A7E70,"<B")[0]]
        return result


class ChartReference(InteractiveReference):
    """A larger guest arena for the original procedural chart and its reload."""
    step_budget = None  # wall-time bound, still check the exact loop exit
    tile_capacity = 64

    def mount(self, mounts):
        from resources_oracle import ResourceProbe
        return ResourceProbe(self, mounts, limit=8<<20, scratch=0x14000000, arena=64<<20)

    def cstring(self, address):
        # The chart's ASCII keyboard legend is longer than an API name.
        # Do not read beyond the page for shorter sentinel strings.
        raw = bytes(self.cpu.mem_read(address,64))
        while 0 not in raw and len(raw)<256:
            raw += bytes(self.cpu.mem_read(address+len(raw),64))
        require(0 in raw, "unterminated fixture string")
        return raw.split(b"\0",1)[0]
