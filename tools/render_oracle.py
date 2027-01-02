"""Offline D3D9 call recorder for the pinned x86 samples.

Synthetic interfaces live entirely in Unicorn. The only executable image bytes
are those mapped by Reference. No Windows handles, game files beyond the pinned
input, driver calls, patches or IPC. All probes use deterministic test inputs.
"""
import math
import struct

from unicorn import UC_HOOK_CODE, UC_PROT_EXEC, UC_PROT_READ
from oracle import (ADAPTER, EAX, EBX, ECX, EDI, EIP, ESI, ESP, ENGINE, FPCW, HEAP, MANAGER, RW, STACK,
                    TEXT, THREAD, VIDEO, Reference)
from layout import BASE, require

# Synthetic addresses. A common table dispatches by receiver and method offset.
DEVICE = HEAP + 0xC0000  # separate from the VM string and table scratch space
BACK = DEVICE + 0x10
MEDIA = DEVICE + 0x20
GRAPH = DEVICE + 0x100
PRIM = DEVICE + 0x800
TABLE = DEVICE + 0xC00
OBJECTS = DEVICE + 0x1000
METHODS = 0x3100000
# DrawLayers executes 0x41a550 as a no-op. A distinct return address avoids
# reusing that translated block as an emulator stop in subsequent invocations.
RETURN = 0x41A560
PARENT, CHILD = 101, 102
NVSG, MASK, PIXELS = 0x4000000, 0x5A00000, 0x6300000

# Method names are indexed by byte offset into each x86 vtable. Record the
# receiver as well as the offset, since different interfaces reuse offsets.
COM = {
    "IDirect3D9": {0x18: "GetAdapterModeCount", 0x1C: "EnumAdapterModes",
                   0x20: "GetAdapterDisplayMode", 0x40: "CreateDevice"},
    "IDirect3DDevice9": {
        0x0C: "TestCooperativeLevel", 0x1C: "GetDeviceCaps", 0x40: "Reset", 0x44: "Present",
        0x48: "GetBackBuffer",
        0x5C: "CreateTexture",
        0x78: "UpdateSurface", 0x80: "GetRenderTargetData", 0x88: "StretchRect", 0x94: "SetRenderTarget",
        0x98: "GetRenderTarget", 0xA4: "BeginScene", 0xA8: "EndScene", 0xAC: "Clear",
        0xBC: "SetViewport", 0xC0: "GetViewport", 0xE4: "SetRenderState", 0x104: "SetTexture",
        0x10C: "SetTextureStageState", 0x114: "SetSamplerState", 0x14C: "DrawPrimitiveUP",
        0x164: "SetFVF",
    },
    "IDirect3DTexture9": {8: "Release", 0x48: "GetSurfaceLevel", 0x4C: "LockRect", 0x50: "UnlockRect"},
    "IDirect3DSurface9": {8: "Release", 0x34: "LockRect", 0x38: "UnlockRect"},
}


def bits_float(x):
    return struct.unpack("<f", struct.pack("<I", x))[0]


def matrix(x, y, z, w):
    return [*x, *y, *z, *w]


def mul_row(row, m):
    return [sum(a * b for a, b in zip(row, m[i::4])) for i in range(4)]


def rounded(value):
    return struct.unpack("<f",struct.pack("<f",value))[0]


def vec2_transform(x, y, m):
    # Verified against the local 32-bit D3DX9_31 export. The intermediate
    # sum starts with x*m0 + translation, then adds the y term.
    return [rounded(rounded(x*m[i])+m[i+12])+rounded(y*m[i+4]) for i in range(4)]


