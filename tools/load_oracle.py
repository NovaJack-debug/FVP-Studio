"""Feed elapsed times and raw buttons into the pinned Load loops.

No frame, input, audio advancement or transition code is replaced. The
renderer and the silent sound bank use their usual synthetic device sinks.
"""
from unicorn import UC_HOOK_CODE
from oracle import EAX, EBX, ECX, EIP, ESI, ESP, ENGINE, MANAGER, require

BEGIN = (0x43EF28, 0x43F456)
END = (0x43EF8E, 0x43F4B9)
MIX = (0x43EF89, 0x43F4B4)
STOP = (0x43EEFE, 0x43EFBF)
DRAW = (0x43EF62, 0x43F48C)
TIMER = ENGINE + 0x101058


class LoadProbe:
    def __init__(self, r, samples):
        require(r.image.import_name(0x45D2EC) == "timeGetTime", "load time source")
        self.r, self.samples = r, samples
        self.clock = 0xFFFFFFC0  # exercise low DWORD wrap in the original SUB
        self.records = []
        self.stops = [0, 0]
        self.phase = None
        self.index = 0
        self.step = None
        r.regs([(ESI, ENGINE), (EAX, 2), (EBX, 0)])
        r.run(0x43D5C5, 0x43D635, 80)  # load tile from the native display initializer
        r.pack(ENGINE + 0x101014, "<I", 0)  # initial scene already visible
        require(r.word(TIMER-4) == 0xFF000000, "load color")
        for pc in BEGIN + END + MIX + STOP + DRAW:
            r.cpu.hook_add(UC_HOOK_CODE, self.observe, begin=pc, end=pc)

    def start(self, phase):
        require(self.phase == (None if phase == 0 else 0), "load phase order")
        if phase:
            require(self.index == len(self.samples[0]) and self.stops == [256,256],
                    "unfinished load fade-out")
        else:
            self.stops = [0, 0]
        self.phase, self.index = phase, 0

    def observe(self, cpu, pc, size, _):
        r, step, phase = self.r, self.index, self.phase
        sp = cpu.reg_read(ESP)
        if pc in STOP:
            k = STOP.index(pc)
            bank = r.word(MANAGER + 0x6A7E34)
            channel = r.word(bank + 4 + 4*self.stops[k])
            require(phase == 0 and self.stops[k] < 256 and cpu.reg_read(ECX) == r.word(channel+4)
                    and r.read(channel+17, "<B") == (0,) and r.word(sp) == (0 if k else 600),
                    "channel stop during load")
            self.stops[k] += 1
            return
        samples = self.samples[phase]
        require(step < len(samples), "missing frame sample during load")
        if pc == BEGIN[phase]:
            raw = (r.word(MANAGER+0x428) & ~2) | (2 if samples[step] < 0 else 0)
            r.pack(MANAGER+0x428, "<I", raw)
            self.offset = len(r.calls)
        elif pc == DRAW[phase]:
            normal, self.step = r.read(sp, "<ii")
            require(normal == 0 and self.step == samples[step], "load elapsed time or skip")
            return
        elif pc == MIX[phase]:
            state, duration, elapsed = r.read(TIMER, "<3i")
            require(duration == 600 and r.word(sp) == r.word(MANAGER+0x6A7E6C), "load mixer delta")
            alpha = r.read(ENGINE+0x101027, "<B")[0] if state else -1
            self.records.append([self.offset, self.step, state, elapsed, alpha, r.word(sp)])
            return
        elif pc == END[phase]:
            self.index += 1
            if self.index < len(samples):
                self.clock = (self.clock + max(0, samples[self.index])) & 0xFFFFFFFF
        else:
            raise ValueError("unexpected load phase")
        r.regs([(EIP, pc+size), (EAX, self.clock)])

    def finish(self):
        if self.phase is None:
            return []
        require(self.phase == 1 and self.index == len(self.samples[1])
                and self.r.word(TIMER) == 0, "unfinished load fade-in")
        self.phase = None
        rows, self.records = self.records, []
        return rows
