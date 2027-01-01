"""Run a fixed native Vorbis voice with deterministic DirectSound cursors.

The test builds the only accepted source in memory. No external Ogg, playback
device, host sound, OS wait or background thread is used. The pinned image
executes its own opening, comment parsing, decoding, seeking and refill code.
"""
from oracle import (EAX, ECX, EIP, ESP, UC_HOOK_CODE, RW, Reference, require)
from sound_oracle import SoundProbe, DEVICE, RETURN
from silence import blank

SOURCE, RING, TOP, ARENA = 0x8800000, 0x8900000, 0x8F00000, 0x9000000
CHUNK, CAPACITY = 176400, 705600
THREAD_ID = 456
LOCK_LOST = 0x88780096
MALLOC = (0x4470EB, 0x4492CD, 0x447C05)
FREE = (0x448371, 0x4471D2, 0x4491F0)
COPY = (0x447800, 0x448470)
ZERO = (0x4358FC, 0x435918, 0x43595E, 0x4359A3, 0x4359BF)
OBSERVE = (0x4354C0, 0x435510, 0x41A530, 0x435560, 0x4355B0, 0x435650, 0x4357F0,
           0x4358C0, 0x435990, 0x4359D0, 0x435FF0, 0x436060, 0x407EB0, 0x407B40,
           0x4082D0, 0x407ED0, 0x407F00, 0x406DA0, 0x406F10)


