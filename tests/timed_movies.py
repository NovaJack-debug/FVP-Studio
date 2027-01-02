"""A deterministic 10 fps clock with direct presents, skipped samples and seeks."""
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from film_cases import Clip, FilmCase, SMALL, layer, finish, idle, child, parent
from layout import require
from support import run, digest, screen_args
from window_cases import messages

TIMES = [i*1000000 for i in range(13)]  # 12 starts followed by the duration


@dataclass(frozen=True)
class Decoded:
    data: bytes
    width: int = 160
    height: int = 96
    count: int = 12

    def frame(self,index):
        n = self.width*self.height*3
        require(0<=index<self.count and len(self.data)==self.count*n,"WMV fixture layout")
        return self.data[n*index:n*(index+1)]

    def raw(self):
        return self.data


@dataclass(frozen=True)
class Draw:
    ms: int
    indices: tuple
    end: bool
    visible: int | None


def plan(clip,loop):
    paint,off,on = child(15),parent(28),parent(28,1)
    if loop:
        steps = [idle(20),paint,idle(330),paint,off,idle(470),paint,on,idle(380),paint,
                 idle(30),paint,idle(70),paint,idle(100),paint]
    else:
        steps = [idle(40),paint,idle(59),paint,idle(1),paint]+[idle(100),paint]*10+[
            idle(99),paint,idle(1),paint,idle(20)]
    draws,front,live,ended = [],True,None,False
    now,received=0,0
    for s in steps:
        if s==off:
            front=False
        elif s==on:
            front=True
        if s==paint or s[0]=="idle" and front:
            # Independent integer-ms reference for the fixture's 100 ms frames.
            want = min(now//100+1,12)
            offered = tuple(range(received,want)) if not ended else ()
            complete = now>=1200 and not ended
            ready = live is not None
            if offered:
                live=offered[-1]
            draws.append(Draw(now,offered,complete,live if ready else None))
            received=want
            if complete:
                if loop:
                    now=received=0
                else:
                    ended=True
        if s[0]=="idle":
            now+=s[1]
    flags = "".join(str(int(bool(d.indices))+2*int(d.end)) for d in draws)
    case = FilmCase(steps+[("quit",)],finish(layer(SMALL,loop)),SMALL,(960,760),
                    clips={"clip":clip},events={"clip":flags})
    return case,draws


def cases(clip=None):
    clip = clip or Clip(31,17,12,1)
    return {key:plan(clip,key=="skip") for key in ("pace","skip")}


def prepare(path,case,wmv=None):
    script = path/"clock.hcb"
    script.write_bytes(case.script)
    if wmv is not None:
        return script,["--movie-wmv","clip",wmv]
    raw,stamps = path/"clock.bin",path/"clock.frames"
    clip = case.clips["clip"]
    raw.write_bytes(clip.raw())
    stamps.write_text(" ".join(map(str,TIMES)),encoding="ascii")
    return script,["--movie-rgb","clip",f"{clip.width}x{clip.height}",raw,"--movie-times","clip",stamps]


def validate(case,draws,rows):
    require(len(rows)==len(case.steps),"clock steps")
    frames=[r for r in rows if any(c[0]=="present" for c in r["calls"])]
    end=pos=0
    for i,(r,d) in enumerate(zip(frames,draws,strict=True),1):
        writes=[c for c in r["calls"] if c[0]=="movie_pixels"]
        require(len(writes)==int(bool(d.indices)),f"clock upload {i}")
        if d.indices:
            pos=d.indices[-1]+1
        if d.end:
            end+=1
            if r["film"][2]:
                pos=0
        require(r["film"][-1]==pos and r["film"][7]==end,"clock cursor")
        require((["texture",6] in r["calls"])==(d.visible is not None),"visibility")
    return frames


def predict(model,case,draws,wmv=None):
    with TemporaryDirectory(prefix="clock-") as tmp:
        source,options=prepare(Path(tmp),case,wmv)
        rows=run(model,["pump",source,*screen_args((case.canvas,case.monitor)),"--graph-pixels",*options],
                 stdin=messages(case.steps))
        validate(case,draws,rows)
        return rows


def summary(draws,rows):
    return dict(steps=len(rows),frames=len(draws),samples=sum(len(d.indices) for d in draws),
                uploads=sum(bool(d.indices) for d in draws),records=sum(len(r["calls"]) for r in rows),
                ends=rows[-1]["film"][7],seeks=rows[-1]["film"][8],digest=digest(rows),
                clock=[d.ms for d in draws],visible=[d.visible for d in draws])


def play_once():
    f = layer(SMALL,False)
    f.label("poll").call("ThreadNext").call("MovieState",1)
    f.emit("result").emit("jz","poll")
    return f.call("MovieStop").emit("ret").finish()
