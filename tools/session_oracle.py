"""Drive startup, device switch, Win32 loop and the original shutdown using one VM."""
from idle_oracle import InteractiveReference
from layout import require
from oracle import EAX, ECX, ESI, ESP, MANAGER, STACK
from settings_oracle import SettingsProbe
from window_oracle import CLOSE


class WindowSettings(SettingsProbe):
    def window(self, cpu, pc, size, _):
        if pc == 0x44353D:
            require(self.r.read(cpu.reg_read(ESP),"<2I") == (0x47F3F8,1),
                    "accelerator table")
        super().window(cpu,pc,size,_)
        if pc == 0x44353D:
            cpu.reg_write(EAX,103)  # synthetic handle used by WindowReference


class SessionReference(InteractiveReference):
    closing = False

    def api(self, cpu, pc, size, arg):
        if pc == 0x4426FB:
            # SettingsProbe checks and returns from this same Win32 call.
            self.event("GetWindowPlacement",101)
        else:
            super().api(cpu,pc,size,arg)

    def observe(self, cpu, pc, size, arg):
        if self.closing and pc == CLOSE:
            return
        super().observe(cpu,pc,size,arg)

    def begin(self, previous):
        self.settings = WindowSettings(self)
        loaded = self.settings.boot(previous or None)
        require(self.read(MANAGER+0xC,"<3I") == (101,102,103),"window handles")
        self.calls = []
        self.hr = self.state = 0
        self.regs([(ESI,MANAGER),(ESP,STACK)])
        self.run(0x4444BC,0x4444C9,50000)
        require(self.cpu.reg_read(ESP)==STACK, "window mode startup stack")
        self.regs([(ECX,MANAGER),(ESP,STACK)])
        return dict(startup={k:v for k,v in loaded.items() if k!="normal_rect"},calls=self.calls)

    def finish(self):
        # WindowReference pauses at Manager::Run's common tail. Continue on
        # that same stack, including movie cleanup and system data write.
        require(self.end and self.cpu.reg_read(ESI)==MANAGER and
                self.cpu.reg_read(ESP)==STACK-44, "unexpected shutdown context")
        self.closing = True
        self.run(CLOSE,0x442724,400000)
        require(self.cpu.reg_read(ESP)==STACK-44 and self.settings.handle is None,
                "unfinished shutdown")
        return self.settings.disk["settings"]
