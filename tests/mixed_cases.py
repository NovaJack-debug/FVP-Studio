"""Interleaved text, images, masks and save restoration on synthetic inputs."""
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory

from fixtures import Fixture, archive, compressed, frame_text, sample
from support import run, screen_args
import graph_cases as g
import mask_cases as m
from reload_cases import load_option, FULL

FAMILY = "MS PGothic"
TICKS = (16, 16, 16, 16, 1, 3, 9, 23, 12, 1, 16, 16, 16, 16, 16, 16)
LOAD = (11, 27, 19, 37, 20, 38, 29, 16, 16)
CASES = (("small", 0, False), ("hd", 14, False), ("uhd", 17, False),
         ("load", 14, True), ("load_direct", 17, True))


def timeline(mode, save):
    return [sample(t, client=g.client(mode)) for t in (LOAD if save else TICKS)]


@lru_cache(maxsize=6)
def assets(mode, save):
    data = {name: compressed(g.raw(name)) for name in ("glass", "swap", "strip")}
    if not save:
        dims = g.CANVAS[mode]
        data["hard"] = compressed(m.header(dims)+m.plane(dims, "hard"))
    return archive(data)


def scene(mode=14, save=False):
    f = Fixture(mode=mode).label("main").emit("init",0,0)
    w,h = g.CANVAS[mode]
    f.call("WindowMode", int(mode != 17))
    f.call("ColorSet",1,240,252,255,255).call("ColorSet",2,42,102,223,210)
    f.call("ColorSet",3,6,27,62,255).call("PrimSetTile",1,3,0,0,w,h)
    f.call("PrimGroupIn",1,0)
    f.call("TextBuff",4,241,87).call("TextSize",4,24,10)
    f.call("TextColor",4,1,2,3).call("TextOutSize",4,1,1)
    f.call("GraphLoad",3,"art/glass").call("TextPrint",4,"A[bc|XY] D")
    f.call("PrimSetSprt",5,3,69,48).call("PrimGroupIn",5,0)
    f.call("PrimSetText",20,4,92,70).call("PrimGroupIn",20,0)
    f.call("TextBuff",1,93,37).call("TextPrint",1,"C")
    f.call("PrimSetText",21,1,93,126).call("PrimGroupIn",21,0)
    f.call("ThreadNext")
    if save:
        f.call("SaveCreate",3,53).call("ThreadNext")
        f.emit("result").emit("jz","change")
        f.call("ThreadNext").call("TextPrint",1,"X").call("ThreadNext")
        f.call("TextClear",4).call("ThreadNext")
        f.call("TextPrint",4,"Y").call("ThreadNext")
        f.call("GraphLoad",3,None).call("ThreadNext").call("ThreadNext").emit("ret")
        f.label("change").call("TextBuff",4,120,92).call("TextPrint",4,"Lost")
        f.call("TextBuff",2,87,31).call("TextPrint",2,"Extra")
        f.call("GraphLoad",3,"art/swap").call("Load",53)
        return f.emit("ret").finish()
    # Same dimensions still get new storage. The final TextBuff in this sweep
    # replaces a canvas that will never have reached BeginScene.
    f.call("TextBuff",4,241,87).call("GraphLoad",3,"art/swap")
    f.call("TextPrint",4,"Rebuild").call("ThreadNext")
    f.call("TextClear",1).call("TextRepaint").call("ThreadNext")
    f.call("TextBuff",1,230,51).call("TextPrint",1,"Discarded")
    f.call("GraphLoad",3,"art/glass").call("TextBuff",1,125,60)
    f.call("TextPrint",1,"Kept").call("ThreadNext")
    f.call("TextClear",4).call("TextSpeed",4,1000).call("TextPrint",4,"AB")
    f.call("TextSpeed",4,0).call("TextRepaint").call("ThreadNext")
    f.call("TextPrint",1,"+").call("Dissolve",32,"art/hard",None,None,None,None,None)
    f.call("PartsAssign",1,3).call("PartsLoad",1,"art/strip").call("PartsSelect",1,1)
    f.call("TextClear",4).call("TextPrint",4,"Transition").call("ThreadNext")
    f.call("GraphRGB",3,45,130,150).call("ThreadNext")
    f.call("PartsSelect",1,2).call("TextClear",1).call("ThreadNext")
    f.call("TextPrint",1,"End").call("ThreadNext")
    f.call("PartsLoad",1,None).call("GraphLoad",3,None).call("ThreadNext")
    return f.call("ThreadNext").call("ThreadNext").call("ThreadNext").emit("ret").finish()


def execute(model, mode=14, save=False, family=None, detail="--graph-pixels", adapter=None,
            timing=FULL):
    with TemporaryDirectory() as tmp:
        src, file = (Path(tmp)/f"mixed.{suffix}" for suffix in ("hcb","bin"))
        src.write_bytes(scene(mode,save))
        file.write_bytes(assets(mode,save))
        options = [x for x in (detail,adapter,"font="+family if family else None,
                                load_option(timing) if save else None) if x]
        return run(model, ["sequence",src,*screen_args([g.client(mode)]),"studio",*options,
                           "--bin","art",file], stdin=frame_text(timeline(mode,save)).encode())