class SilentStream(SoundProbe):
    ring, worker_stack = RING, TOP-0x40000
    event_id, thread_id = 123, THREAD_ID
    source_bytes = staticmethod(blank)
    run_limit = 120000000

    def unlocked(self, raw):
        require(not any(raw), "non-silent unlock")

    def __init__(self, image, samples, rate, channels, comments, loop, host=None, slot=0):
        r = Reference(image) if host is None else host
        raw = self.source_bytes(samples, rate, channels, comments)
        require(len(raw) < 0x10000, "synthetic source size")
        self.nonzero = 0
        r.cpu.mem_map(TOP-0x100000, 0x110000, RW)
        r.cpu.mem_map(ARENA, 0x1000000, RW)
        r.cpu.mem_map(SOURCE, 0x200000, RW)
        r.cpu.mem_write(SOURCE, raw)
        self.next, self.live = ARENA, {}
        self.events = []
        self.cursor, self.reply = (0, 0), "ok"
        self.raw, self.started = raw, False
        self.slot, self.parked, self.stopping = slot, None, False
        self.decoded = self.filled = 0
        super().__init__(r)
        self.voice = list(self.voices)[slot]
        self.source = self.voice+0x38
        self.install_probes(image)
        if host is None:
            self.invoke(0x436680, SOURCE, len(raw), int(loop))
            require(r.word(self.voice+0x1C) == 2 and r.read(self.source, "<B")[0] == 1, "Ogg open")

    def install_probes(self, image):
        r = self.r
        self.counts = {}
        for pc in OBSERVE:
            r.cpu.hook_add(UC_HOOK_CODE, self.observe, begin=pc, end=pc)
        for pc in MALLOC + FREE + COPY + (0x449397, 0x449462, 0x449419, 0x447B70, 0x4488AC):
            r.cpu.hook_add(UC_HOOK_CODE, self.crt, begin=pc, end=pc)
        for pc in ZERO + (0x4358E2, 0x435944, 0x4359EA, 0x435A5E, 0x435AE7, 0x435B41,
                          0x43678C, 0x43679F, 0x436062, 0x436069, 0x436028,
                          0x4362AC, 0x4362BE, 0x4362E1, 0x436570, 0x436582, 0x4365A4, 0x407B40):
            r.cpu.hook_add(UC_HOOK_CODE, self.stream, begin=pc, end=pc)
        require(image.import_name(0x45D060) == "WaitForSingleObject", "worker wait")

    def observe(self, cpu, pc, size, _):
        self.counts[pc] = self.counts.get(pc, 0)+1

    def allocate(self, count):
        pos = self.next
        self.next += max((count+15) & ~15, 16)
        require(self.next <= ARENA+0x1000000, "Vorbis test heap")
        self.live[pos] = count
        return pos

    def crt(self, cpu, pc, size, _):
        r = self.r
        sp = cpu.reg_read(ESP)
        ret, a, b, c = r.read(sp, "<4I")
        if pc in MALLOC:
            result = self.allocate(a)
        elif pc == 0x449397:
            result = self.allocate(a*b)  # calloc, fresh guest pages
        elif pc in FREE:
            if a:
                self.live.pop(a)
            result = 0
        elif pc == 0x449462:
            result = self.allocate(b)
            if a:
                n = min(self.live.pop(a), b)
                if n:
                    cpu.mem_write(result, bytes(cpu.mem_read(a, n)))
        elif pc == 0x449419:
            result = TOP+0x1000  # errno
        elif pc == 0x4488AC:
            value = r.cstring(a)
            require(value.isdigit(), "decimal synthetic tag")
            result = int(value)
        else:
            require(c <= 0x100000, "unexpected CRT transfer")
            if c:
                cpu.mem_write(a, bytes(cpu.mem_read(b, c)) if pc in COPY else bytes([b & 255])*c)
            result = a
        r.regs([(ESP, sp+4), (EIP, ret), (EAX, result)])

    def invoke(self, pc, *args):
        r = self.r
        r.pack(TOP, "<II", RETURN, 0)
        if args:
            r.pack(TOP+4, "<"+"I"*len(args), *args)
        r.regs([(ESP, TOP), (ECX, self.voice)])
        r.run(pc, RETURN, self.run_limit)
        require(r.cpu.reg_read(ESP) == TOP+4+4*len(args), "voice stack depth")

    def external(self, cpu, pc, size, data):
        r = self.r
        sp = cpu.reg_read(ESP)
        if pc == 0x43663A:
            data, count = r.read(sp, "<II")
            require(cpu.reg_read(ECX) == self.source and count == len(self.raw)
                    and bytes(cpu.mem_read(data, count)) == self.raw, "unexpected stream source")
            return
        if pc == 0x435C68:
            a, b, c, d = r.read(sp, "<4I")
            length, flags, count, reserved, fmt = r.read(b, "<5I")
            form, channels, rate, speed, align, bits = r.read(fmt, "<HHIIHH")
            require((a, length, flags, count, reserved, d) == (DEVICE, 36, 0x580A0, CAPACITY, 0, 0)
                    and (form, align, bits, speed) == (1, channels*2, 16, channels*2*rate),
                    "streaming DirectSound buffer")
            self.buffers[self.current] = [0, 0, count, rate, channels, bits]
            self.events.append(["format", rate, channels, bits, count, flags])
            r.pack(c, "<I", self.current)
            r.regs([(ESP, sp+16), (EIP, pc+size), (EAX, 0)])
            return
        if pc == 0x43671B:
            self.events.append(["rewind"])
        if pc == 0x436294:
            self.events.append(["stop"])
        super().external(cpu, pc, size, data)

    def stream(self, cpu, pc, size, _):
        r = self.r
        sp = cpu.reg_read(ESP)
        a, b, c, d = r.read(sp, "<4I")
        result, drop = 0, 0
        if pc == 0x407B40:
            require(b == self.source+8 and not d, "unexpected PCM seek")
            self.events.append(["seek", c])
            return
        if pc in (0x4358E2, 0x435944):
            actual = cpu.reg_read(EAX)
            require(actual <= CHUNK, "decoded byte count")
            self.decoded += actual
            self.events.append(["read", actual])
            return
        if pc in ZERO:
            require(self.ring <= a <= a+c <= self.ring+CAPACITY and b == 0, "silence padding")
            self.events.append(["zero", a-self.ring, c])
            return
        if pc == 0x4359EA:
            require(a == self.current, "position receiver")
            r.pack(b, "<I", self.cursor[0])
            r.pack(c, "<I", self.cursor[1])
            self.events.append(["cursor", *self.cursor])
            drop = 3
        elif pc == 0x435A5E:
            na, p2, nb, flags = r.read(sp+16, "<4I")
            require(a == self.current and b < CAPACITY and c == CHUNK and not flags, "stream lock")
            first = min(c, CAPACITY-b)
            result = LOCK_LOST if self.reply == "lost" else 0
            self.events.append(["lock", b, c, result])
            if not result:
                r.pack(d, "<I", self.ring+b)
                r.pack(na, "<I", first)
                r.pack(p2, "<I", self.ring if first < c else 0)
                r.pack(nb, "<I", c-first)
                cpu.mem_write(self.ring+b, b"\xcc"*first)
                if c > first:
                    cpu.mem_write(self.ring, b"\xcc"*(c-first))
            drop = 8
        elif pc == 0x435AE7:
            n = r.word(sp+16)
            require(a == self.current and c+n == CHUNK and self.ring <= b < b+c <= self.ring+CAPACITY
                    and (not n or (d == self.ring and b+c == self.ring+CAPACITY)), "invalid unlock")
            self.unlocked(bytes(cpu.mem_read(b,c)) + (bytes(cpu.mem_read(d,n)) if n else b""))
            self.filled += c+n
            self.events.append(["unlock", c, n])
            drop = 5
        elif pc == 0x43678C:
            require((a,b,c,d) == (self.current,0,0,1), "physical loop flag")
            self.buffers[a][0] = 3
            self.events.append(["play", d])
            drop = 4
        elif pc == 0x43679F:
            require((a,b,c,d) == (0,0,0x436060,self.voice), "worker entry")
            result, drop = self.thread_id, 6
            self.events.append(["worker"])
        elif pc == 0x436062:
            result = self.thread_id
        elif pc == 0x436069:
            require((a,b) == (self.thread_id,1), "worker priority")
            drop, result = 2, 1
        elif pc == 0x436028:
            result, drop = (LOCK_LOST if self.reply == "busy" else 0), 1
            self.events.append(["restore", result])
        elif pc == 0x435B41:
            self.buffers[a][0] = 0
            self.events.append(["stop"])
            drop = 1
        elif pc in (0x4362AC, 0x436570):
            require(a == self.event_id, "stop event")
            self.stopping = True
            result, drop = 1, 1
            self.events.append(["signal"])
        elif pc in (0x4362BE, 0x436582):
            require((a,b) == (self.thread_id,5000), "join worker")
            self.events.append(["join", b])
            drop = 2
        else:
            require(pc in (0x4362E1, 0x4365A4) and a == self.thread_id, "close thread handle")
            self.events.append(["close"])
            result, drop = 1, 1
        r.regs([(ESP, sp+drop*4), (EIP, pc+size), (EAX, result)])

    def worker(self, signal):
        # Keep the worker parked at its wait across ticks. A reply only
        # advances the original code to its next wait or to ExitThread(0).
        r = self.r
        sp = r.cpu.reg_read(ESP)
        require(r.read(sp, "<II") == (self.event_id, 10), "wait event and timeout")
        r.regs([(ESP, sp+8), (EAX, 0 if signal else 0x102)])
        if signal:
            r.run(0x43600B, 0x436049)
            require(r.word(r.cpu.reg_read(ESP)) == 0, "exit code")
        else:
            self.events.append(["wait", 10])
            r.run(0x43600B, 0x436009, self.run_limit)

    def dispatch(self, events=()):
        # Switch guest register sets only at the boundary of a scheduler
        # sweep. The worker has its own stack and no host thread exists.
        cpu = self.r.cpu
        main = cpu.context_save()
        try:
            if self.stopping:
                if self.parked is not None:
                    cpu.context_restore(self.parked)
                    self.worker(True)
                self.stopping, self.parked = False, None
            if self.r.word(self.voice+0x34C):
                if self.parked is None:
                    stack = self.worker_stack
                    self.r.pack(stack, "<II", RETURN, self.voice)
                    self.r.regs([(ESP, stack)])
                    self.r.run(0x436060, 0x436009)
                else:
                    cpu.context_restore(self.parked)
                require(len(events) % 5 == 0, "incomplete voice event")
                for i in range(0, len(events), 5):
                    cmd, slot, p, w, self.reply = events[i:i+5]
                    require(cmd == "Voice" and slot == self.slot and self.reply in ("ok", "busy", "lost")
                            and 0 <= p < CAPACITY and 0 <= w < CAPACITY, "unexpected voice event")
                    self.cursor = p, w
                    self.worker(False)
                self.parked = cpu.context_save()
            else:
                require(not events and self.parked is None, "worker not running")
        finally:
            cpu.context_restore(main)

    def step(self, row):
        r, v = self.r, self.voice
        cmd, *args = row
        if cmd == "stop":
            self.invoke(0x436270, 0)
            self.dispatch()
        else:
            play, write, self.reply = args
            require(0 <= play < CAPACITY and 0 <= write < CAPACITY, "cursor range")
            self.cursor = play, write
            if cmd == "start":
                require(not self.started, "already started")
                self.invoke(0x4366F0, 0)
                self.dispatch()
                self.started = True
            else:
                require(cmd == "tick" and self.started, "worker tick expected")
                self.dispatch(("Voice", self.slot, play, write, self.reply))
        events, self.events = self.events, []
        return dict(tags=list(r.read(v+0x340, "<II")), frame=r.word(v+0x90),
                    stream=list(r.read(v+0x358, "<IIBxxxII")), status=self.buffers[self.current][0],
                    handle=int(bool(r.word(v+0x34C))), totals=[self.decoded, self.filled],
                    nonzero=self.nonzero, calls=events)

    def release(self):
        self.invoke(0x436670)
        require(not self.live and self.r.word(self.voice+28) == 0 and not self.buffers,
                "stream heap or buffer retained")
