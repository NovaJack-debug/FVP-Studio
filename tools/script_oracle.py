"""Original HCB discovery, file read and binding on synthetic, in-memory files."""
from oracle import (UC_HOOK_CODE, ENGINE, READER, HCB, EAX, EIP, ESP, ECX, STACK,
                    MANAGER, LINKS, BOUND, require)
from pool_oracle import PoolReference
from save_oracle import MemoryFiles


class Scripts(MemoryFiles):
    def __init__(self, r, files):
        super().__init__(r, READER)
        self.buffer = HCB
        self.disk = dict(files)
        self.pattern = self.chosen = None
        self.closed = False
        self.events = []
        for pc in (0x438EF7, 0x438F39):
            r.cpu.hook_add(UC_HOOK_CODE, self.discover, begin=pc, end=pc)

    def discover(self, cpu, pc, size, _):
        r = self.r
        sp = cpu.reg_read(ESP)
        if pc == 0x438EF7:
            require(self.pattern is None, "only one script enumeration")
            pattern, data = r.read(sp, "<II")
            self.pattern = r.cstring(pattern)
            require(self.pattern == b"*.hcb", "different script pattern")
            self.events.append("find")
            # The OS supplies enumeration order. This small fixture only uses
            # ASCII names with a single suffix, no directory entries or aliases.
            self.chosen = next((n for n in self.disk if n.lower().endswith(self.pattern[1:])), None)
            if self.chosen is not None:
                require(0 < len(self.chosen) < 64, "script test name")
                cpu.mem_write(data+44, self.chosen+b"\0")
            result, drop = (72 if self.chosen else 0xFFFFFFFF), 2
        else:
            require(self.chosen and not self.closed and r.word(sp) == 72, "unexpected FindClose")
            self.closed = True
            self.events.append("close-find")
            result, drop = 1, 1
        r.regs([(ESP, sp+4*drop), (EAX, result), (EIP, pc+size)])

    def index(self, address):
        key = self.r.cstring(address)
        require(self.closed and key == self.chosen, "opened a different script")
        self.events.append("open")
        return key

    def after_read(self, key):
        self.events.append("read")


class ScriptReference(PoolReference):
    def load_fixture(self, fixture, h):
        self.read_directory([(b"extra.chb", b"unused"), (b"second.HCB",fixture),
                             (b"first.hcb",b"unused")], fixture, h)

    def read_directory(self, files, fixture=None, h=None):
        missing = fixture is None
        require(missing or (len(fixture)<0x8000 and fixture[h.tail:]==b"\0\0"), "probe format")
        self.scripts = store = Scripts(self, files)
        self.pack(READER, "<3I", 0, 0, 0)
        self.pack(MANAGER + 0x6A7E68, "<I", 0x481364)
        self.pack(LINKS, "<4I", 150, 0, BOUND, 150)
        self.regs([(ECX, ENGINE), (ESP, STACK)])
        self.run(0x438EB0, 0x438F02 if missing else 0x43917F, 150000)
        if missing:
            require(store.events == ["find"] and not store.loads and not store.chosen,
                    "missing HCB discovery")
        else:
            require(store.events == ["find","close-find","open","read"] and
                    store.operations == [[3,store.chosen,1]] and store.loads==1 and
                    not store.writes and store.handle is None, "script file operations")
            require(self.read(READER,"<3I") == (HCB,len(fixture),len(fixture)), "script cursor")
            require(bytes(self.cpu.mem_read(HCB,len(fixture))) == fixture, "script changed during load")
            require(self.read(ENGINE+0x6A66C8,"<II") == (h.globals,h.volatile) and
                    self.word(ENGINE+0x6A66D4) == h.entry, "script fields")
            count = self.word(LINKS+4)
            require([self.native_names[self.word(BOUND+4*i)] for i in range(count)] ==
                    [row["name"] for row in h.calls], "script bindings")
        return dict(pattern=store.pattern.decode(), first=store.chosen.decode() if store.chosen else None,
                    events=store.events, loaded=store.loads, size=len(fixture) if fixture else 0)
