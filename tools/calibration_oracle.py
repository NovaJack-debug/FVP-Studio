"""Startup pixel alignment for the pinned images. All D3D resources are synthetic."""
from render_oracle import RenderReference, METHODS, DEVICE, BACK, VIDEO, ESP, require
from oracle import HEAP

PIXELS = HEAP + 0xC4000
CENTER = 0x47F020


class CalibrationReference(RenderReference):
    def com(self, cpu, pc, size, data):
        sp = cpu.reg_read(ESP)
        sender, a, b, c = self.read(sp + 4, "<4I")
        method = pc - METHODS
        if method in (0x34, 0x38) and sender != DEVICE:
            self.observe_call(self.word(sp)-2, sender, method)
            slot = self.resource(sender)
            address = PIXELS + slot * 4096
            if method == 0x34:
                require(not b and c == 0x8000, "calibration lock flags")
                self.pack(a, "<2I", self.pitch, address)
                self.locks.append(slot)
                return self.ret(4)
            rows = [self.read(address + y*self.pitch, "<4I") for y in range(4)]
            self.cards.append([n for row in rows for n in row])
            for y in range(4):
                n = self.pitch-16
                require(self.cpu.mem_read(address + y*self.pitch + 16, n) == bytes(n), "padding changed")
            return self.ret(1)
        if method == 0x48 and sender != DEVICE:
            self.surfaces.append(self.resource(sender, False))
        if method == 0x80 and sender == DEVICE:
            self.observe_call(self.word(sp)-2, sender, method)
            src, dst = self.resource(a), self.resource(b)
            self.event("read", src, dst)
            if self.blue is not None:
                # Change all the other channels too. Only blue is sampled.
                self.pack(PIXELS + dst*4096 + self.pitch + 4, "<I", 0x12345600 | self.blue)
            return self.ret(3, 0 if self.blue is not None else 0x8876086C)
        return super().com(cpu, pc, size, data)

    def probe(self, blue=None, pitch=32, fresh=True):
        if fresh:
            self.cpu.mem_write(CENTER, self.image.block(CENTER, 8))
        self.pack(VIDEO+8, "<I", DEVICE)
        self.target, self.count = BACK, 0
        self.view = (0, 0, 640, 480, 0., 1.)
        self.pitch, self.blue = pitch, blue
        self.calls, self.cards, self.surfaces, self.locks = [], [], [], []
        self.cpu.mem_write(PIXELS, bytes(0x4000))
        self.invoke(0x42A230, VIDEO)
        require(self.target == BACK and self.view[2:4] == (640, 480), "target restoration")
        x, y = self.read(CENTER, "<2f")
        require(x == y, "different center offsets")
        return x

    def verify(self, model):
        require(self.read(CENTER, "<2f") == (-.5, -.5), "initial pixel centers")
        for n in range(256):
            observed = self.probe(n, (16, 28, 64)[n % 3])
            require(model["offsets"][n] == observed, f"blue byte {n}")
            require(self.calls == model["calls"] and self.surfaces == model["surfaces"]
                    and self.locks == model["locks"], "calibration commands")
            require(self.cards[0] == model["pixels"] and self.cards[1][5] == 0x12345600 | n,
                    "calibration pattern")
        require(self.probe() == -.5 and self.cards[0] == self.cards[1], "failed readback")
        require(self.probe(0) == 0 and self.probe(255, fresh=False) == model["after_clear"],
                "repeat calibration")
