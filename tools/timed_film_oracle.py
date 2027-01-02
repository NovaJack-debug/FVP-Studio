"""Supply every due sample before the scene starts on the same x86 instance."""
from film_oracle import FilmReference
from movie_oracle import RENDERER
from movie_surface_oracle import SCRATCH, SAMPLE, FORMAT
from oracle import EAX, require


class TimedReference(FilmReference):
    def __init__(self, image, case, draws, good):
        super().__init__(image,case)
        self.draws,self.index = draws,0
        self.clip = case.clips["clip"]
        self.overwritten = 0
        self.cpu.mem_write(SCRATCH,good[:32])
        self.cpu.mem_write(SCRATCH+44,good[32:])
        self.pack(SCRATCH+64,"<I",88)
        self.pack(FORMAT+40,"<q",1000000)
        self.pack(FORMAT+48,"<IiiHHII",40,self.clip.width,self.clip.height,
                  1,24,0,((self.clip.width*3+3)&~3)*self.clip.height)

    def supply(self):
        draw=self.draws[self.index]
        self.index+=1
        if self.index==1:
            self.invoke(0x421EE0,RENDERER,SCRATCH)
            require(self.cpu.reg_read(EAX)==0,"RGB24 media type")
        if draw.indices:
            require(draw.indices[0]==self.frame_index,"unexpected first sample")
        for index in draw.indices[:-1]:
            surface=self.surface
            require(surface.texture and self.frame_index==index,"movie append order")
            surface.upload=True
            surface.input=self.clip.frame(index)
            self.cpu.mem_write(surface.source,surface.input)
            self.invoke(0x421C90,RENDERER,SAMPLE,limit=None)
            require(self.cpu.reg_read(EAX)==0,"back-to-back RGB24 samples")
            self.frame_index+=1
            self.checked+=self.clip.width*self.clip.height
        super().supply()

    def step(self,row):
        before=self.index
        result=super().step(row)
        writes=[j for j,c in enumerate(result["calls"]) if c[0]=="movie_pixels"]
        due=len(self.draws[before].indices) if before<self.index else 0
        require(len(writes)==due,"sample callback count")
        if len(writes)>1:
            # The model coalesces overwritten samples into one upload. Prove
            # that no draw intervened. MovieSurface already checked each RGB row.
            require(writes==list(range(writes[0],writes[-1]+1)),"draw between callbacks")
            self.overwritten+=len(writes)-1
            del result["calls"][writes[0]:writes[-1]]
        return result
