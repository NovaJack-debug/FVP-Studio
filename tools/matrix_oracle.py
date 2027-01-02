"""Collect the exact five D3DX call shapes made by the pinned x86 FVP renderer.

No executable code or pointer leaves the isolated process. Replay the numerical
arguments on an independent library and require the same results, in order.
"""
from collections import Counter
from hashlib import sha256
from struct import pack, unpack

from layout import require
from oracle import ESP, FPCW, STACK, Reference


def angles(image):
    """Run the fild / fdiv / fmul / fstp sequence for every signed angle."""
    r = Reference(image)
    require(image.unpack(0x45D778,"<d")==(3600.,) and
            image.unpack(0x472E20,"<d")==(3.1415927410125732,), "rotation constants")
    r.regs([(ESP,STACK),(FPCW,0x7F)])
    out = bytearray()
    for angle in range(-32768,32768):
        r.pack(STACK+16,"<i",angle)
        r.run(0x42B1DE,0x42B1F2,8)
        out.extend(r.cpu.mem_read(STACK+16,4))
    return bytes(out)


class MatrixLog:
    def __init__(self):
        self.data = bytearray()
        self.replies = []
        self.counts = Counter()

    def record(self, fn, values, result, at):
        require(len(self.replies)<1000000,"matrix log limit")
        self.data.extend(fn)
        self.data.extend(values)
        self.counts[fn.decode("ascii")] += 1
        self.replies.append((at,fn,result))

    def verify(self, response, strict=True):
        offset, changed, worst = 0, Counter(), 0.
        expected = sha256()
        actual = sha256()
        for pc,fn,out in self.replies:
            native = response[offset:offset+len(out)]
            require(len(out)==len(native),"truncated D3DX output")
            expected.update(out)
            actual.update(native)
            if native!=out:
                spec = "<4f" if fn==b"V" else "<16f"
                error = max(abs(a-b) for a,b in zip(unpack(spec,out),unpack(spec,native)))
                if strict:
                    raise ValueError(f"{fn!r} at {pc:#x} expected {unpack(spec,out)}, got {unpack(spec,native)}")
                changed[fn.decode("ascii")]+=1
                worst = max(worst,error)
            offset += len(out)
        require(offset==len(response),"excess D3DX output")
        return dict(operations=dict(sorted(self.counts.items())),bytes=offset,
                    different=dict(sorted(changed.items())),peak=worst,
                    expected=expected.hexdigest(),actual=actual.hexdigest())


class MatrixCalls:
    """Mixin for RenderReference and the Graph/Save integration probes."""
    def external(self,cpu,pc,size,name):
        if name in ("Direct3DCreate9","D3DXCreateTexture"):
            return super().external(cpu,pc,size,name)
        sp = cpu.reg_read(ESP)
        at = self.word(sp)-5
        a,b,c,d = self.read(sp+4,"<4I")
        if name=="D3DXVec2Transform":
            fn,values = b"V", bytes(cpu.mem_read(b,8))+bytes(cpu.mem_read(c,64))
        elif name=="D3DXMatrixRotationZ":
            fn,values = b"R", pack("<I",b)
        elif name=="D3DXMatrixMultiply":
            require(a==b, "unexpected D3DX matrix alias")
            fn,values = b"M", bytes(cpu.mem_read(b,64))+bytes(cpu.mem_read(c,64))
        else:
            fn = {"D3DXMatrixScaling":b"S","D3DXMatrixTranslation":b"T"}[name]
            values = pack("<III",b,c,d)
        super().external(cpu,pc,size,name)
        self.matrix_log.record(fn,values,bytes(cpu.mem_read(a,16 if fn==b"V" else 64)),at)
