"""Input, CRT and timer fixtures for the pinned, isolated 32-bit test CPU.

No live cursor, keyboard, OS messages or host formatting API are invoked.
"""
from unicorn import UC_HOOK_CODE
from oracle import (EAX, EBX, ECX, EDI, EIP, ESI, ESP, ENGINE, MANAGER, STACK, FONTS, require)

TIMERS = ENGINE + 0x6A65FC
CRT = FONTS + 0x3000
# DrawLayers executes 0x41A550 as a no-op. Do not reuse that translated
# block as the emulation stop on the second or any subsequent input poll.
RETURN = 0x41A560
TRACKS = ((0x651E04, 0x422960, 0x1A04), (0x65380C, 0x422B30, 0x8244),
          (0x65BA54, 0x423170, 0x1E004), (0x679A5C, 0x4235A0, 0x3404),
          (0x67CE64, 0x423BA0, 0x3C04), (0x680A6C, 0x4235A0, 0x3404))


class Controls:
    def __init__(self, r, motion=False):
        self.r = r
        self.move = (0, 0)
        self.moves = 0
        self.point = (0, 0)
        self.delta = 0
        r.pack(CRT + 0x14, "<I", 1)
        self.invoke(0x436F10, TIMERS)
        self.motion = motion
        if motion:
            for offset, reset, _ in TRACKS:
                self.invoke(reset, ENGINE + offset)
        # Pinned call sites. ClientToScreen/ScreenToClient are identity maps
        # because fixture coordinates already use a client origin of (0,0).
        sites = {0x4416F5: 1, 0x4415AF: 2, 0x4417F3: 2, 0x441803: 2, 0x441832: 3,
                 0x441842: 1, 0x441883: 3, 0x441893: 1, 0x44240C: 2, 0x442451: 1,
                 0x4483DA: 0, 0x43764B: 0, 0x44249C: 0, 0x442519: 2, 0x44255C: 1,
                 0x442351: 2, 0x4423EC: 1}

        def external(cpu, pc, size, _):
            sp = cpu.reg_read(ESP)
            result = 1
            if pc == 0x4416F5:
                r.pack(r.word(sp), "<ii", *self.point)
            elif pc == 0x44249C:
                dst, byte, count = r.read(sp, "<3I")
                require((dst, byte, count) == (MANAGER+0x120, 0xFFFFFFFF, 256), "keyboard mapping")
                cpu.mem_write(dst, b"\xff" * count)
                result = dst
            elif pc == 0x441803:
                self.move = r.read(sp, "<ii")
                self.moves += 1
            elif pc == 0x4483DA:
                result = CRT  # the actual state transition is still x86
            elif pc == 0x43764B:
                dst, fmt, value = r.read(sp, "<IIi")
                spec = r.cstring(fmt)
                require(dst == 0x481374 and spec in (b"%d", *(b"%%0%02dd" % w for w in range(1, 11))),
                        "unexpected integer format")
                formatted = spec % value
                result = len(formatted)
                cpu.mem_write(dst, formatted + b"\0")
            r.regs([(ESP, sp + sites[pc] * 4), (EAX, result), (EIP, pc + size)])

        for pc in sites:
            r.cpu.hook_add(UC_HOOK_CODE, external, begin=pc, end=pc)
        self.invoke(0x442490, MANAGER + 0x120)

    def invoke(self, pc, this, *args):
        r = self.r
        r.pack(STACK, "<I" + "I" * len(args), RETURN, *args)
        r.regs([(ESP, STACK), (ECX, this)])
        r.run(pc, RETURN, 100000)
        require(r.cpu.reg_read(ESP) == STACK + 4 * (1 + len(args)), "reference call stack")

    def tick(self, data):
        # Finish the yielding frame with the input it already saw. Poll the
        # next input only afterwards, immediately before resuming the script.
        self.advance(data[0])
        self.poll(data)
        if hasattr(self.r, "sound"):
            self.r.sound.advance(data[0])

    def advance(self, ticks):
        r = self.r
        r.pack(MANAGER + 0x6A7E6C, "<I", ticks)
        r.regs([(ESP, STACK), (ESI, ENGINE), (EBX, 0)])
        r.run(0x43F699 if hasattr(r, "text") else 0x43F6B9, 0x43F781 if self.motion else 0x43F6EF, 4000000)
        self.delta = r.cpu.reg_read(EDI)
        require(r.cpu.reg_read(ESP) == STACK, "time update stack")
        if hasattr(r, "movie"):
            r.movie.advance()
        if r.word(ENGINE + 0x101010):
            # Only the branch updating time, stopping before a GPU command.
            overlay = r.read(ENGINE + 0x651D68, "<B")[0]
            r.pack(STACK + 4, "<I", 0 if overlay else self.delta)
            r.regs([(ESP, STACK), (ECX, ENGINE)])
            r.run(0x436FC0, 0x436FF6)

    def poll(self, data):
        r = self.r
        ticks, raw, repeat, wheel, x, y, w, h, pointer_over, count, *events = data
        require(len(events) == count * 3, "event record length")
        r.pack(MANAGER + 0x6A7E6C, "<I", ticks)
        self.point = (x, y)
        r.pack(MANAGER + 0x68, "<ii", w, h)
        r.pack(MANAGER + 0x84, "<B", pointer_over)
        r.pack(MANAGER + 0x428, "<I", raw)
        r.pack(MANAGER + 0x448, "<I", repeat)
        r.pack(MANAGER + 0x454, "<i", wheel)
        buttons = {"LeftDown": (4, 0x442E10), "LeftUp": (4, 0x442460),
                   "RightDown": (5, 0x442E10), "RightUp": (5, 0x442460)}
        for i in range(0, len(events), 3):
            code, a, b = events[i:i + 3]
            if code in ("KeyDown", "KeyUp"):
                self.invoke(0x442D60 if code == "KeyDown" else 0x441610, MANAGER + 0x120, a, b)
            elif code in buttons:
                key, pc = buttons[code]
                self.invoke(pc, MANAGER + 0x120, key, a & 0xFFFFFFFF, b & 0xFFFFFFFF)
            else:
                tail, head = r.read(MANAGER + 0x424, "<BB")
                r.pack(MANAGER + 0x220 + 8 * tail, "<B3xhh", code, a, b)
                tail = (tail + 1) & 63
                require(tail != head, "test queue full")
                r.pack(MANAGER + 0x424, "<B", tail)
        self.invoke(0x441680, MANAGER + 0x120)

    def effect(self, name, index):
        r = self.r
        if name.startswith("Snow") and index in (0, 1):
            base = ENGINE + 0x683F1C + 0x5048 * index
            fields = [*r.read(base + 0x5000, "<B3x17i"), r.word(CRT + 0x14)]
            n = fields[10]
            require(0 <= n <= 1024, "flake count")
            order = [(r.word(base + 0x4000 + 4*i) - base) // 16 for i in range(n)]
            require(sorted(order) == list(range(n)), "flake order")
            return [fields] + [[*r.read(base + 16*i, "<4I"), order[i]] for i in range(n)]
        paused = r.read(TIMERS + 192, "<B")[0]
        if name.startswith("Motion") and 0 <= index < 4096:
            p = ENGINE + 0x61DD64 + 52 * index
            return [r.read(p + 6, "<B")[0], r.read(p + 9, "<B")[0],
                    *r.read(p + 20, "<hh"), r.read(p + 7, "<B")[0],
                    *r.read(p + 36, "<3h"), r.read(p + 18, "<h")[0], r.read(p + 12, "<h")[0],
                    *(r.read(ENGINE + offset + used, "<h")[0] for offset, _, used in TRACKS)]
        if name.startswith("V3DMotion"):
            return [*r.read(ENGINE + 0x6A65F0, "<3i"), *r.read(ENGINE + 0x683F04, "<3B13xii")]
        if name == "TimerSuspend":
            return [paused]
        if name in ("TimerSet", "TimerGet") and 0 <= index < 16:
            return [*r.read(TIMERS + 12 * index, "<B3xii"), paused]
        if name.startswith("Input"):
            return [*r.read(MANAGER + 0x428, "<II"), *r.read(MANAGER + 0x43C, "<4IBxhh2xi"),
                    *r.read(MANAGER + 0x424, "<BB")]
        if name.startswith("Cursor"):
            return [r.word(MANAGER + 0x88), r.read(MANAGER + 0x85, "<B")[0], self.moves, *self.move]
        if name == "Rand":
            return [r.word(CRT + 0x14)]
        return []
