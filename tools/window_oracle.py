"""Trace the pinned x86 message loop, window procedures and complete idle frames.

Only tests/window_cases.py supplies messages and a synthetic HCB program. Host
windows, clocks, devices and files are absent. The guest owns its stack, message
routing, input ring, script state and render targets across loop iterations.
"""
from unicorn import UC_HOOK_CODE
from controls_oracle import Controls
from device_oracle import DeviceReference, RESULT
from graph_oracle import TRACKS, PARTS
from hcb import header
from oracle import (EAX, ECX, EIP, ESP, STACK, MANAGER, ENGINE, THREAD, VIDEO,
                    GLOBALS, require)
from render_oracle import (RenderReference, METHODS, BACK, RETURN, PARENT, CHILD, PRIM)
from sound_oracle import SoundProbe
from resources_oracle import ResourceProbe

PEEK, LOOP, CLOSE = 0x442680, 0x442673, 0x442701
PARENT_PROC, CHILD_PROC = 0x4434C0, 0x4434B0
MINMAX = PRIM + 0x80
IMPORTS = {
    PEEK: ("PeekMessageA", 5), 0x44269A: ("TranslateAcceleratorA", 3),
    0x4426A5: ("TranslateMessage", 1), 0x4426B0: ("DispatchMessageA", 1),
    0x4426DF: ("Sleep", 1), 0x4426D9: ("IsIconic", 1), 0x4426FB: ("GetWindowPlacement", 2),
    0x441B7A: ("BeginPaint", 2), 0x441B98: ("EndPaint", 2),
    0x442F4B: ("TrackMouseEvent", 1), 0x44302B: ("DefWindowProcA", 4),
    0x443179: ("BeginPaint", 2), 0x443183: ("CreateSolidBrush", 1),
    0x443191: ("GetClientRect", 2), 0x44319E: ("FillRect", 3),
    0x4431A5: ("DeleteObject", 1), 0x4431B1: ("EndPaint", 2),
    0x44321A: ("GetSystemMetrics", 1), 0x443228: ("GetSystemMetrics", 1),
    0x443230: ("GetSystemMetrics", 1), 0x44327D: ("ShowWindow", 2),
    0x443287: ("ChangeDisplaySettingsA", 2), 0x44328E: ("DestroyWindow", 1),
    0x44329A: ("InvalidateRect", 3), 0x4432A6: ("IsIconic", 1),
    0x4432B1: ("OpenIcon", 1), 0x4432C5: ("PostQuitMessage", 1),
    0x443320: ("PostMessageA", 4), 0x4433A3: ("DefWindowProcA", 4),
    0x442876: ("MessageBoxA", 4), 0x44289B: ("PostMessageA", 4),
    0x43F633: ("timeGetTime", 0), 0x43F857: ("timeGetTime", 0),
}
REGISTERS = {PEEK: 0x45D288, 0x44269A: 0x45D284, 0x4426D9: 0x45D2C8,
             0x44321A: 0x45D230, 0x443228: 0x45D230, 0x443230: 0x45D230}


