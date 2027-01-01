"""One original mixer, distinct memory rings and parked x86 workers.

Only the generated inputs listed in the fixture can enter the decoder. The
main thread and the workers share one guest memory space. Host thread
scheduling, system sound and media devices are deliberately absent.
"""
import struct

from layout import require
from oracle import ECX, ESP, RW, UC_HOOK_CODE
from sound_oracle import SoundProbe
from stream_oracle import ARENA, CHUNK, RING, TOP, SilentStream
from silence import build


class VoicePort(SilentStream):
    run_limit = None

    def __init__(self, bank, slot, voice, index, allowed):
        self.bank, self.r = bank, bank.r
        self.voice, self.source, self.slot = voice, voice+0x38, slot
        self.buffers, self.current = bank.buffers, bank.voices[voice]
        self.ring = RING + index*0x100000
        self.worker_stack = TOP - (index+1)*0x30000
        self.event_id, self.thread_id = 0x7000+index, 0x8000+index
        self.r.pack(voice+0x350, "<I", self.event_id)
        self.cursor, self.reply = (0, 0), "ok"
        self.parked, self.stopping = None, False
        self.events = []
        self.decoded = self.filled = 0
        self.allowed = tuple(build(*spec) for spec in allowed)
        require(self.allowed and all(len(x) <= 0x10000 for x in self.allowed), "bounded synthetic inputs")
        self.raw = b""

    def unlocked(self, raw):
        require(len(raw) == CHUNK and len(self.bank.pcm)+8+CHUNK <= 64 << 20, "voice capture limit")
        self.bank.pcm.extend(struct.pack("<II", self.bank.frame, self.slot))
        self.bank.pcm.extend(raw)

    def snapshot(self):
        r, v = self.r, self.voice
        if r.word(v+0x1c) != 2:
            return None
        audio = self.buffers[self.current]
        handle = r.word(v+0x34c)
        require(handle in (0, self.thread_id) and bool(handle) == (self.parked is not None),
                "voice handle vs worker")
        return [self.slot, r.word(v+0x90), *r.read(v+0x358, "<IIBxxxII"), int(bool(handle)),
                audio[0], audio[3], audio[4], audio[1], *r.read(v+0x340, "<II")]


class SharedBank(SilentStream):
    run_limit = None

    def __init__(self, r, image, sources):
        require(1 <= len(sources) <= 4, "expected one to four voices")
        self.active = None
        self.frame, self.pcm = 0, bytearray()
        self.next, self.live = ARENA, {}
        r.cpu.mem_map(TOP-0x100000, 0x110000, RW)
        r.cpu.mem_map(ARENA, 0x1000000, RW)
        r.cpu.mem_map(RING, len(sources)*0x100000, RW)
        SoundProbe.__init__(self, r)
        self.ports = {slot: VoicePort(self, slot, list(self.voices)[slot], i, sources[slot])
                      for i, slot in enumerate(sorted(sources))}
        self.by_voice = {p.voice: p for p in self.ports.values()}
        self.install_probes(image)
        for pc in (0x436270, 0x436540, 0x4366F0):
            r.cpu.hook_add(UC_HOOK_CODE, self.select, begin=pc, end=pc)

    def select(self, cpu, pc, size, _):
        self.active = self.by_voice.get(cpu.reg_read(ECX))
        if self.active:
            self.current = self.active.current

    def external(self, cpu, pc, size, data):
        if pc == 0x436680:
            self.select(cpu, pc, size, data)
        if pc == 0x43663A:
            addr, length = self.r.read(cpu.reg_read(ESP), "<II")
            require(self.active is not None and length <= 0x10000, "unregistered Ogg source")
            raw = bytes(cpu.mem_read(addr, length))
            require(raw in self.active.allowed, "unrecognized Ogg fixture")
            self.active.raw = raw
        if self.active and pc == 0x43671B:
            # DirectSound SetCurrentPosition(0). Keep the test write lead at zero
            # on every start, including a re-open after the worker had advanced.
            self.active.cursor, self.active.reply = (0, 0), "ok"
        if self.active and pc in (0x43663A, 0x43671B, 0x436294):
            return self.active.external(cpu, pc, size, data)
        if self.active and pc == 0x435C68:
            ptr = self.r.word(cpu.reg_read(ESP)+4)
            if self.r.word(ptr+4) == 0x580A0:
                return self.active.external(cpu, pc, size, data)
        SoundProbe.external(self, cpu, pc, size, data)

    def stream(self, cpu, pc, size, ctx):
        require(self.active is not None, "stream without voice")
        self.active.stream(cpu, pc, size, ctx)

    def dispatch(self, events=()):
        require(len(events)%5 == 0, "incomplete voice event")
        for port in self.ports.values():
            if port.stopping or port.parked is None and self.r.word(port.voice+0x34c):
                self.active = port
                port.dispatch()
        for i in range(0, len(events), 5):
            self.active = self.ports[events[i+1]]
            self.active.dispatch(events[i:i+5])
        self.active = None

    def snapshot(self):
        return [row for p in self.ports.values() if (row := p.snapshot()) is not None]