class RenderReference(Reference):
    """Run the native projection, allocation, draw, reset and present routines."""

    def setup_display(self):
        super().setup_display(stub_enumeration=False)

    def setup_storage(self):
        super().setup_storage(stub_thumbnail=False)

    def __init__(self, image):
        super().__init__(image)
        self.sites = {}
        self.sweep_budget = 5000000
        self.cpu.mem_map(METHODS, 4096, UC_PROT_READ | UC_PROT_EXEC)
        self.pack(TABLE, "<120I", *(METHODS + i * 4 for i in range(120)))
        for instance in (ADAPTER, DEVICE, BACK):
            self.pack(instance, "<I", TABLE)
        self.cpu.hook_add(UC_HOOK_CODE, self.com, begin=METHODS, end=METHODS + 479)
        for thunk, name in enumerate(("Direct3DCreate9", "D3DXMatrixMultiply", "D3DXCreateTexture",
                                      "D3DXVec2Transform", "D3DXMatrixScaling",
                                      "D3DXMatrixTranslation", "D3DXMatrixRotationZ")):
            pc = 0x44672C + 6 * thunk
            iat = image.unpack(pc + 2, "<I")[0]
            require(image.import_name(iat) == name, f"unexpected renderer import {pc:#x}")
            self.cpu.hook_add(UC_HOOK_CODE, self.external, name, begin=pc, end=pc)
        # Record child geometry without creating or modifying host windows.
        for pc in (0x4418E9, 0x4418FE, 0x441916, 0x44192B,
                   0x441996, 0x4419A2, 0x4419E0, 0x441A03, 0x441A14, 0x441A31, 0x441ABC,
                   0x441AC8, 0x441AF7, 0x441B08, 0x441B23, 0x441B44):
            name = image.import_name(image.unpack(pc + 2, "<I")[0])
            self.cpu.hook_add(UC_HOOK_CODE, self.window, name, begin=pc, end=pc)
        for pc in (0x4418DA, 0x441937, 0x441946, 0x44194F, 0x441967):
            name = image.import_name(0x45D29C if pc < 0x441940 else 0x45D2AC)
            self.cpu.hook_add(UC_HOOK_CODE, self.window, name, begin=pc, end=pc)
        self.cpu.hook_add(UC_HOOK_CODE, self.sleep, begin=0x42C84D, end=0x42C84D)
        self.calls = []

    def event(self, name, *values):
        self.calls.append([name, *values])

    def ret(self, n, result=0):
        sp = self.cpu.reg_read(ESP)
        pc = self.word(sp)
        require(0x401000 <= pc < 0x45C600, "unexpected synthetic return")
        self.regs([(EIP, pc), (EAX, result), (ESP, sp + (n + 1) * 4)])

    def window(self, cpu, pc, size, name):
        n = {"GetWindowPlacement": 2, "SetWindowPlacement": 2, "InvalidateRect": 3,
             "MonitorFromWindow": 2, "GetMonitorInfoA": 2,
             "ShowWindow": 2, "SetWindowLongA": 3, "SetWindowPos": 7, "MoveWindow": 6}[name]
        sp = cpu.reg_read(ESP)
        args = self.read(sp, f"<{n}I")
        if name == "GetMonitorInfoA":
            self.pack(args[1] + 4, "<4i", 0, 0, *self.monitor)
        elif name == "MoveWindow":
            require(args[0] == CHILD and args[-1] == 0, "unexpected child window")
            self.event("window", *args[1:5])
        self.regs([(EAX, 1), (ESP, sp + n * 4), (EIP, pc + size)])

    def sleep(self, cpu, pc, size, _):
        require(self.word(cpu.reg_read(ESP)) == 4, "exclusive sleep")
        self.regs([(ESP, cpu.reg_read(ESP) + 4), (EIP, pc + size)])

    def external(self, cpu, pc, size, name):
        sp = cpu.reg_read(ESP)
        a, b, c, d = self.read(sp + 4, "<4I")
        if name == "Direct3DCreate9":
            require(a == 32, "D3D9 SDK")
            return self.ret(1, ADAPTER)
        if name == "D3DXCreateTexture":
            usage, fmt, pool, out = self.read(sp + 20, "<4I")
            require(a == DEVICE and d == 1 and fmt == 21, "texture arguments")
            self.count += 1
            tex = OBJECTS + self.count * 16
            self.pack(tex, "<II", TABLE, TABLE)  # texture and level-zero surface
            self.pack(out, "<I", tex)
            self.event("alloc", self.count, b, c, usage, pool)
            return self.ret(8)
        if name == "D3DXVec2Transform":
            self.pack(a, "<4f", *vec2_transform(*self.read(b, "<2f"),self.read(c, "<16f")))
            return self.ret(3, a)
        if name == "D3DXMatrixMultiply":
            lhs, rhs = self.read(b, "<16f"), self.read(c, "<16f")
            m = matrix(*(mul_row(lhs[i:i+4], rhs) for i in range(0, 16, 4)))
            n = 3
        elif name == "D3DXMatrixRotationZ":
            angle = bits_float(b)
            co, si = math.cos(angle), math.sin(angle)
            m = matrix((co, si, 0, 0), (-si, co, 0, 0), (0, 0, 1, 0), (0, 0, 0, 1))
            n = 2
        else:
            x, y, z = map(bits_float, (b, c, d))
            if name == "D3DXMatrixScaling":
                m = matrix((x, 0, 0, 0), (0, y, 0, 0), (0, 0, z, 0), (0, 0, 0, 1))
            else:
                require(name == "D3DXMatrixTranslation", "unexpected transform")
                m = matrix((1, 0, 0, 0), (0, 1, 0, 0), (0, 0, 1, 0), (x, y, z, 1))
            n = 4
        self.pack(a, "<16f", *m)
        self.ret(n, a)

    def resource(self, address, surface=True):
        if address == BACK and surface:
            return 0
        offset = address - OBJECTS - (4 if surface else 0)
        index, extra = divmod(offset, 16)
        require(extra == 0 and 1 <= index <= self.count, "unknown resource")
        return index

    def parameters(self, name, ptr):
        p = self.read(ptr, "<14I")
        require(p[3:8] == (1, 0, 0, 3, CHILD) and p[9:] == (0, 80, 0, 0, 0),
                f"unexpected presentation parameters {p}")
        # A thumbnail can ask for the viewport before the first scene has
        # set one. Use the newly created or successfully reset back buffer.
        if name != "reset" or not getattr(self, "hr", 0):
            self.view = (0,0,p[0],p[1],0.,1.)
        self.event(name, *p[:3], p[8])

    def observe_call(self, address, sender, offset):
        # Every observed site in this set dispatches with CALL r32.
        opcode, reg = self.image.unpack(address, "<BB")
        require(opcode == 0xFF and 0xD0 <= reg <= 0xD7, "unexpected COM dispatch")
        if sender == ADAPTER:
            interface = "IDirect3D9"
        elif sender == DEVICE:
            interface = "IDirect3DDevice9"
        else:
            surface = sender == BACK or (sender - OBJECTS) % 16 == 4
            self.resource(sender, surface)
            interface = "IDirect3DSurface9" if surface else "IDirect3DTexture9"
        method = COM[interface][offset]
        # The common cleanup helper releases both textures and surfaces.
        if address == 0x425831:
            require(method == "Release", "shared cleanup method")
            interface = "IUnknown"
        rva = address - BASE
        record = dict(rva=rva, interface=interface, method=method, offset=offset)
        require(self.sites.setdefault(rva, record) == record, "variable D3D9 method")

    def com(self, cpu, pc, size, _):
        sp = cpu.reg_read(ESP)
        sender, a, b, c, d, e, f = self.read(sp + 4, "<7I")
        method = pc - METHODS
        self.observe_call(self.word(sp) - 2, sender, method)
        if hasattr(self, "film") and (sender == self.film.texture or
                (sender == DEVICE and method in (0x1C, 0x5C))):
            return self.film.com(method, sp)
        if method == 8:
            return self.ret(1)  # Release
        if sender == ADAPTER:
            if method in (0x18, 0x1C):
                require((a, b) == (0, 22), "unexpected adapter or format")
                if method == 0x18:
                    self.queried.append(b)
                    return self.ret(3, len(self.display_modes))
                require(c < len(self.display_modes), "mode index")
                self.pack(d, "<4I", *self.display_modes[c], 60, b)
                self.visited += 1
                return self.ret(5)
            if method == 0x20:
                require(a == 0, "adapter")
                self.pack(b, "<4I", *self.monitor, 60, 22)
                return self.ret(3)
            require(method == 0x40 and (a, b, c, d) == (0, 1, CHILD, 0x24), "CreateDevice")
            self.parameters("device", e)
            # 0x24 omits D3DCREATE_FPU_PRESERVE. The 32-bit HAL probe
            # observes a 24-bit significand after the successful creation.
            cpu.reg_write(FPCW,cpu.reg_read(FPCW) & ~0x300)
            self.pack(f, "<I", DEVICE)
            return self.ret(7)
        if sender == OBJECTS + 20 and method in (0x34, 0x38):
            w, h = self.mask_size
            if method == 0x34:
                require(b == 0 and c == 0x8000, "mask lock flags")
                if getattr(self, "mounted_mask", None):
                    self.mounted_mask.lock()
                self.pack(a, "<2I", self.pitch, PIXELS)
                return self.ret(4)
            if getattr(self, "mounted_mask", None):
                self.mounted_mask.unlock()
                self.event("mask", 1, w, h)
                return self.ret(1)
            # Inspect the alpha of every active texel, accounting for pitch.
            # All RGB values of this synthetic surface start at zero.
            raw = self.cpu.mem_read(PIXELS, self.pitch * h)
            require(not any(raw[0::4]) and not any(raw[1::4]) and not any(raw[2::4]),
                    "mask changed RGB")
            alpha = b"".join(raw[y*self.pitch+3:y*self.pitch+4*w:4] for y in range(h))
            require(alpha == self.mask_bytes, "mask alpha differs")
            self.event("mask", 1, w, h)
            return self.ret(1)
        if sender != DEVICE:
            self.resource(sender, False)
            require(method == 0x48 and a == 0, "GetSurfaceLevel")
            self.pack(b, "<I", sender + 4)
            return self.ret(3)
        if method == 0x1C:
            require(a == VIDEO + 12, "caps destination")
            self.pack(a + 0x3C, "<I", 32 if self.square else 0)
            return self.ret(2)
        if method == 0x40:
            self.parameters("reset", a)
            return self.ret(2)
        if method == 0x44:
            require(a == b == d == 0 and c in (0, CHILD), "Present")
            self.event("present", int(c == CHILD))
            return self.ret(5, self.present_result)
        if method == 0x48:
            require(a == b == c == 0, "GetBackBuffer")
            self.pack(d, "<I", BACK)
            return self.ret(5)
        if method == 0x78:
            require(b == d == 0, "partial mask upload")
            self.event("upload", self.resource(a), self.resource(c))
            return self.ret(5)
        if method == 0x80:
            self.event("read", self.resource(a), self.resource(b))
            return self.ret(3)
        if method == 0x88:
            source = list(self.read(b, "<4i")) if b else []
            dest = list(self.read(d, "<4i")) if d else []
            self.event("copy", self.resource(a), source, self.resource(c), dest, e)
            return self.ret(6)
        if method == 0x94:
            require(a == 0, "SetRenderTarget slot")
            self.target = b
            self.event("target", self.resource(b))
            return self.ret(3)
        if method == 0x98:
            require(a == 0, "GetRenderTarget slot")
            self.pack(b, "<I", self.target)
            return self.ret(3)
        if method in (0xA4, 0xA8):
            self.event("begin" if method == 0xA4 else "end")
            return self.ret(1)
        if method == 0xAC:
            require((a, b, c, e, f) == (0, 0, 1, 0x3F800000, 0), "Clear")
            self.event("clear", d)
            return self.ret(7)
        if method == 0xBC:
            self.view = self.read(a, "<4I2f")
            require(self.view[:2] == (0, 0) and self.view[4:] == (0., 1.), "SetViewport")
            self.event("view", *self.view[2:4])
            return self.ret(2)
        if method == 0xC0:
            self.pack(a, "<4I2f", *self.view)
            return self.ret(2)
        if method == 0xE4:
            self.event("render", a, b)
            return self.ret(3)
        if method == 0x104:
            require(a == 0, "texture stage")
            self.event("texture", self.resource(b, False) if b else 0)
            return self.ret(3)
        if method in (0x10C, 0x114):
            self.event("stage" if method == 0x10C else "sampler", a, b, c)
            return self.ret(4)
        if method == 0x14C:
            require((a, b) == (5, 2) and d in (20, 28), "DrawPrimitiveUP")
            fmt = "<4fI" if d == 20 else "<4fI2f"
            self.event("solid" if d == 20 else "draw",
                       *(list(self.read(c + i * d, fmt)) for i in range(4)))
            return self.ret(5)
        if method == 0x164:
            self.event("fvf", a)
            return self.ret(2)
        raise ValueError(f"unknown method +{method:#x} at {self.word(sp):#x}")

    def invoke(self, start, this, *args, stop=RETURN, limit=20000):
        self.pack(STACK, f"<{len(args)+1}I", RETURN, *(x & 0xFFFFFFFF for x in args))
        self.regs([(ESP, STACK), (ECX, this)])
        self.run(start, stop, limit)
        if stop == RETURN:
            require(self.cpu.reg_read(ESP) == STACK + (len(args)+1) * 4, f"stack at {start:#x}")
        return self.cpu.reg_read(EAX) & 255

    def setup(self, canvas, monitor, mode, square=False, present_result=0):
        self.calls = []
        self.count = 0
        self.target = BACK
        self.square = square
        self.monitor = monitor
        self.present_result = present_result
        self.display_modes = [monitor]
        self.queried = []
        self.visited = 0
        self.cpu.mem_write(VIDEO, bytes(0x2DC))
        self.cpu.mem_write(MANAGER + 0xC, bytes(0x80))
        self.pack(MANAGER + 0xC, "<II", PARENT, CHILD)
        # Explicit post-reader input. No alteration to the HCB or mode table.
        self.pack(MANAGER + 0x60, "<4I", *canvas, *canvas)
        self.regs([(ESP, STACK), (ESI, MANAGER), (EDI, VIDEO), (EBX, 0)])
        self.run(0x4443FB, 0x44442D)
        require(self.read(VIDEO + 0x2B8, "<2I") == tuple(canvas), "canvas copy")
        require(self.queried == [22] and self.visited == 1, "mode enumeration")
        self.matched = bool(self.read(VIDEO + 0x201, "<B")[0])
        self.invoke(0x42F1A0, VIDEO, CHILD, 0, stop=0x42F298)
        self.pack(0, "<I", 0)  # stopped before media creation and SEH epilogue
        self.pack(VIDEO + 0x2D4, "<I", MEDIA)
        require(mode in (0, 1, 2), "unknown internal mode")
        self.pack(PRIM, "<Ii", 2, -1 if mode == 2 else mode)
        self.invoke(0x43D0D0, ENGINE, PRIM)  # WindowMode(-1) requests internal mode 2
        self.switch_mode()

    def switch_mode(self):
        changed = self.word(VIDEO+0x1FC) != self.word(VIDEO+0x1F8)
        require(self.invoke(0x42F050, VIDEO, 0) == changed, "window reset result")
        self.mode = self.word(VIDEO + 0x1F8)
        self.output = self.read(MANAGER + 0x68, "<4i")
        self.views = [list(self.read(VIDEO + off, "<4I2f"))[2:4] for off in
                      (0x20C, 0x240, 0x258, 0x270, 0x288, 0x2A0)]

    def sprite(self, size, single=True, origin=(0, 0), pivot=(0, 0), xy=(0, 0),
               parent=(0, 0), crop=None, op=None, angle=0, scale=(1000, 1000),
               alpha=255, blend=0):
        self.cpu.mem_write(GRAPH, bytes(0x520))
        # The following call clears texture contents. Only dimensions and
        # handles are needed for the vertex probe, so stop before LockRect.
        self.invoke(0x4289F0, GRAPH, *size, int(single), stop=0x428BBF)
        self.pack(GRAPH + 0x514, "<4h", *origin, *pivot)
        self.cpu.mem_write(PRIM, bytes(0x34))
        flags = int(crop is not None) | 2 * int(op is not None)
        self.pack(PRIM + 6, "<3B", flags, alpha, blend)
        u, v, width, height = crop or (0, 0, 0, 0)
        self.pack(PRIM + 0x14, "<11h", *xy, width, height, u, v, *(op or (0, 0)), angle, *scale)
        return parent

    def frame(self, canvas, monitor, mode=1, square=False, preview=False, sprite=None,
              present_result=0):
        self.setup(canvas, monitor, mode, square, present_result)
        if sprite:
            parent = self.sprite(**sprite)
        self.invoke(0x42A6C0, VIDEO)
        if sprite:
            self.invoke(0x42AE40, VIDEO, *parent, PRIM, GRAPH, limit=400000)
        if preview:
            require(self.invoke(0x42E080, VIDEO, 1) == 1, "preview readback")
        success = self.invoke(0x42C4B0, VIDEO)
        return dict(matched=self.matched, mode=self.mode, output=list(self.output),
                    views=self.views, calls=self.calls, success=bool(success))

    def mask_source(self, dimensions, kind=3):
        """Replace resource IO, allocation and memcpy, preserving the engine's tests and pixel loop."""
        w, h = self.mask_size = dimensions
        require(0 < w <= 3840 and 0 < h <= 2160, "test mask dimensions")
        self.pitch = 4 << (w - 1).bit_length()
        n = w * h
        self.mask_bytes = (bytes(range(251)) * ((n + 250) // 251))[:n]
        for ptr, length in ((NVSG, n + 32), (MASK, n), (PIXELS, self.pitch * (h+1))):
            self.cpu.mem_map(ptr, (length + 4095) & ~4095, RW)
        self.pack(NVSG, "<4s4H", b"NVSG", 0, kind, w, h)
        self.cpu.mem_write(NVSG + 32, self.mask_bytes)

        def resource_io(cpu, pc, size, _):
            sp = cpu.reg_read(ESP)
            if pc == 0x42CBE6:
                require(cpu.reg_read(ECX) == MANAGER + 0x6A6B98, "mask loader")
                self.pack(MANAGER + 0x6A6B98, "<I", NVSG)
                self.regs([(ESP, sp + 4), (EIP, pc + size)])
            elif pc == 0x42CC4D:
                require(self.word(sp) == n, "mask allocation")
                self.regs([(EAX, MASK), (EIP, pc + size)])
            elif pc == 0x42CC72:
                require(self.read(sp, "<3I") == (MASK, NVSG + 32, n), "mask copy")
                cpu.mem_write(MASK, self.mask_bytes)
                self.regs([(EAX, MASK), (EIP, pc + size)])
            else:
                require(pc == 0x42CC91 and self.word(sp + 4) == 0, "mask cleanup")
                self.ret(1)
        for site in (0x42CBE6, 0x42CC4D, 0x42CC72, 0x42CC91):
            self.cpu.hook_add(UC_HOOK_CODE, resource_io, begin=site, end=site)

    def rejected_mask(self, canvas, dims, kind):
        self.pack(VIDEO + 0x2B8, "<2I", *canvas)
        self.mask_source(dims, kind)
        guard = 0x42CC96 if kind == 3 else 0x42CCCD
        self.invoke(0x42CBD0, VIDEO, 0, stop=guard)
        require(self.word(VIDEO + 0x2D0) == 0, "rejected mask allocated")

    def sequence(self, fixture, canvas, monitor, slots, frames, mode=0, movie=None, events=None,
                 load_samples=None):
        """Keep the x86 threads, scene textures and device alive across sweeps.

        Most fixtures use fixed bindings created in the first frame. A subclass
        can override graph_source to execute real BIN loads and texture writes.
        The original code generates every draw.
        """
        from controls_oracle import Controls
        from hcb import header
        h = header(fixture)
        self.load_fixture(fixture, h)
        self.setup(canvas, monitor, mode, bool(movie and movie.get("caps", 0) & 32))
        self.init_layers()
        controls = self.controls = Controls(self, motion=True)
        if any(item["name"] == "SaveCreate" for item in h.calls):
            from save_oracle import SaveProbe
            from sound_oracle import SoundProbe
            from movie_oracle import MovieProbe
            from graph_oracle import PARTS, TRACKS
            self.controls, self.mounted = controls, None
            self.saves = SaveProbe(self, render=True, load_samples=load_samples)
            self.sound = SoundProbe(self)
            self.movie = MovieProbe(self, None)
            controls.invoke(0x424060, ENGINE + 0x683E74)
            controls.invoke(0x4227D0, TRACKS)
            for i in range(64):
                controls.invoke(0x441C50, PARTS + i*0x34)
            controls.invoke(0x442BE0, ENGINE + 0x6A49C0)
        if movie:
            from sound_oracle import SoundProbe
            from movie_oracle import MovieProbe
            from movie_surface_oracle import MovieSurface
            self.controls = controls
            self.sound = SoundProbe(self)
            self.movie = MovieProbe(self, events)
            self.film = MovieSurface(self, DEVICE, TABLE, OBJECTS, **movie)
        self.graph_source()
        self.start_thread(h.entry)
        for i in range(1, 32):
            controls.invoke(0x4454E0, THREAD + i * 0xB28, ENGINE)
        # 0x43F699 doubles as the loop boundary and the start of the 32-slot
        # text update. Keep this stop even after Unicorn caches that block.
        sweeping = False
        if hasattr(self, "text"):
            def end_sweep(cpu, pc, size, _):
                if sweeping:
                    cpu.emu_stop()
            self.cpu.hook_add(UC_HOOK_CODE, end_sweep, begin=0x43F699, end=0x43F699)
        for frame, sample in enumerate(frames):
            if frame:
                self.switch_mode()
            require(tuple(sample[6:8]) == self.output[:2], "client and presentation size differ")
            controls.poll(sample)
            self.regs([(ESI, ENGINE), (ESP, STACK), (EBX, 0)])
            resume = hasattr(self, "saves") and self.read(ENGINE+0xFD9, "<B")[0]
            sweeping = True
            self.run(0x43F61C if resume else 0x43F63B, 0x43F699,
                     self.sweep_budget)
            sweeping = False
            require(self.cpu.reg_read(ESP) == STACK, "unbalanced thread sweep")
            self.views[5] = list(self.read(VIDEO+0x2A8, "<2I"))
            if movie:
                self.film.prepare()
            if not frame:
                self.allocate_slots(slots)
            self.regs([(ESI, ENGINE), (ESP, STACK), (EBX, 0)])
            self.run(0x43F699 if hasattr(self, "text") else 0x43F6B9, 0x43F7AB, 4000000)
            require(self.cpu.reg_read(ESP) == STACK, "unbalanced frame")
            success = bool(self.cpu.reg_read(EAX))
            if hasattr(self, "saves"):
                self.saves.finish()
            result = dict(matched=self.matched, mode=self.mode, output=list(self.output),
                          views=self.views, calls=self.calls, success=success)
            if load_samples:
                rows = self.saves.fade.finish()
                if rows:
                    result["load"] = rows
            yield result
            self.calls = []

    def allocate_slots(self, slots):
        for i, (w, height) in slots:
            graph = TEXT + (i - 4096) * 0x648 + 4 if i >= 4096 else ENGINE + 0x101064 + i * 0x51C
            if i < 4096:
                require(self.read(graph + 0x508, "<B") == (1,), "fixture did not load graph")
            self.cpu.mem_write(graph, bytes(0x51C))
            self.invoke(0x4289F0, graph, w, height, int(i >= 4096), stop=0x428BBF)

    def layers(self, fixture, canvas, monitor, slots, mode=0, ticks=0, mask=None, preview=False,
               movie=None, center_zero=False):
        """Use a fresh emulator and only the built-in fixtures from tests/fixtures.py."""
        from hcb import header
        h = header(fixture)
        self.load_fixture(fixture, h)
        self.setup(canvas, monitor, mode, bool(movie and movie.get("caps", 0) & 32))
        if center_zero:
            self.pack(0x47F020, "<2f", 0., 0.)
        self.init_layers()
        controls = None
        if any(c["name"].startswith(("Motion", "V3DMotion", "Snow")) for c in h.calls):
            from controls_oracle import Controls
            controls = Controls(self, motion=True)
        # Delay actual texture allocation until after the script's setup phase.
        self.graph_source()
        if mask:
            self.mask_source(mask)
        self.start_thread(h.entry)
        self.resume()
        for _ in range(512):
            self.step(80000000 if mask else 50000)
            if self.read(THREAD + 0x810, "<B")[0]:
                break
        else:
            raise ValueError("fixture never yielded")
        if controls is not None:
            controls.tick((ticks, 0, 0, 0, 0, 0, *canvas, 1, 0))
        self.views[5] = list(self.read(VIDEO + 0x2A8, "<2I"))
        if movie:
            from movie_surface_oracle import MovieSurface
            self.film = MovieSurface(self, DEVICE, TABLE, OBJECTS, **movie)
            self.film.prepare()
        self.allocate_slots(slots)
        # Run through BeginScene, DrawScene and PresentFrame. Stop before the
        # unrelated object update after Present; EAX still holds its result.
        if preview:
            # Insert an explicit preview request after drawing the roots.
            self.invoke(0x438DA0, ENGINE, ticks, 0, stop=0x438DCF, limit=900000)
            require(self.invoke(0x42E080, VIDEO, 1) == 1, "scripted preview readback")
            success = self.invoke(0x42C4B0, VIDEO)
        else:
            success = self.invoke(0x438DA0, ENGINE, ticks, 0, stop=0x438DD4, limit=900000)
        return dict(matched=self.matched, mode=self.mode, output=list(self.output),
                    views=self.views, calls=self.calls, success=bool(success))