class WindowReference(DeviceReference):
    step_budget = 4000000

    def mount(self, mounts):
        return ResourceProbe(self, mounts)

    def __init__(self, image, fixture, canvas, monitor, hold=False, mounts=()):
        super().__init__(image, canvas, monitor)
        h = header(fixture)
        self.load_fixture(fixture, h)
        # Reassert the post-reader test canvas, including initial client size.
        self.pack(MANAGER + 0x60, "<4I", *canvas, *canvas)
        self.init_layers()
        self.controls = Controls(self, motion=True)
        self.lookups = 0
        if mounts:
            self.mounted = self.mount(mounts)
        self.sound = SoundProbe(self)
        self.controls.invoke(0x424060, ENGINE + 0x683E74)
        self.controls.invoke(0x4227D0, TRACKS)
        self.controls.invoke(0x442BE0, ENGINE + 0x6A49C0)
        for i in range(64):
            self.controls.invoke(0x441C50, PARTS + i*0x34)
        self.start_thread(h.entry)
        for i in range(1, 32):
            self.controls.invoke(0x4454E0, THREAD + i*0xB28, ENGINE)
        self.pack(MANAGER + 0x118, "<BB", 1, int(hold))
        self.pack(MANAGER + 0x6A7E71, "<B", 1)
        self.pack(MANAGER + 0x80, "<BB", 1, 1)
        self.pack(MANAGER + 0x458, "<B", 1)
        self.pack(MANAGER + 0x14, "<I", 103)
        self.cpu.mem_write(MINMAX, bytes(40))
        require(image.unpack(0x47F3F8, "<4H") == (17, 13, 1, 0), "accelerator table")
        for pc, (name, _) in IMPORTS.items():
            iat = REGISTERS.get(pc) or image.unpack(pc+2, "<I")[0]
            require(image.import_name(iat) == name, f"unexpected import {pc:#x}")
            self.cpu.hook_add(UC_HOOK_CODE, self.api, begin=pc, end=pc)
        for pc in (LOOP, CLOSE, 0x44269C, 0x441350, 0x441680, 0x441F60):
            self.cpu.hook_add(UC_HOOK_CODE, self.observe, begin=pc, end=pc)
        self.regs([(ESP, STACK), (ECX, MANAGER)])
        self.start, self.end = 0x442640, 0
        self.nvars = min(8, h.globals)

    def com(self, cpu, pc, size, data):
        sp = cpu.reg_read(ESP)
        if pc-METHODS == 8 and self.word(sp+4) == BACK:
            # Present releases its temporary reference to the back buffer.
            # Only default-pool target releases are counted by DeviceReference.
            return RenderReference.com(self, cpu, pc, size, data)
        return super().com(cpu, pc, size, data)

    def boundary(self, cpu, pc, size, arg):
        if pc == 0x43F59F:
            self.ran = 1  # execute the entire original sweep and mode commit
        else:
            super().boundary(cpu, pc, size, arg)

    def observe(self, cpu, pc, size, _):
        if pc == LOOP:
            require(cpu.reg_read(ESP) == STACK-44, "unbalanced message stack")
            if self.entered:
                cpu.reg_write(EIP, RETURN)
            self.entered = True
        elif pc == CLOSE:
            self.end = 2 if self.read(MANAGER+0x6A6B94, "<B")[0] else 1
            cpu.reg_write(EIP, RETURN)  # settings_oracle covers the tail
        elif pc == 0x44269C:
            if self.option == "alt":
                cpu.reg_write(EAX, 1)  # simulated TranslateAccelerator return
        elif pc == 0x441F60:
            self.mounted.last = None
            self.lookups += 1
        elif pc == 0x441350:
            self.event("sound", self.word(cpu.reg_read(ESP)+4))
        else:
            self.event("poll")

    def dispatch(self, msg, sp, next_pc):
        # The synthetic OS enters the native stdcall window procedure. Its
        # return must restore the caller's stack including OS arguments.
        hwnd, code, w, l = msg
        require(hwnd in (PARENT, CHILD), "unexpected synthetic window")
        self.event("dispatch", hwnd, code)
        self.pack(sp-20, "<5I", next_pc, hwnd, code, w, l)
        self.regs([(ESP, sp-20), (EIP, PARENT_PROC if hwnd == PARENT else CHILD_PROC)])

    def api(self, cpu, pc, size, _):
        name, n = IMPORTS[pc]
        sp = cpu.reg_read(ESP)
        args = self.read(sp, f"<{n}I")
        after, result = sp+4*n, 1
        if pc == PEEK:
            require(args[1:] == (0, 0, 0, 1), "PeekMessage bounds")
            result = int(self.msg is not None)
            self.event("peek", result)
            if result:
                self.pack(args[0], "<7I", *self.msg, 0, 0, 0)
        elif name == "TranslateAcceleratorA":
            require(args[:2] == (PARENT, 103), "accelerator arguments")
            self.event("accelerator", int(self.option == "alt"))
            if self.option == "alt":
                require(self.msg[1:3] == (0x104, 13), "unexpected accelerator key")
                return self.dispatch((PARENT, 0x111, 0x10001, 0), after, pc+size)
            result = 0
        elif name == "TranslateMessage":
            self.event("translate")
        elif name == "DispatchMessageA":
            return self.dispatch(self.read(args[0], "<4I"), after, pc+size)
        elif name == "timeGetTime":
            delta = self.elapsed if pc == 0x43F857 else 0
            result = (0xFFFFFFF8 + delta) & 0xFFFFFFFF
            self.event("clock", delta)
        elif name == "TrackMouseEvent":
            require(self.read(args[0], "<3I") == (16, 2, CHILD), "mouse tracking")
            self.event("track", 2)
        elif name == "GetSystemMetrics":
            result = {7: 8, 8: 9, 4: 23}[args[0]]
            self.event("metric", args[0], result)
        elif name == "MessageBoxA":
            require(args[0] == PARENT and args[3] == 0x24, "exit prompt")
            result = 6 if self.option == "yes" else 7
            self.event("prompt", result)
        elif name == "IsIconic":
            result = int(self.option == "iconic")
            self.event("iconic", result)
        elif name == "DefWindowProcA":
            self.event("default", *args[:2])
        elif name in ("BeginPaint", "EndPaint", "GetClientRect", "GetWindowPlacement"):
            self.event(name, args[0])
            if name == "GetClientRect":
                self.pack(args[1], "<4I", 0, 0, *self.monitor)
            if name == "BeginPaint":
                result = 104
        elif name == "CreateSolidBrush":
            result = 105
            self.event(name, args[0])
        elif name == "FillRect":
            require(args[0] == 104 and args[2] == 105 and
                    self.read(args[1], "<4I") == (0, 0, *self.monitor), "black brush")
            self.event(name)
        else:
            self.event(name, *args)
        self.regs([(ESP, after), (EAX, result), (EIP, pc+size)])

    def step(self, row):
        require(not self.end and not self.fault, "step after exit")
        self.calls, self.ran, self.entered = [], 0, False
        self.state = self.hr = self.present_result = self.elapsed = 0
        self.option, self.msg = "", None
        kind, *args = row
        if kind == "idle":
            self.elapsed, x, y, *reply = args
            self.controls.point = x, y
            if reply:
                self.state, self.hr, self.present_result = map(RESULT.get, reply)
        elif kind == "quit":
            self.msg = (0, 0x12, 0, 0)
        else:
            code, w, l, *option = args
            self.option = option[0] if option else ""
            if kind == "parent" and code == 0x24:
                self.cpu.mem_write(MINMAX, bytes(40))
                l = MINMAX
            self.msg = (PARENT if kind == "parent" else CHILD, code, w, l)
        previous = self.lookups
        self.run(self.start, RETURN, self.step_budget)
        if self.lookups != previous:
            self.end_lookup()
        self.start = LOOP
        return self.snapshot()

    def end_lookup(self):
        require(self.mounted.last and not self.mounted.handles, "unclosed test sound")

    def snapshot(self):
        def byte(offset):
            return self.read(MANAGER+offset, "<B")[0]

        def signed(offset):
            return self.read(MANAGER+offset, "<i")[0]

        def target(k):
            tex = self.word(VIDEO+k)
            return self.resource(tex, False) if tex else 0

        head, tail = byte(0x425), byte(0x424)
        queue = [list(self.read(MANAGER+0x220+8*(i % 64), "<BBxxhh"))
                 for i in range(head, head+((tail-head) % 64))]
        variables = []
        for i in range(self.nvars):
            tag, payload = self.read(GLOBALS+8*i, "<BxxxI")
            variables.append([tag, payload if tag == 2 else 0])
        return dict(state=[byte(0x6A7E71), byte(0x118), byte(0x119), byte(0x84),
                           self.ran, signed(0x6A7E6C), self.end],
                    modes=[*self.read(VIDEO+0x1F8, "<II"), signed(0x78), signed(0x7C),
                           byte(0x80), byte(0x81), byte(0x82), byte(0x6A7E72)],
                    output=list(self.read(MANAGER+0x68, "<4i")),
                    targets=[target(k) for k in (0x204, 0x224, 0x22C)],
                    input=[*self.read(MANAGER+0x428, "<II"), *self.read(MANAGER+0x43C, "<4I"),
                           signed(0x454), byte(0x44C), *self.read(MANAGER+0x44E, "<hh"), head, tail],
                    bounds=list(self.read(MINMAX+0x18, "<4i")), queue=queue, variables=variables,
                    sound=[self.lookups, *self.sound.effect("SoundState", 1)[-6:-4]],
                    calls=self.calls)
