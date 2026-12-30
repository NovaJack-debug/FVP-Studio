"""Reference mixer with a memory-only DirectSound sink for tiny, silent PCM.

Use the real channel constructors, script handlers, RIFF parser, volume
calculation, transfer to a locked buffer and per-frame fade traversal. No
host audio, event, worker thread or decoder is reachable from the tests.
"""
from unicorn import UC_HOOK_CODE
from controls_oracle import RETURN
from oracle import EAX, ECX, EIP, ESP, STACK, MANAGER, RW, require

BANK = 0x6800000
DEVICE = BANK + 0x800
BUFFER = BANK + 0x1000
PCM = BANK + 0x8000
POOL = BANK + 0x10000
ALLOCATE = (0x441288, 0x4412C4, 0x436B5A, 0x4367B2, 0x436E6C, 0x4367D2)
STOP = (0x436294, 0x436559, 0x4365C2, 0x4363D3)
VOLUME = (0x436146, 0x43616B)


class SoundProbe:
    def __init__(self, r):
        self.r = r
        self.free = POOL
        self.voices = {}
        self.buffers = {}
        self.current = None
        r.cpu.mem_map(BANK, 0x100000, RW)
        r.pack(MANAGER + 0x6A7E34, "<I", BANK)
        r.pack(DEVICE, "<I", DEVICE + 0x100)
        for site in (ALLOCATE + STOP + VOLUME +
                     (0x436CEF, 0x43649D, 0x4364B2, 0x435C68, 0x435C7C, 0x435C88,
                      0x435D9D, 0x435DAE, 0x435DCA, 0x435DF0, 0x4365CD, 0x43671B,
                      0x436738, 0x43674A, 0x435E44, 0x436680, 0x43663A)):
            r.cpu.hook_add(UC_HOOK_CODE, self.external, begin=site, end=site)
        r.pack(STACK, "<II", RETURN, 0)
        r.regs([(ECX, BANK), (ESP, STACK)])
        r.run(0x441260, RETURN, 500000)
        self.mixer = r.word(BANK)
        require(r.cpu.reg_read(ESP) == STACK+8 and r.word(self.mixer+0x24) == 256,
                "sound channel construction")
        for i in range(256):
            slot = r.word(BANK+4+4*i)
            voice = r.word(slot+4)
            require(r.word(voice+8) == self.mixer and r.read(slot+8, "<B")[0] == 1,
                    "sound device ready")
            self.voices[voice] = BUFFER+16*i
            r.pack(BUFFER+16*i, "<I", DEVICE+0x100)
        require(len(self.voices) == 256, "distinct sound channels")

    def external(self, cpu, pc, size, _):
        r = self.r
        sp = cpu.reg_read(ESP)
        a, b, c, d = r.read(sp, "<4I")
        result, drop = 0, 0
        if pc in ALLOCATE:
            require(a in (4, 12, 0x18, 0x54, 0x380) and self.free+a <= BANK+0x100000,
                    "sound constructor allocation")
            result = self.free
            self.free += (a+15) & ~15
        elif pc == 0x436CEF:
            r.pack(cpu.reg_read(ECX)+4, "<I", DEVICE)
            result, drop = 1, 1
        elif pc in (0x43649D, 0x4364B2):
            result, drop = 123, 4 if pc == 0x43649D else 3
        elif pc == 0x436680:
            self.current = self.voices[cpu.reg_read(ECX)]
            return
        elif pc == 0x43663A:
            raise ValueError("simulator accepts silent test PCM only")
        elif pc == 0x435C68:
            length, flags, count, reserved, fmt = r.read(b, "<5I")
            require((a, length, flags, reserved, d) == (DEVICE, 36, 0x180A8, 0, 0),
                    "DirectSound buffer request")
            require(0 < count <= 4096 and self.current not in self.buffers, "wave size or reuse")
            form, channels, rate, _, align, bits = r.read(fmt, "<HHIIHH")
            require(form == 1 and channels in (1,2) and bits == 16 and align == channels*2,
                    "silent 16-bit PCM expected")
            self.buffers[self.current] = [0, 0, count, rate, channels, bits]
            r.pack(c, "<I", self.current)
            drop = 4
        elif pc == 0x435C7C:
            require(a == self.current and b == 0x45E5C0, "buffer interface")
            r.pack(c, "<I", a)
            drop = 3
        elif pc == 0x435C88:
            require(a == self.current, "intermediate release")
            result, drop = 1, 1
        elif pc == 0x435D9D:
            na, p2, nb, flags = r.read(sp+16, "<4I")
            require(a == self.current and b == flags == 0 and c == self.buffers[a][2],
                    "wave lock")
            r.pack(d, "<I", PCM)
            r.pack(na, "<I", c)
            r.pack(p2, "<I", 0)
            r.pack(nb, "<I", 0)
            cpu.mem_write(PCM, b"\xcc"*c)
            drop = 8
        elif pc in (0x435DAE, 0x435DCA):
            require(a == PCM and c == self.buffers[self.current][2], "wave copy")
            cpu.mem_write(a, bytes(cpu.mem_read(b, c)))
            result = a
        elif pc == 0x435DF0:
            require(b == PCM and c == self.buffers[a][2] and d == r.word(sp+16) == 0
                    and not any(cpu.mem_read(b, c)), "expected silent transfer")
            drop = 5
        elif pc == 0x4365CD:
            self.buffers.pop(a)
            drop = 1
        elif pc == 0x43671B:
            require(a in self.buffers and not b, "rewind sound buffer")
            drop = 2
        elif pc in (0x436738, 0x43674A):
            require(not b and not c and d == int(pc == 0x436738), "wave loop flag")
            self.buffers[a][0] = 1 + 2*d
            drop = 4
        elif pc == 0x435E44:
            r.pack(b, "<I", self.buffers[a][0])
            drop = 2
        elif pc in STOP:
            self.buffers[a][0] = 0
            drop = 1
        else:
            require(pc in VOLUME, "unknown sound call")
            self.buffers[a][1] = r.read(sp+4, "<i")[0]
            drop = 2
        r.regs([(EIP, pc+size), (ESP, sp+4*drop), (EAX, result)])

    def advance(self, ticks):
        self.r.controls.invoke(0x441350, BANK, ticks)

    def effect(self, name, index):
        r = self.r
        if name in ("SoundMasterVol", "SoundTypeVol"):
            return [*r.read(self.mixer+0x28, "<11I"), len(self.buffers),
                    sum(v[1] for v in self.buffers.values())]
        audio = name.startswith("Audio")
        if not 0 <= index < (4 if audio else 256):
            return []
        n = index+36 if audio else index
        slot = r.word(BANK+4+4*n)
        voice = r.word(slot+4)
        path = r.cstring(r.word(slot+12)) if r.read(slot+16, "<B")[0] else b""
        status = self.buffers.get(self.voices[voice], [0]*6)
        return [n, *r.read(slot+16, "<7B"), sum(i*c for i,c in enumerate(path, 1)),
                *r.read(voice+16, "<IIB3x7I"), *status]
