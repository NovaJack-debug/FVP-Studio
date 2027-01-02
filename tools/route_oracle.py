"""Check the original startup loop and the subsequent script dispatches."""
import struct

from layout import BASE, require
from oracle import ECX, ESP, ENGINE, HCB, THREAD, UC_HOOK_CODE
from pool_oracle import PoolReference


def direct_starts(image):
    """Relative direct transfers in .text. Excludes register and memory calls."""
    base,raw = image.sections[".text"]
    result=[]
    for i,b in enumerate(raw[:-4]):
        if b in (0xE8,0xE9) and base+i+5+struct.unpack_from("<i",raw,i+1)[0]==BASE+0x453F0:
            result.append(dict(at=base+i-BASE,kind="call" if b==0xE8 else "jump"))
    return result


class Routes(PoolReference):
    def start_thread(self,entry):
        self.initialized = []
        self.launches = []
        for pc in (0x4454E0,0x4453F0):
            self.cpu.hook_add(UC_HOOK_CODE,self.observe,begin=pc,end=pc)
        super().start_thread(entry)
        require(self.initialized==list(range(32)) and self.launches==[[0x40F6C,0,entry]],
                "wrong initial thread slot")
        argc = self.read(HCB+entry+1,"<B")[0]
        for i in range(32):
            task=THREAD+0xB28*i
            pc,sp,bp=self.read(task+0x81C,"<III")
            require((pc,sp,bp)==((entry,argc,0) if i==0 else (0,0,0)),
                    "unexpected starting register set")

    def observe(self,cpu,pc,size,_):
        address = cpu.reg_read(ECX)
        index,extra = divmod(address-THREAD,0xB28)
        require(not extra and 0<=index<32,"unexpected thread pointer")
        sp = cpu.reg_read(ESP)
        if pc==0x4454E0:
            require(self.word(sp)==BASE+0x40F58 and self.word(sp+4)==ENGINE,"initialization origin")
            self.initialized.append(index)
        else:
            self.launches.append([self.word(sp)-5-BASE,index,self.word(sp+4)])
