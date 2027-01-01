"""Keep an image resident through repeated resets while replacing another."""
from collections import Counter
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory

from fixtures import Fixture, archive, card, compressed, frame_text, require, sample
from support import run, digest
from text_stage import rgb32

CANVAS = (640,480)
MONITOR = (960,720)
ROUNDS, REPEATS = 16,8
HALF = 4*REPEATS
STEPS = 2*HALF*ROUNDS + 1


def assets():
    return archive({key:compressed(card(w,h,0)) for key,w,h in
                    (("fixed",261,9), ("red",17,13), ("blue",9,15))})


def stage(rounds=ROUNDS):
    f = Fixture(mode=0).label("main").emit("init",0,0)
    f.call("WindowMode",0).call("GraphLoad",4,"art/fixed")
    for layer,slot,x,y in ((2,4,379,471),(3,5,87,56)):
        f.call("PrimSetSprt",layer,slot,x,y).call("PrimGroupIn",layer,0)
    f.push(0).emit("setglobal",0).label("loop")
    for mode in (0,1):
        name = f"mode{mode}"
        f.push(0).emit("setglobal",1).label(name)
        f.call("GraphLoad",5,"art/red").call("ThreadNext")
        f.call("GraphRGB",5,40,75,100).call("ThreadNext")
        f.call("GraphLoad",5,"art/blue").call("ThreadNext")
        f.call("GraphLoad",5,None)
        f.emit("global",1).push(1).emit("add").emit("setglobal",1)
        f.emit("global",1).push(REPEATS).emit("lt").emit("jz",name+"end")
        f.call("ThreadNext").emit("jmp",name)
        f.label(name+"end").call("WindowMode",1-mode).call("ThreadNext")
    f.emit("global",0).push(1).emit("add").emit("setglobal",0)
    f.emit("global",0).push(rounds).emit("lt").emit("jz","end").emit("jmp","loop")
    f.label("end").call("GraphLoad",4,None).call("ThreadNext")
    return f.emit("ret").finish()


def timeline(rounds=ROUNDS):
    return [sample(16,client=MONITOR if i//HALF%2 else CANVAS)
            for i in range(2*HALF*rounds+1)]


def predictions(model, rounds=ROUNDS, detail="--graph-pixels"):
    with TemporaryDirectory() as tmp:
        src = Path(tmp)/"cycle.hcb"
        data = src.with_suffix(".bin")
        src.write_bytes(stage(rounds))
        data.write_bytes(assets())
        return run(model,["sequence",src,"960x720",detail,"--bin","art",data],
                   stdin=frame_text(timeline(rounds)).encode())


def summary(rows):
    count = Counter()
    live = set()
    peak = last = 0
    for i,r in enumerate(rows):
        mode = i//HALF%2
        require(r["mode"] == mode and r["output"][:2] == list(MONITOR if mode else CANVAS),
                "reset on the wrong sweep")
        count.update(c[0] for c in r["calls"])
        for t in r.get("graph_updates",[]):
            ids = set(range(t["first"],t["first"]+(2 if t["slot"] == 4 else 1)))
            if t["action"] == "release":
                require(ids <= live,"release on a nonexistent binding")
                live -= ids
            elif t["action"] == "bgr":
                require(min(ids) > last,"stale trace identifier")
                last = max(ids)
                live |= ids
        peak = max(peak,len(live))
        textures = [c[1] for c in r["calls"] if c[0] == "texture"]
        if i+1 < len(rows):
            require({6,7} <= live and all(k in textures for k in live), "live tile missing")
    require(not live and count["present"] == len(rows), "incomplete stress loop")
    return dict(frames=len(rows),records=sum(count.values()),allocations=count["alloc"],
                resets=count["reset"],peak=peak,last_graph=last,draws=count["draw"],
                sha256=digest(rows))


@lru_cache(maxsize=5)
def expected(phase):
    """Compute a complete unscaled frame independently of texture handles."""
    pixels = {}
    def draw(x0,y0,w,h,tint=False):
        for y in range(h):
            for x in range(w):
                b,g,r = (3*x+y)&255,(x+7*y)&255,(255-x-y)&255
                if tint:
                    r,g = r*40//100,g*75//100
                pixels[(y0+y)*640+x0+x] = (b,g,r)
    if phase != 4:
        draw(379,471,261,9)
    if phase < 2:
        draw(87,56,17,13,phase==1)
    if phase == 2:
        draw(87,56,9,15)
    return rgb32(pixels,640*480)
