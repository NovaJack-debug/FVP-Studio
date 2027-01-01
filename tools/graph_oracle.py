"""Run the pinned GraphLoad / GraphRGB / PrimHit / Parts code against synthetic cards.

Provide synthetic cards or an in-memory filesystem, heap and texture memory. No script path is
opened. The actual x86 reads NVSG, tiles the image, changes RGB and tests alpha.
"""
import struct

from unicorn import UC_HOOK_CODE
from unicorn.x86_const import UC_X86_REG_EBP as EBP
from oracle import EAX, ECX, EIP, ESP, ENGINE, MANAGER, RW, require

SLOTS = ENGINE + 0x101064
SOURCE = 0x4000000
TABLE = SOURCE + 0x100000
PIXELS = TABLE + 0x1000
PITCH = 256 * 4 + 16
STRIDE = PITCH * 256
CAPACITY = 16
PARTS = ENGINE + 0x61D064
TRACKS = ENGINE + 0x651D70
SHEETS = 0x4600000


class GraphProbe:
    def __init__(self, r, cards, mounted=False):
        self.mounted = mounted
        self.r, self.cards = r, cards
        self.current = None
        self.live = {}
        self.capacity = getattr(r, "tile_capacity", CAPACITY)
        require(CAPACITY <= self.capacity <= 128, "tile capacity")
        self.pixels = PIXELS if self.capacity == CAPACITY else 0x11000000
        self.free = list(reversed(range(self.capacity)))
        self.locks = set()
        self.sheet_heap = SHEETS
        self.allocated = {}
        self.points = []
        cpu = r.cpu
        cpu.mem_map(SOURCE, PIXELS - SOURCE, RW)
        cpu.mem_map(self.pixels, STRIDE * self.capacity, RW)
        cpu.mem_map(SHEETS, 0x100000, RW)
        for slot, raw in cards.items():
            require(0 <= slot < 4096 and raw.startswith(b"NVSG") and len(raw) <= TABLE-SOURCE, "card")
            if raw[6] < 2:
                r.pack(SLOTS + 0x51C * slot + 0x50C, "<I", 0x481364)
        for site in (0x43A3AA, 0x428BF9, 0x428FAE, 0x428B41, 0x4240ED, 0x424108, 0x424124,
                     0x424181, 0x428D08, 0x428DBF, 0x428ECB, 0x428EF5, 0x428F2C, 0x428968,
                     0x4289A5, 0x43B7D5, 0x43B7E6, 0x42943C, 0x429469, 0x4294EA, 0x4294FF,
                     0x429515, 0x429881, 0x4298DA, 0x429AD6, 0x429B82, 0x424327,
                     0x429114, 0x429184):
            cpu.hook_add(UC_HOOK_CODE, self.external, begin=site, end=site)

    def source(self):
        if self.mounted:
            return self.r.read(MANAGER + 0x6A6B98, "<2I")
        return SOURCE, len(self.cards[self.current])

    def external(self, cpu, pc, size, _):
        r, sp, result, drop = self.r, cpu.reg_read(ESP), 0, 0
        if pc == 0x43A3AA:
            slot, offset = divmod(cpu.reg_read(ECX) - SLOTS, 0x51C)
            require(not offset and 0 <= slot < 4096 and (self.mounted or slot in self.cards)
                    and not r.word(sp + 4), "unexpected GraphLoad")
            address = SLOTS + 0x51C * slot + 0x50C
            if self.mounted and not r.word(address):
                r.pack(address, "<I", 0x481364)
            self.current = slot
            return  # execute the original file-taking call
        if pc == 0x429469:
            slot, delta = divmod(cpu.reg_read(EBP) - PARTS, 0x34)
            require(not delta and 0 <= slot < 64 and (self.mounted or
                    (slot in self.cards and self.cards[slot][6] == 2)), "PartsLoad source")
            self.current = slot
        if self.mounted and pc in (0x428BF9, 0x429469, 0x428FAE, 0x429515):
            return  # real resource manager including cleanup
        if pc in (0x428BF9, 0x429469):
            require(r.cstring(r.word(sp)).startswith(b"art/"), "expected test card")
            cpu.mem_write(SOURCE, self.cards[self.current])
            r.pack(MANAGER + 0x6A6B98, "<I", SOURCE)
            drop = 1
        elif pc == 0x42943C:
            size_before = self.allocated.pop(r.word(sp))
            require(size_before > 0, "parts free")
        elif pc == 0x4294EA:
            result = self.sheet_heap
            n = r.word(sp)
            require(n == self.source()[1]-32 and result + n <= SHEETS+0x100000,
                    "parts allocation")
            self.allocated[result] = n
            self.sheet_heap += (n + 15) & ~15
        elif pc in (0x4294FF, 0x424327):
            dst, src, n = r.read(sp, "<3I")
            if pc == 0x4294FF:
                require(self.allocated[dst] == n and src == self.source()[0] + 32, "unexpected sheet source")
            else:
                require(any(base <= src and src+n <= base+size for base, size in self.allocated.items())
                        and any(base <= dst and dst+n <= base+STRIDE for base in self.live.values()),
                        "PartsSelect row copy")
            cpu.mem_write(dst, bytes(cpu.mem_read(src, n)))
            result = dst
        elif pc in (0x428FAE, 0x429515):
            require(r.word(sp) == 0, "unexpected buffer cleanup")
            r.pack(MANAGER + 0x6A6B98, "<I", 0)
            drop = 1
        elif pc == 0x428B41:
            _, w, h, level, usage, fmt, pool, out = r.read(sp, "<8I")
            if hasattr(r, "saves"):
                require(0 < w <= 256 and 0 < h <= 256 and not (w & (w-1) or h & (h-1)),
                        "thumbnail texture")
            else:
                require((w, h) == (256, 256), "tiled texture")
            require((level, usage, fmt, pool) == (1, 0, 21, 1), "texture creation")
            require(self.free, "texture fixture capacity")
            i = self.free.pop()
            obj = TABLE + 0x100 + i * 8
            r.pack(obj, "<I", TABLE)
            r.pack(out, "<I", obj)
            self.live[obj] = self.pixels + i * STRIDE
            cpu.mem_write(self.live[obj], b"\xCD" * STRIDE)
            drop = 8
        elif pc == 0x424181:
            obj = r.word(sp)
            require(obj not in self.locks, "release while locked")
            self.free.append((self.live.pop(obj) - self.pixels) // STRIDE)
            drop = 1
        elif pc in (0x424108, 0x428EF5):
            dst, arg, n = r.read(sp, "<3I")
            require(self.pixels <= dst and dst+n <= self.pixels + STRIDE*self.capacity and n <= 1024,
                    "pixel row")
            if pc == 0x424108:
                require(arg == 0 and (n == 1024 or hasattr(r, "saves")), "texture clearing")
                cpu.mem_write(dst, bytes(n))
            else:
                start, length = self.source()
                require(start + 32 <= arg and arg+n <= start+length,
                        "BGRA row source")
                cpu.mem_write(dst, bytes(cpu.mem_read(arg, n)))
            result = dst  # cdecl
        elif pc in (0x4240ED, 0x428D08, 0x428ECB, 0x428968, 0x43B7D5, 0x429881, 0x429AD6, 0x429114):
            obj, level, dst, rect, flags = r.read(sp, "<5I")
            require(obj in self.live and obj not in self.locks and level == 0, "invalid texture")
            addr = self.live[obj]
            if pc == 0x43B7D5:
                left, top, right, bottom = r.read(rect, "<4i")
                require(flags == 16 and 0 <= left < 256 and 0 <= top < 256
                        and (right, bottom) == (left+1, top+1), "expected a single texel probe")
                addr += top * PITCH + left * 4
                self.points.append((obj, left, top))
            else:
                require(not rect and not flags, "expected entire texture")
            self.locks.add(obj)
            r.pack(dst, "<II", PITCH, addr)
            drop = 5
        else:
            obj, level = r.read(sp, "<II")
            require(not level and obj in self.locks, "texture not locked")
            self.locks.remove(obj)
            drop = 2
        r.regs([(EAX, result), (ESP, sp + 4*drop), (EIP, pc + size)])

    def effect(self, index):
        r = self.r
        graph = SLOTS + index * 0x51C
        ready, kind, uploaded = r.read(graph + 0x508, "<3B")
        require(not self.locks, "dangling texture lock")
        if not ready or not uploaded:
            return [ready]
        w, h, *placement = r.read(graph + 0x510, "<6h")
        w_list = r.read(graph + 0x488, "<16I")
        h_list = r.read(graph + 0x4C8, "<16I")
        require(sum(w_list) == w and sum(h_list) == h, "tile coverage")
        total = weighted = 0
        for j, height in enumerate(h_list):
            if not height:
                continue
            top = sum(h_list[:j])
            for i, width in enumerate(w_list):
                if not width:
                    continue
                left = sum(w_list[:i])
                tex = r.word(graph + 4 + 4 * (j*16 + i))
                start = self.live[tex]
                for y in range(height):
                    row = start + y * PITCH
                    require(r.word(row + 1024) == 0xCDCDCDCD, "pitch padding was modified")
                    words = struct.unpack(f"<{width}I", r.cpu.mem_read(row, width * 4))
                    total += sum(words)
                    weighted += sum(k * pixel for k, pixel in enumerate(words, 1 + left + (top+y)*w))
        return [ready, kind, w, h, *placement, *r.read(graph+0x404, "<3B"),
                total & 0xFFFFFFFF, weighted & 0xFFFFFFFF]

    def parts_effect(self, index):
        r = self.r
        part = PARTS + index * 0x34
        graph, selected, pointer = r.read(part, "<hhI")
        paused = r.read(part + 0x33, "<B")[0]
        count = r.read(part + 0x20, "<h")[0] if pointer else 0
        used = r.read(TRACKS + 0x90, "<h")[0]
        tracks = [r.read(TRACKS + 16*i, "<BBBxHxxii") for i in range(8)]
        require(used == sum(row[0] for row in tracks), "PartsMotion allocation mismatch")
        active = [-1, 0, 0, 0]
        for pos, (running, slot, frame, ident, elapsed, duration) in enumerate(tracks):
            if running and slot == index:
                require(pos == ident and active[0] == -1, "part track identity")
                active = [pos, frame, elapsed, duration]
        total = weighted = 0
        if pointer:
            n = self.allocated[pointer] // 4
            words = r.read(pointer, f"<{n}I")
            total = sum(words)
            weighted = sum(i * v for i, v in enumerate(words, 1))
        target = self.effect(graph)
        return [graph, selected, paused, int(bool(pointer)), count, used, *active,
                total & 0xFFFFFFFF, weighted & 0xFFFFFFFF, *(target[-2:] if len(target) > 1 else [0, 0])]
