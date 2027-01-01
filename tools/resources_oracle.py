"""Offline, read-only file handles over the small in-memory fixtures.

Execute the image's own path resolution, BIN lookup, hzc1 decoding, NVSG
conversion and texture upload. No OS function or host file is reachable.
"""
from unicorn import UC_HOOK_CODE
from oracle import EIP, ESP, EAX, ESI, ENGINE, MANAGER, RW, require

STORE = MANAGER + 0x6A6B98
SCRATCH = 0x4700000
COPY = (0x441FA1, 0x442007, 0x442013, 0x4420C5, 0x4420D5, 0x442258)
APPEND = (0x441FB3, 0x441FB7, 0x4420E3, 0x4420EB, 0x442264, 0x442294)
COMPARE = (0x44203D, 0x44220B)
FORMAT = (0x442124, 0x442286)
OPEN = (0x441FBE, 0x4420F2, 0x442130, 0x434627, 0x43459C)
READ = (0x442150, 0x44215D, 0x4421A1, 0x4421B3, 0x434645)
CLOSE = (0x441FD6, 0x4421BC, 0x43464E, 0x43461C)
GET_HEAP = (0x434075, 0x434096, 0x4340A8, 0x434226, 0x4345E9, 0x4346CD)
FREE = (0x43407C, 0x43422D, 0x4345F0, 0x4346D4)
COPY_DATA = (0x434161, 0x401D59, 0x401D83, 0x401D9A, 0x402248, 0x4026BA)
ALLOC = (0x442177, 0x442183, 0x40508A, 0x43409D, 0x4340AF)


class ResourceProbe:
    def __init__(self, r, mounts, limit=0x100000, scratch=SCRATCH, arena=0):
        require(0 < limit <= 0x800000, "bounded fixture limit")
        self.limit = limit
        self.capacity = max(0x800000, 2*limit+0x200000, arena)
        require(self.capacity <= 64 << 20, "bounded probe arena")
        self.r, self.last, self.source = r, None, None
        self.restoring = None
        self.files, self.handles, self.heap = {}, {}, {}
        self.scratch = scratch
        self.head = scratch + 0x100
        for option, alias, data in mounts:
            key = alias.lower().encode("ascii")
            kind = ("--loose", "--bin", "--fallback-bin").index(option)
            path = (b"root/" + key, b"root/" + key + b".bin", b"q:/" + key + b".bin")[kind]
            require(path not in self.files and 0 < len(data) <= self.limit, "test mount")
            self.files[path] = (kind, data)
        r.cpu.mem_map(scratch, self.capacity, RW)
        r.cpu.mem_write(scratch, b"root\0")
        r.pack(MANAGER + 0x6A7E60, "<I", scratch)
        r.pack(MANAGER + 0x6A7E78, "<I", 0x45E59C)
        r.pack(STORE + 0x118C, "<B", ord("Q"))
        for site in (COPY + APPEND + COMPARE + FORMAT + OPEN + READ + CLOSE + GET_HEAP + FREE
                     + COPY_DATA + ALLOC + (0x43460D, 0x434637, 0x4050A5, 0x4422FE)):
            r.cpu.hook_add(UC_HOOK_CODE, self.external, begin=site, end=site)

    def external(self, cpu, pc, size, _):
        r = self.r
        if cpu.reg_read(ESI) == ENGINE and pc in GET_HEAP + FREE + (0x43409D, 0x4340AF):
            return  # the save buffer uses its own bounded heap
        sp = cpu.reg_read(ESP)
        result, drop = 0, 0
        a, b, c, d = r.read(sp, "<4I")
        if pc == 0x4422FE:
            require(self.source and not self.handles and self.last is None, "incomplete read")
            kind, offset, length = self.source
            count = r.word(STORE+0x1188)
            require((offset, length if kind else 0) == r.read(STORE+0x1294, "<2I"), "entry range")
            require(count <= 16 and r.word(STORE) in self.heap, "index or file buffer")
            item = [kind, offset, length, r.word(STORE+4), count]
            if self.restoring is None:
                self.last = item
            else:
                self.restoring.append(item)
            self.source = None
            return
        if pc in COPY or pc in APPEND:
            out = (r.cstring(a) if pc in APPEND else b"") + r.cstring(b)
            require(len(out) < 64, "test path too long")
            cpu.mem_write(a, out + b"\0")
            result, drop = a, 2
        elif pc in COMPARE:
            x, y = r.cstring(a).lower(), r.cstring(b).lower()
            result, drop = (x > y) - (x < y), 2
        elif pc in FORMAT:
            fmt = r.cstring(b)
            require(fmt in (b"%c:/%s/%s", b"%c:/%s/") and c == ord("Q"), "alternate path")
            args = (c, r.cstring(d))
            if fmt == b"%c:/%s/%s":
                args += (r.cstring(r.word(sp+16)),)
            out = fmt % args
            require(len(out) < 64, "alternate path length")
            cpu.mem_write(a, out + b"\0")
            result = len(out)
        elif pc in OPEN:
            key = r.cstring(a).lower()
            if pc == 0x43459C:
                require(b == 0x80000000 and c == 1 and key in self.files, "expected read-only file")
                drop = 7
            else:
                require(b == 0 and c in (0, 32), "unexpected mmio flags")
                drop = 3
            if key in self.files:
                require(not self.handles, "overlapping handles")
                result = 123
                self.handles[result] = [*self.files[key], 0]
        elif pc in CLOSE:
            self.handles.pop(a)
            result, drop = (1, 1) if pc == 0x43461C else (0, 2)
        elif pc == 0x43460D:
            result, drop = len(self.handles[a][1]), 2
        elif pc == 0x434637:
            require(c == 0 and b < len(self.handles[a][1]), "entry seek")
            self.handles[a][2] = b
            result, drop = b, 3
        elif pc in READ:
            kind, data, pos = self.handles[a]
            require(0 < c <= len(data) - pos, "entry read")
            cpu.mem_write(b, data[pos:pos+c])
            self.handles[a][2] += c
            if pc == 0x434645:
                self.source = kind, pos, c
            result, drop = c, 3
        elif pc in GET_HEAP:
            result = 1234
        elif pc in FREE or pc == 0x4050A5:
            if pc in FREE:
                require(a == 1234 and not b, "buffer heap")
                drop = 3
            self.heap.pop(c if drop else a)
            result = 1
        elif pc in ALLOC:
            if pc in (0x43409D, 0x4340AF):
                require(a == 1234 and not b, "allocation heap")
                drop = 3 if pc == 0x43409D else 4
            n = (a, 0, 0, c, d)[drop]
            require(0 < n <= self.limit and self.head+n <= self.scratch+self.capacity, "probe heap limit")
            result = self.head
            self.heap[result] = n
            self.head += (n+15) & ~15
            if drop == 4:
                cpu.mem_write(result, bytes(cpu.mem_read(c, min(n, self.heap.pop(c)))))
        else:
            require(pc in COPY_DATA and c <= self.limit, "expected bounded copy")
            if c:
                cpu.mem_write(a, bytes(cpu.mem_read(b, c)))
            result = a
        r.regs([(EIP, pc+size), (ESP, sp+4*drop), (EAX, result & 0xFFFFFFFF)])
