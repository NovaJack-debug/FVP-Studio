"""Observe the second name table in original HCB metadata, using generated names only."""
from unicorn import UC_HOOK_CODE
from oracle import Reference, ENGINE, ESP, ECX, EIP, EAX, HEAP, HCB, STACK, require

EXTRA = ENGINE + 0x6A66F8
END = 0x41A550


class DeclarationReference(Reference):
    declaration_probe = True

    def __init__(self, image):
        super().__init__(image)
        self.records, self.order = [], []
        self.items, self.buffers, self.released = [], [], []
        self.capacity, self.moves, self.copies = [], 0, 0
        self.next = HEAP + 0x60000
        self.invoke(0x433DD0)
        require(self.read(EXTRA,"<4I")== (0,0,0,32), "name table constructor")
        for site in (0x43915D,0x439176,0x433D90,0x433DB0,0x433DB9,0x434306,
                     0x43D507,0x433DF9):
            self.cpu.hook_add(UC_HOOK_CODE,self.runtime,begin=site,end=site)

    def invoke(self, start):
        self.regs([(ESP,STACK),(ECX,EXTRA)])
        self.pack(STACK,"<I",END)
        self.run(start,END,50000)

    def runtime(self, cpu, pc, size, _):
        sp = cpu.reg_read(ESP)
        a,b,n = self.read(sp,"<3I")
        value = 0
        if pc == 0x439176:
            require(cpu.reg_read(ECX)==EXTRA and a==self.items[-1],"name descriptor")
            ptr,tag,word = self.read(a,"<IiI")
            name = self.cstring(ptr)
            require(HCB <= ptr < HCB+0x8000 and name.isascii(),"name outside fixture")
            self.records.append([ptr-HCB,len(name),tag,word])
            return  # the sorted insert and lookup run in the pinned image
        if pc in (0x43915D,0x433D90):
            value = self.next
            if pc == 0x43915D:
                require(a==12,"declaration allocation")
                self.items.append(value)
            else:
                require(0<a<=4096 and a%128==0,"name buffer allocation")
                self.capacity.append(a//4)
                self.buffers.append(value)
            self.next += (a+15)&~15
            require(self.next<=HEAP+0x80000,"declaration heap")
        elif pc in (0x433DB0,0x434306):
            value = a
            if pc == 0x433DB0:
                require([b,a]==self.buffers[-2:] and n==4*self.capacity[-2],"name growth")
                self.copies += n
            else:
                require(a==b+4 and self.buffers[-1]<=b and
                        a+n<=self.buffers[-1]+self.capacity[-1]*4,"name shift")
                self.moves += n
            cpu.mem_write(a,bytes(cpu.mem_read(b,n)))
        elif pc == 0x43D507:
            self.released.append(self.items.index(a))
        else:
            require(a==self.buffers[-2 if pc==0x433DB9 else -1],"name vector release")
        self.regs([(EAX,value),(EIP,pc+size)])

    def finish(self):
        cap,count,data,grow = self.read(EXTRA,"<4I")
        require(grow==32 and cap==((count+31)//32)*32,"name capacity")
        self.order = [self.items.index(self.word(data+i*4)) for i in range(count)]
        self.invoke(0x43D4F0)
        require(self.order==self.released,"name table destruction order")
        return dict(records=self.records,order=self.order)
