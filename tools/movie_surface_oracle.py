"""Pinned sample-to-texture routines, with a memory-only RGB24 sample."""
from unicorn import UC_HOOK_CODE
from oracle import EAX, EIP, ESP, VIDEO, RW, require
from movie_oracle import RENDERER

SCRATCH = 0x6A00000
FORMAT = SCRATCH+0x100
SAMPLE = SCRATCH+0x200
INPUT = SCRATCH+0x1000
OUTPUT = SCRATCH+0x110000


class MovieSurface:
    def __init__(self, r, device, table, objects, size, caps=0, ready=True, upload=False):
        self.r, self.device, self.table, self.objects = r, device, table, objects
        self.width, self.height = size
        self.ready, self.caps, self.upload = ready, caps, upload
        self.texture, self.generation = 0, 0
        self.source, self.output = INPUT, OUTPUT
        self.source_limit, self.output_limit = 0x100000, 0x2f0000
        self.scripted = hasattr(r, "movie")
        require(0 < self.width <= 4096 and 0 < abs(self.height) <= 4096, "movie dimensions")
        self.pitch = self.width*4+12
        self.stride = (self.width*3+3) & ~3
        self.media = r.word(VIDEO+0x2D4)
        if not self.scripted:
            r.cpu.mem_map(RENDERER, 0x1000, RW)
            r.pack(self.media+0x1C, "<I", RENDERER)
            r.pack(self.media+0x24, "<B", ready)
        r.cpu.mem_map(SCRATCH, 0x400000, RW)
        r.pack(SCRATCH+0x44, "<I", FORMAT)
        r.pack(FORMAT+0x34, "<ii", self.width, self.height)
        r.pack(SAMPLE, "<I", table)
        if upload:
            n = self.stride*abs(self.height)
            require(n <= 0x100000, "movie sample verification budget")
            self.input = bytes((i*37+11) & 255 for i in range(n))
            r.cpu.mem_write(INPUT, self.input)
        for site in (0x421F94, 0x421CD2, 0x421CE3, 0x421D26, 0x421DBF, 0x42A8BB, 0x42C831):
            r.cpu.hook_add(UC_HOOK_CODE, self.external, begin=site, end=site)

    def reserve_uhd(self):
        # Large generated strips live outside the original small scratch area
        # and the window, slot, graph, text and callback stacks.
        if self.source != INPUT:
            return
        self.source, self.output = 0x20000000, 0x22000000
        self.source_limit, self.output_limit = 3840*2160*3, (3840*4+12)*2160
        for pos, length in ((self.source, self.source_limit), (self.output, self.output_limit)):
            self.r.cpu.mem_map(pos, (length+4095)&~4095, RW)

    def prepare(self, synthetic_arrival=True):
        r = self.r
        if not r.word(self.media+0x1C):
            self.generation = 0
            return
        generation = r.movie.starts if self.scripted else 1
        if self.generation != generation:
            self.generation = generation
            r.pack(RENDERER+0x160, "<I", self.device)
            require(r.invoke(0x421F50, RENDERER, SCRATCH) == 0, "movie texture setup")
            require(r.word(RENDERER+0x190) == self.stride and self.texture, "RGB24 stride")
            r.pack(VIDEO+0x2D8, "<I", self.texture)
        if self.upload:
            limit = 9000000 if self.source == INPUT else None
            require(r.invoke(0x421C90, RENDERER, SAMPLE, limit=limit) == 0, "movie frame upload")
            require(r.read(RENDERER+0x19C, "<B")[0] == 1, "movie sample flag")
        if self.scripted:
            r.movie.supply_event(synthetic_arrival)

    def external(self, cpu, pc, size, _):
        r = self.r
        sp = cpu.reg_read(ESP)
        a,b,c = r.read(sp, "<3I")
        drop, result = 1, 1
        if pc == 0x421F94:
            require(not b and c == 0x130, "D3DCAPS9 initialization")
            cpu.mem_write(a, bytes(c))
            drop, result = 0, a
        elif pc == 0x421CE3:
            require(a == SAMPLE, "IMediaSample pointer")
            r.pack(b, "<I", self.source)
            drop, result = 2, 0
        elif pc in (0x421CD2, 0x42A8BB):
            require(b == 3000, "movie upload wait")
            drop, result = 2, 0
        r.regs([(EAX, result), (ESP, sp+4*drop), (EIP, pc+size)])

    def com(self, method, sp):
        r = self.r
        sender,a,b,c,d,e,f,g,h = r.read(sp+4, "<9I")
        if sender == self.device and method == 0x1C:
            r.pack(a+0x3C, "<I", self.caps)
            return r.ret(2)
        if sender == self.device and method == 0x5C:
            require((c,d,e,f,g,h) == (1,0,22,1,RENDERER+0x164,0), "movie CreateTexture")
            r.count += 1
            self.texture = self.objects+r.count*16
            r.pack(self.texture, "<II", self.table, self.table)
            r.pack(g, "<I", self.texture)
            r.event("movie_texture", r.count, a, b, e, f)
            return r.ret(9)
        require(sender == self.texture and self.upload and a == 0, "movie level zero")
        length = self.pitch*abs(self.height)
        require(length <= self.output_limit, "test pitch bound")
        if method == 0x4C:
            require(d == 0 and r.read(c, "<4i") == (0,0,self.width,abs(self.height)),
                    "movie lock bounds")
            r.cpu.mem_write(self.output, b"\xcc"*length)
            r.pack(b, "<II", self.pitch, self.output)
            return r.ret(5)
        require(method == 0x50, "movie unlock")
        data = r.cpu.mem_read(self.output, length)
        for y in range(abs(self.height)):
            row = data[y*self.pitch:(y+1)*self.pitch]
            src = self.input[y*self.stride:y*self.stride+3*self.width]
            require(row[-12:] == b"\xcc"*12 and all(v==255 for v in row[3:-12:4])
                    and all(row[k:-12:4] == src[k::3] for k in range(3)), "movie row copy")
        total = sum(i*b for i,b in enumerate(data,1)) & 0xffffffff
        r.event("movie_pixels", (self.texture-self.objects)//16, self.width, abs(self.height), self.stride, total)
        return r.ret(2)
