"""Observe the original two object pools after synthetic script steps and sweeps."""
from struct import unpack_from
from oracle import Reference, THREAD, ENGINE, GLOBALS
from layout import require


class PoolReference(Reference):
    def record_references(self, row):
        # Numbers are read from the pinned 32-bit layout, independently of the
        # model's free-list and recursive release logic.
        start = 0x6A49E8
        data = self.cpu.mem_read(ENGINE + start, 0x6A65F0 - start)
        tasks = self.cpu.mem_read(THREAD, 32 * 0xB28)

        def read(offset, fmt):
            return unpack_from("<" + fmt, data, offset - start)

        def pool(count, used, free, refs, ledger):
            fmt = f"{count}H"
            order = [[i, x] for i, x in enumerate(read(free, fmt)) if x != i]
            shared = [[i, n] for i, n in enumerate(read(refs, f"{count}h")) if n]
            owners = []
            for t in range(32):
                pos = t * 0xB28 + ledger
                if tasks[pos:pos+count*2] == bytes(count*2):
                    continue
                for i, n in enumerate(unpack_from(f"<{count}h", tasks, pos)):
                    if n:
                        owners.append([t, i, n])
            return dict(used=read(used, "I")[0], order=order, refs=shared, ledger=owners, objects=[])

        strings = pool(128, 0x6A49E8, 0x6A4BEC, 0x6A4CEC, 0x828)
        tables = pool(256, 0x6A4DEC, 0x6A61F0, 0x6A63F0, 0x928)
        for i, ptr in enumerate(read(0x6A49EC, "128I")):
            if ptr and ptr != 0x481364:
                size = len(self.cstring(ptr))
                if size:
                    strings["objects"].append([i, size])
        for i in range(256):
            capacity, probe, size, step, ptr = read(0x6A4DF0 + i*20, "5I")
            require(step == 16 and size <= 4096, "unexpected original table")
            if not capacity and not probe and not size:
                continue
            cells = []
            if size:
                memory = self.cpu.mem_read(ptr, 12*size)
                for j in range(size):
                    tag, bits, key = unpack_from("<IIi", memory, j*12)
                    cells.append([key, tag, bits])
            tables["objects"].append([i, capacity, probe, cells])
        count = sum(self.read(ENGINE + 0x6A66C8, "<2I"))
        globals_ = []
        for i in range(count):
            a, b = self.read(GLOBALS + i*8, "<2I")
            if a or b:
                globals_.append([i, a, b])
        words = []
        for t in range(32):
            start = t * 0xB28
            if tasks[start+8:start+0x808] != bytes(2048):
                for i in range(256):
                    a, b = unpack_from("<2I", tasks, start+8+i*8)
                    if a or b:
                        words.append([t, i, a, b])
            a, b = unpack_from("<2I", tasks, start+0x814)
            if a or b:
                words.append([t, 256, a, b])
        row["references"] = dict(strings=strings, tables=tables, globals=globals_, words=words)
