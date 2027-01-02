"""Observe the original window loop with a separately scheduled RGB24 producer.

The x86 window stack stays live across the synthetic DirectShow callback.
Only generated frames are submitted. The OS, COM and GPU endpoints are in memory.
"""
from collections import Counter

from idle_oracle import InteractiveReference
from movie_surface_oracle import FORMAT, MovieSurface
from movie_oracle import OBJ, RENDERER
from render_oracle import TABLE, DEVICE, OBJECTS, RETURN
from oracle import EAX, ECX, ESP, EIP, RW, UC_HOOK_CODE, require

SAMPLE_STACK = 0x6E08000
DRAW = 0x42A6C0


class FilmReference(InteractiveReference):
    step_budget = None

    def __init__(self, image, case):
        super().__init__(image, case)
        self.clips = {}
        self.auto = set()
        for name, clip in case.clips.items():
            key = ("root/"+name).replace("/", "\\").encode("ascii")
            self.movie.events[key] = case.events.get(name,"0")
            if name not in case.events:
                self.auto.add(key)
            self.clips[key] = clip
        # Set the real dimensions before every new SetMediaType call.
        self.surface = MovieSurface(self, DEVICE, TABLE, OBJECTS, (1,1))
        self.cpu.mem_map(SAMPLE_STACK-0x8000, 0x10000, RW)
        self.preparing = self.enter_draw = self.pending = False
        self.frame_index = self.checked = 0
        self.hits = Counter()
        for site in (DRAW, 0x42C4B0, 0x422260, 0x42228F, 0x4222B7, 0x4222D7, 0x421C90, 0x421F50):
            self.cpu.hook_add(UC_HOOK_CODE, self.at_draw, begin=site, end=site)

    def at_draw(self, cpu, pc, size, _):
        if pc == DRAW and self.enter_draw:
            # Yield just before the scene starts, including BeginPaint draws.
            self.enter_draw, self.pending = False, True
            cpu.reg_write(EIP, RETURN)
            return
        self.hits[pc] += 1

    def invoke(self, start, this, *args, stop=RETURN, limit=20000):
        if not getattr(self, "preparing", False):
            return super().invoke(start, this, *args, stop=stop, limit=limit)
        self.pack(SAMPLE_STACK, f"<{len(args)+1}I", RETURN, *args)
        self.regs([(ESP,SAMPLE_STACK), (ECX,this)])
        super().run(start, stop, limit)
        require(self.cpu.reg_read(ESP) == SAMPLE_STACK+4*(len(args)+1), "movie callback stack")
        return self.cpu.reg_read(EAX)&255

    def supply(self):
        film = self.surface
        if not self.word(OBJ+0x1C):
            self.frame_index = 0
            film.prepare(synthetic_arrival=False)
            return
        path = self.cstring(self.word(OBJ+0x20))
        clip = self.clips[path]
        if film.generation != self.movie.starts:
            self.frame_index = 0
            film.width, film.height = clip.width, clip.height
            film.pitch = clip.width*4+12
            film.stride = (clip.width*3+3)&~3
            self.pack(FORMAT+0x34,"<ii",clip.width,clip.height)
        if path in self.auto:
            playing = self.read(OBJ+0x25,"<B")[0]
            event = 1 if self.frame_index < clip.count else 2
            self.movie.pattern = str(event if playing else 0)
        film.upload = self.movie.pattern[:1] in ("1","3")
        if film.upload:
            film.input = clip.frame(self.frame_index)
            if len(film.input) > film.source_limit:
                film.reserve_uhd()
            require(len(film.input) == film.stride*film.height <= film.source_limit, "movie test sample size")
            self.cpu.mem_write(film.source, film.input)
            self.frame_index += 1
            self.checked += film.width*film.height
        film.prepare(synthetic_arrival=False)
        # Only the real sample upload sets the latch. EC_COMPLETE is a
        # separate event, including when there is no new IMediaSample.
        require(self.read(RENDERER+0x19C,"<B")[0] == int(bool(self.frame_index) or
                self.read(OBJ+0x24,"<B")[0]), "received latch did not survive poll")

    def run(self, start, stop, limit=10000):
        super().run(start, stop, limit)
        if not getattr(self, "pending", False):
            return
        self.pending = False
        saved = self.cpu.context_save()
        self.preparing = True
        self.film = self.surface
        try:
            self.supply()
        finally:
            self.preparing = False
            del self.film
            self.cpu.context_restore(saved)
        super().run(DRAW, stop, limit)

    def step(self, row):
        self.enter_draw = True
        before = self.movie.seeks
        result = super().step(row)
        if self.movie.seeks != before or self.movie.starts != self.surface.generation:
            self.frame_index = 0
        attached = int(bool(self.word(OBJ+0x1C)))
        result["film"] = [*self.read(OBJ+0x24, "<3B"), attached,
                          self.movie.requests, self.movie.starts, self.movie.stops, self.movie.completed,
                          self.movie.seeks, self.movie.volume, self.frame_index if attached else 0]
        return result
