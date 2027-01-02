"""Inspect the original x86 video filter's own slots. The outer DirectShow
base, mutex and device are test doubles. No Windows graph runs in this probe.
"""
from collections import Counter
from movie_oracle import RENDERER
from movie_surface_oracle import MovieSurface, SAMPLE, SCRATCH
from render_oracle import RenderReference, TABLE, OBJECTS, DEVICE
from oracle import UC_HOOK_CODE, EAX, ECX, EIP, ESP, require

RESULT = SCRATCH+0x88
HANDLE = 0x134
SLOTS = {"check":0xB0,"format":0x90,"sample":0xAC}


class Sink(MovieSurface):
    def com(self, method, sp):
        if method==8 and self.r.word(sp+4)==self.texture:
            self.r.calls_seen["texture_release"]+=1
            return self.r.ret(1)
        return super().com(method,sp)


class TypeReference(RenderReference):
    def __init__(self,image):
        super().__init__(image)
        self.calls,self.count = [],0
        self.calls_seen = Counter()
        self.film = Sink(self,DEVICE,TABLE,OBJECTS,(5,3),ready=False,upload=True)
        for site in (0x421B32,0x421B83,0x421C43,0x421C79,0x41A440,0x421EE0):
            self.cpu.hook_add(UC_HOOK_CODE,self.endpoint,begin=site,end=site)
        self.pack(RESULT,"<I",0xffffffff)
        self.invoke(0x421B20,RENDERER,DEVICE,RESULT)
        require(self.cpu.reg_read(EAX)==RENDERER and not self.word(RESULT) and
                self.word(RENDERER+0x160)==DEVICE and not self.word(RENDERER+0x164) and
                self.word(RENDERER+0x1a0)==HANDLE,"filter initialization")
        self.vtable = self.word(RENDERER)
        self.functions = {name:self.word(self.vtable+offset) for name,offset in SLOTS.items()}
        require(self.functions=={"check":0x421EE0,"format":0x421F50,"sample":0x421C90},"movie dispatch")

    def endpoint(self,cpu,pc,size,_):
        if pc in (0x41A440,0x421EE0):
            self.calls_seen["guid" if pc==0x41A440 else "check"]+=1
            return
        sp = cpu.reg_read(ESP)
        a,b,c,d = self.read(sp,"<4I")
        result = 0
        if pc==0x421B32:
            require(cpu.reg_read(ECX)==RENDERER and (b,c,d)==(0,0,RESULT),"base constructor")
            result,drop,name=RENDERER,4,"base"
        elif pc==0x421B83:
            require((a,b,c)==(0,0,0),"movie CreateMutex")
            result,drop,name=HANDLE,3,"create"
        elif pc==0x421C43:
            require(a==HANDLE,"movie CloseHandle")
            result,drop,name=1,1,"close"
        else:
            require(pc==0x421C79 and cpu.reg_read(ECX)==RENDERER,"base destructor")
            drop,name=0,"destroy"
        self.calls_seen[name]+=1
        self.regs([(EIP,pc+size),(ESP,sp+4*drop),(EAX,result)])

    def call_slot(self,key,arg):
        self.invoke(self.functions[key],RENDERER,arg)
        return self.cpu.reg_read(EAX)

    def inspect(self,raw):
        if raw is None:
            return self.call_slot("check",0)
        self.cpu.mem_write(SCRATCH,raw[:32])
        self.cpu.mem_write(SCRATCH+44,raw[32:])
        return self.call_slot("check",SCRATCH)

    def lifecycle(self,good):
        status = {"missing":self.call_slot("sample",0),"unbound":self.call_slot("sample",SAMPLE)}
        require(not self.inspect(good),"valid media type")
        status["format"] = self.call_slot("format",SCRATCH)
        status["sample"] = self.call_slot("sample",SAMPLE)
        require(status==dict(missing=0x80004003,unbound=0x8000ffff,format=0,sample=0),"sample status")
        require(self.read(RENDERER+0x19c,"<B")[0]==1 and self.calls[-1][-1]==851470,"sample delivered")
        self.invoke(0x421BE0,RENDERER)
        require(not self.word(RENDERER+0x164) and not self.word(RENDERER+0x1a0) and
                all(self.calls_seen[k]==1 for k in ("base","create","texture_release","close","destroy")),
                "filter release")
        return dict(table=self.vtable-0x400000,slots={k:[SLOTS[k],v-0x400000] for k,v in self.functions.items()},
                    status={k:f"0x{v:08X}" for k,v in status.items()},hits=dict(self.calls_seen))
