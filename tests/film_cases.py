"""Original movie-layer scripts and uncompressed RGB24 test patterns."""
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from fixtures import Fixture
from support import digest, run, screen_args
from layout import require
from window_cases import Case, parent, child, idle, messages

SMALL, HD, UHD = (640,480), (1920,1080), (3840,2160)
DESKTOP = (2560,1600)


@dataclass(frozen=True)
class Clip:
    width: int
    height: int
    count: int
    seed: int = 0

    def frame(self, number):
        # Bottom-up B,G,R triplets. Distinct corners and alternating pixels
        # expose row order, channel swaps and unintended intermediate scaling.
        if not 0 <= number < self.count:
            raise ValueError("frame outside clip")
        w,h = self.width,self.height
        pad = b"\x9b"*((-3*w) & 3)
        stride = w*3+len(pad)
        data = bytearray(h*stride)
        rows = {}
        for y in range(h):
            key = (y >= h//2, y%4, y in (0,h-1))
            if key not in rows:
                row = bytearray(3*w)
                for x in range(w):
                    k = 2*int(key[0])+int(x >= w//2)
                    r,g,b = [(27,148,126),(235,114,59),(45,86,158),(234,184,53)][k]
                    variation = (11*x + 5*key[1] + 23*number + 7*self.seed) & 63
                    if x in (0,w-1) or key[2]:
                        r,g,b = (245,239,224) if (x+y+number)%2 else (11,41,47)
                    else:
                        r,g,b = (r+variation)%256,(g+number*41)%256,(b+17*(x%2)+self.seed)%256
                    row[x*3:x*3+3] = bytes((b,g,r))
                rows[key] = bytes(row)+pad
            pos = (h-1-y)*stride
            data[pos:pos+stride] = rows[key]
        return bytes(data)

    def raw(self):
        return b"".join(self.frame(i) for i in range(self.count))


@dataclass
class FilmCase(Case):
    clips: dict = None
    events: dict = None


def layer(canvas, loop=False, name="clip"):
    f = Fixture({SMALL:0, (1280,720):8, HD:14, UHD:17}[canvas],(8,12)).label("main").emit("init",0,0)
    f.call("PrimSetSprt",14,-2,0,0).call("PrimGroupIn",14,0)
    f.call("Movie", name, True if loop else None)
    return f


def observed(f):
    f.call("MovieState",0).emit("result").emit("setglobal",0)
    f.call("MovieState",1).emit("result").emit("setglobal",1)
    return f


def finish(f):
    f.label("observe")
    observed(f).call("ThreadNext").emit("jmp","observe")
    return f.finish()


def hold():
    f = layer(SMALL)
    for i in range(2,8):
        f.call("ThreadNext")
        observed(f)
        if i == 5:
            f.call("MovieStop")
        elif i == 6:
            f.call("Movie","clip",True)
    return finish(f)


def replace():
    f = layer(SMALL)
    f.call("ThreadNext").call("ThreadNext").call("Movie","absent",None)
    f.call("ThreadNext").call("SoundMasterVol",80).call("SoundTypeVol",1,75)
    f.call("Movie","other",True).call("ThreadNext").call("PrimSetXY",14,15,24)
    f.call("ThreadNext").call("PrimSetAlpha",14,139)
    f.call("ThreadNext").call("MovieStop").call("ThreadNext")
    f.call("Movie","clip",None)
    return finish(f)


def restore():
    f = layer(SMALL, True)
    f.call("ThreadNext").call("SaveCreate",3,62).call("ThreadNext")
    f.emit("result").emit("jz","reload")
    f.push(7).emit("setglobal",2)
    f.label("after")
    observed(f).call("ThreadNext").emit("jmp","after")
    f.label("reload").call("MovieStop").call("Load",62).emit("ret")
    return f.finish()


def display(canvas):
    f = layer(canvas,True)
    f.call("PrimSetWH",14,*canvas)
    return finish(f)


def uhd_case(canvas=HD):
    # Use a second presentation with no upload to show the pending first sample.
    steps = [idle(), child(15), parent(0x111,1), idle(), child(15),
             parent(0x111,1), idle(), child(15), idle(), ("quit",)]
    return FilmCase(steps, display(canvas), canvas, DESKTOP,
                    clips={"clip":Clip(*UHD,2)}, events={"clip":"1010201"})


def cases():
    paint = child(15)
    off,on = parent(28),parent(28,1)
    toggle = parent(0x104,13,0x20000001,"alt")
    quit_ = ("quit",)
    def small(script, steps, events=None, clips=None):
        return FilmCase(steps+[quit_],script,SMALL,(960,760),
                        clips=clips or {"clip":Clip(31,17,3)},events=events or {})

    return {
        "hold": small(hold(),[idle(),paint,paint,idle(),off,idle(),paint,on,idle(),toggle]+[idle()]*9,
                      {"clip":"010132"}),
        "replace": small(replace(),[idle(),paint,idle(),idle(),idle(),paint,idle(),idle(),paint,
                                    idle(),idle(),idle(),paint,idle()],
                         {"clip":"1012","other":"11021"},
                         {"clip":Clip(29,21,2),"other":Clip(42,13,2,7)}),
        "restore": small(restore(),[idle(),idle(),paint,idle(),paint,idle(),idle(),paint,idle(),idle()],
                         {"clip":"10132"}),
        "device": small(finish(layer(SMALL)),[idle(),idle(10,1,1,"lost","ok","ok"),
                        idle(10,1,1,"recover","ok","ok"),paint,idle(12,0,0,"ok","ok","lost"),
                        idle(18,5,1,"recover","ok","ok"),idle(),paint], {"clip":"100112"}),
        "automatic": small(finish(layer(SMALL,True)),[idle(),paint,idle(),paint,off,idle(),
                           paint,on,paint,idle(),idle(),paint],clips={"clip":Clip(32,15,3)}),
        "align": uhd_case(HD),
        "native": uhd_case(UHD),
    }


def prepare(folder, case):
    script = folder/"film.hcb"
    script.write_bytes(case.script)
    args = []
    for name,clip in case.clips.items():
        source = folder/(name+".bgr")
        source.write_bytes(clip.raw())
        args.extend(["--movie-rgb",name,f"{clip.width}x{clip.height}",source])
        if name in case.events:
            args.extend(["--movie-events",name,case.events[name]])
    return script, args


def predict(model,case):
    with TemporaryDirectory(prefix="fvp-film-") as tmp:
        script,opts = prepare(Path(tmp),case)
        args = ["pump",script,*screen_args((case.canvas,case.monitor)), "--graph-pixels",*opts]
        return run(model,args,stdin=messages(case.steps))


def predictions(model):
    return {key:predict(model,item) for key,item in cases().items()}


def summary(outputs):
    data = {}
    for name,case in cases().items():
        rows = outputs[name]
        require(len(rows)==len(case.steps),name+" row count")
        events = [c for r in rows for c in r["calls"]]
        uploaded = [c for c in events if c[0]=="movie_pixels"]
        count = lambda op: sum(c[0]==op for c in events)
        writes,loads = rows[-1]["checkpoint"][:2]
        stats = dict(steps=len(rows),sweeps=sum(r["state"][4] for r in rows),
                     records=len(events),presents=count("present"),resets=count("reset"),
                     writes=writes,loads=loads,textures=count("movie_texture"),samples=len(uploaded),
                     pixels=sum(c[2]*c[3] for c in uploaded),
                     uhd=sum(tuple(c[2:4])==UHD for c in uploaded),
                     completed=rows[-1]["film"][7],seeks=rows[-1]["film"][8])
        data[name] = dict(counts=stats,digest=digest(rows))
    total = {k:sum(item["counts"][k] for item in data.values()) for k in stats}
    return dict(cases=data,per_image=total)
