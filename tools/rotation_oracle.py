"""Observe normal drawing at Video::BeginScene and the slot restore boundary."""
from struct import unpack_from
from unicorn import UC_HOOK_CODE
from graph_render_oracle import GraphRender
from layout import require
from matrix_oracle import MatrixCalls,MatrixLog
from oracle import ENGINE, THREAD


class RotationRender(MatrixCalls,GraphRender):
    def __init__(self,image,mounts,index):
        super().__init__(image,mounts)
        self.index = index
        self.matrix_log = MatrixLog()
        self.draws = []
        self.cpu.hook_add(UC_HOOK_CODE,self.begin,begin=0x42A6C0,end=0x42A6C0)

    def begin(self,cpu,pc,size,_):
        self.draws.append(self.observe())

    def observe(self):
        base = ENGINE+0x61DD64+0x34*self.index
        x,y,u,v,a,sx,sy = self.read(base+0x14,"<hh8x5h")
        pool = self.cpu.mem_read(ENGINE+0x679A5C,0x3408)
        rotation = None
        for i in range(512):
            at = 4+i*24
            if not pool[at+4]:
                continue
            curve,resist,layer,start,end,elapsed,duration = unpack_from("<BB2xhhh2xii",pool,at+4)
            if layer!=self.index:
                continue
            require(rotation is None,"duplicate angle track")
            rotation = dict(curve=curve, resist_skip=bool(resist), to=end,
                            elapsed=elapsed, duration=duration, **{"from":start})
        threads = []
        for i in range(32):
            state,pc,sp,bp = self.read(THREAD+0xB28*i+0x808,"<I16xIII")
            if state:
                threads.append(dict(id=i,state=state,pc=pc,sp=sp,bp=bp))
        return dict(id=self.index, position=[x,y], pivot=[u,v], angle=a, scale=[sx,sy],
                    rotation=rotation,threads=threads)
