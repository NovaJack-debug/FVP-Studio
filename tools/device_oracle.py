"""Observe device changes around the original sweep with simulated HRESULTs."""
from render_oracle import RenderReference, RETURN, DEVICE, PRIM, OBJECTS, METHODS
from oracle import EAX, EIP, ESP, STACK, ENGINE, VIDEO, MANAGER, UC_HOOK_CODE, require

RESULT = {"ok": 0, "lost": 0x88760868, "recover": 0x88760869, "invalid": 0x8876086C,
          "driver": 0x88760827, "memory": 0x8876017C}
MODES = {"exclusive": -1, "window": 0, "fit": 1}


class DeviceReference(RenderReference):
    def __init__(self, image, canvas, monitor):
        super().__init__(image)
        self.setup(canvas, monitor, mode=0)
        require(self.count == 5, "unexpected initial allocations")
        for pc in (0x43F59F, 0x42F31B, 0x42F18C, 0x42F332, 0x42F115, 0x42F152):
            self.cpu.hook_add(UC_HOOK_CODE, self.boundary, begin=pc, end=pc)
        self.fault = 0

    def boundary(self, cpu, pc, size, _):
        sp = cpu.reg_read(ESP)
        if pc == 0x43F59F:
            self.ran = 1
            # The branch allows the sweep. Test its mode request separately
            # and let this invocation return through the normal epilogue.
            cpu.reg_write(EIP, 0x43F8B0)
        elif pc in (0x42F31B, 0x42F18C):
            require(self.image.import_name(self.image.unpack(pc+2, "<I")[0]) == "Sleep", "delay")
            self.event("delay", self.word(sp))
            self.regs([(ESP, sp+4), (EIP, pc+size)])
        else:
            # Stop at the error object allocation. The OS exception machinery
            # and the error messages themselves are outside this test.
            self.fault = RESULT["memory" if pc == 0x42F152 else "driver"]
            self.regs([(EIP, RETURN), (EAX, 0), (ESP, STACK+self.return_depth)])

    def com(self, cpu, pc, size, data):
        sp = cpu.reg_read(ESP)
        sender, arg = self.read(sp+4, "<II")
        method = pc - METHODS
        if sender == DEVICE and method in (0x0C, 0x40):
            self.observe_call(self.word(sp)-2, sender, method)
            if method == 0x0C:
                self.event("test", self.state)
                return self.ret(1, self.state)
            self.parameters("reset", arg)
            return self.ret(2, self.hr)
        if method == 8:
            surface = (sender-OBJECTS) % 16 == 4
            self.event("release", self.resource(sender, surface), int(surface))
        return super().com(cpu, pc, size, data)

    def tick(self, test, option, reply, effect):
        require(not self.fault, "device tick after exception")
        self.state, self.hr = RESULT[test], RESULT[reply]
        self.calls, self.ran = [], 0
        self.pack(ENGINE + 0x101010, "<I", effect)
        self.return_depth = 4
        self.invoke(0x43F570, ENGINE)
        if self.ran:
            if option != "keep":
                self.pack(PRIM, "<Ii", 2, MODES[option])
                self.invoke(0x43D0D0, ENGINE, PRIM)
            self.return_depth = 8
            self.invoke(0x42F050, VIDEO, 0)

        def texture(at):
            obj = self.word(VIDEO+at)
            return self.resource(obj, False) if obj else 0

        targets = [texture(k) for k in (0x204, 0x224, 0x22C)]
        for k, expected in zip((0x208, 0x228, 0x230), targets):
            obj = self.word(VIDEO+k)
            require((self.resource(obj) if obj else 0) == expected, "texture/surface pairing")
        return dict(run=self.ran, fault=self.fault, transition=self.word(ENGINE+0x101010),
                    modes=[*self.read(VIDEO+0x1F8, "<II"), self.word(MANAGER+0x78)],
                    output=list(self.read(MANAGER+0x68, "<4i")), targets=targets,
                    system=[texture(k) for k in (0x234, 0x23C)], calls=self.calls)
