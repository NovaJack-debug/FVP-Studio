"""Execute the original file-to-texture path inside a persistent x86 draw test."""
from graph_oracle import GraphProbe, EBP, SLOTS, PARTS, TRACKS, PITCH, STRIDE
from layout import require
from unicorn import UC_HOOK_CODE
from oracle import ESP
from render_oracle import RenderReference
from resources_oracle import ResourceProbe, STORE

# Unlock sites distinguish initialization, file uploads and in-place updates.
OP = {0x424124: "clear", 0x428DBF: "bgr", 0x428F2C: "bgra",
      0x4289A5: "tint", 0x4298DA: "parts", 0x429B82: "parts", 0x429184: "thumbnail"}


class GraphTrace(GraphProbe):
    def __init__(self, r):
        super().__init__(r, {}, mounted=True)
        self.handles, self.owners = {}, {}
        self.events = []
        self.peak = self.reused = 0
        self.used = set()
        self.discarded = []
        r.cpu.hook_add(UC_HOOK_CODE, self.free_sheet, begin=0x42D859, end=0x42D859)

    def free_sheet(self, cpu, pc, size, _):
        # The memory-file shim handles the allocator call for an absent sheet.
        self.discarded.append(self.allocated.pop(self.r.word(cpu.reg_read(ESP))))

    def external(self, cpu, pc, size, _):
        r = self.r
        sp = cpu.reg_read(ESP)
        if pc == 0x428B41:
            _, w, h, _, usage, _, pool, out = r.read(sp, "<8I")
            # Restore and SaveData(13) can reach Allocate without GraphLoad.
            slot, remainder = divmod(cpu.reg_read(EBP) - SLOTS, 0x51C)
            require(not remainder and 0 <= slot < 4096, "unexpected graph receiver")
        if pc == 0x424181 or pc in OP:
            obj = r.word(sp)
            ident = self.handles[obj]
            action = OP.get(pc, "release")
            pixels = None if action == "release" else bytes(cpu.mem_read(self.live[obj], STRIDE))
            self.events.append((action, len(r.calls), self.owners[obj], ident, pixels))
            if pc == 0x424181:
                del self.handles[obj], self.owners[obj]
        super().external(cpu, pc, size, _)
        if pc == 0x428B41:
            obj = r.word(out)
            require(obj not in self.handles, "reallocated a live tile")
            # Handles in the normalized trace are monotonic even when the
            # allocator reuses the address of an earlier COM object.
            r.count += 1
            self.reused += int(obj in self.used)
            self.used.add(obj)
            self.handles[obj] = r.count
            self.owners[obj] = slot
            self.peak = max(self.peak, len(self.live))
            r.event("alloc", r.count, w, h, usage, pool)


class GraphRender(RenderReference):
    def __init__(self, image, mounts):
        super().__init__(image)
        self.mounts = mounts
        self.sweep_budget = 60000000
        self.restore_budget = self.sweep_budget  # includes re-reading compressed members

    trace_type = GraphTrace

    def graph_source(self):
        self.files = (self.mounted_mask.files if hasattr(self, "mounted_mask")
                      else ResourceProbe(self, self.mounts))
        self.files.restoring = []  # keep all successful reads, including replaced images
        self.graph = self.trace_type(self)
        self.cards = self.graph  # SaveData(13) validates the live thumbnail
        self.invoke(0x4227D0, TRACKS)
        for i in range(64):
            self.invoke(0x441C50, PARTS + i*0x34)

    def resource(self, address, surface=True):
        if not surface and hasattr(self, "graph") and address in self.graph.handles:
            return self.graph.handles[address]
        return super().resource(address, surface)

    def finish(self):
        g = self.graph
        require(not g.live and not g.handles and not g.owners and not g.allocated and not g.locks
                and not self.files.handles and not self.word(STORE), "live tile or transient resource")
        return self.files.restoring


def expected_tile(image, i, action):
    """Produce a full pitched BGRA tile, including transparent and untouched areas."""
    w, h = image["size"]
    tw,th = image.get("surface", (256,256))
    require(0 < tw <= 256 and 0 < th <= 256, "unexpected fixture texture")
    columns = (w+tw-1)//tw
    left, top = i%columns*tw, i//columns*th
    require(0 <= left < w and 0 <= top < h, "tile out of bounds")
    # The virtual allocation is always 256 rows. Verify unused bytes too.
    result = bytearray((bytes(4*tw)+b"\xcd"*(PITCH-4*tw))*th + b"\xcd"*(PITCH*(256-th)))
    if action != "clear":
        width = min(tw, w-left)
        data = bytes.fromhex(image["argb"])
        require(len(data) == w*h*4, "incomplete ARGB update")
        for y in range(min(th, h-top)):
            start = (left+(top+y)*w)*4
            row = data[start:start+4*width]
            for c in range(4):
                result[y*PITCH+c:y*PITCH+4*width:4] = row[3-c::4]
    return result
