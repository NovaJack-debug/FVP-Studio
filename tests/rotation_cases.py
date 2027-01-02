"""A self-contained, four-tile dial and an interrupted 9th HCB thread."""
from functools import lru_cache
from pathlib import Path
import struct
from tempfile import TemporaryDirectory

from fixtures import Fixture, archive, compressed, frame_text, sample
from graph_cases import CANVAS,client
from support import run
from thread_cases import entry

LAYER, SLOT = 5, 62
PIVOT = (132,140)
SIZE = (320,280)
TICKS = (25,25,25,25, 17,29,13, 25,25, 17,29,13, 41,11,33,43,25,38,17,11,20,12,30,15)
STYLES = ("nil","inside")


def timeline():
    return [sample(t) for t in TICKS]


@lru_cache(maxsize=2)
def dial(alternate=False):
    """BGRA pointer, off-centre bearing and rings, crossing both 256-px seams."""
    w,h = SIZE
    data = bytearray(struct.pack("<4sHHhhhh4xh10x", b"NVSG",1,1,w,h,0,0,1))
    for y in range(h):
        for x in range(w):
            u,v = x-PIVOT[0], y-PIVOT[1]
            r = u*u+v*v
            edge = min(x,y,w-1-x,h-1-y)
            rgb = (25,56,91)
            if edge < 3 or (edge < 7 and (x+y)%2):
                rgb = (52,184,196)
            elif x%20==0 or y%20==0:
                rgb = (35,74,106)
            if 96**2 < r <= 100**2 or 118**2 < r <= 120**2:
                rgb = (50,203,175)
            if (u in (-1,0) and abs(v)<130) or (v in (-1,0) and abs(u)<129):
                rgb = (202,239,237)
            if (0<=u<=135 and abs(v)<9) or (117<=u<=171 and abs(v)<=((171-u)*2)//3):
                rgb = (253,169,52)
            if r<=16**2:
                rgb = (247,249,250) if r>=9**2 else (237,94,76)
            if alternate:
                rgb = (rgb[2],rgb[0],rgb[1])
            data.extend((*reversed(rgb),255))
    return bytes(data)


@lru_cache(maxsize=1)
def assets():
    return archive({"dial":compressed(dial()), "swap":compressed(dial(True))})


def script(mode=14, style="valid", reference=False):
    """Use a deliberately shifted second layout for the optional reference."""
    w,h = CANVAS[mode]
    factor = 2 if mode==14 else 1
    f = Fixture(mode=mode, counts=(8,0))
    f.label("unused").emit("init",0,0).label("literal")
    f.push("other" if reference else "x"*28).emit("setglobal",6).label("nil").push(None).emit("retv")
    f.label("main").emit("init",0,0).call("WindowMode",int(mode!=17))
    f.call("ColorSet",1,11,26,49,255).call("PrimSetTile",1,1,0,0,w,h).call("PrimGroupIn",1,0)
    f.call("GraphLoad",3,"art/dial")
    x,y = w//2-PIVOT[0],h//2-PIVOT[1]
    f.call("PrimSetSprt",LAYER,3,x,y).call("PrimSetOP",LAYER,*PIVOT)
    f.call("PrimSetRS",LAYER,0,1000//factor).call("PrimGroupIn",LAYER,0)
    f.emit("i8",9).label("launch")
    entry(f,"turn").emit("sys","ThreadStart")
    for _ in range(3):
        f.call("ThreadNext")
    f.call("SaveCreate",3,SLOT).call("ThreadNext").emit("result").emit("jz","change")
    for _ in range(13):
        f.call("ThreadNext")
    f.call("GraphLoad",3,None).call("ThreadNext").emit("ret")
    f.label("change").call("ThreadNext").call("ThreadNext").call("ThreadNext")
    f.call("ThreadExit",9).call("MotionMoveRStop",LAYER)
    f.call("PrimSetRS",LAYER,0,1000//factor).call("PrimSetXY",LAYER,x+250//factor,y)
    f.call("GraphLoad",3,"art/swap").call("ThreadNext").call("Load",SLOT).emit("ret")
    f.label("turn").emit("init",0,1).push(LAYER).emit("setlocal",0)
    for start,end,duration,curve in [(0,1800,200,1),(1800,-900,150,4),(-900,0,40,3)]:
        f.emit("local",0).push(start).push(end).push(duration).push(curve).push(None)
        f.push(True).push(None).emit("call","rotate")
    f.emit("ret")
    f.label("rotate").emit("init",8,0)
    for arg in range(-9,-3):
        f.emit("local",arg)
    f.emit("sys","MotionMoveR").emit("local",-3).emit("jz","done")
    f.label("wait").emit("local",-9).emit("sys","MotionMoveRTest").emit("result")
    f.emit("jz","done").call("ThreadNext").emit("jmp","wait")
    f.label("done").emit("local",-2).emit("retv")
    data = bytearray(f.finish())
    if not reference and style in STYLES:
        target = f.labels["nil"] if style=="nil" else f.labels["literal"]+29
        struct.pack_into("<I",data,f.labels["launch"]+1,target)
    return bytes(data)


def execute(model,mode=14,style="valid",align=False,pixels=True,samples=None,uhd_preview=False):
    with TemporaryDirectory() as temp:
        folder=Path(temp)
        main,ref,art=[folder/filename for filename in ("dial.hcb","ref.hcb","art.bin")]
        main.write_bytes(script(mode,style))
        art.write_bytes(assets())
        cmd = ["sequence",main,"%dx%d"%client(mode),"studio","--watch-layer=5",
               "--graph-pixels" if pixels else "--graph-updates","--bin","art",art]
        if style in STYLES:
            ref.write_bytes(script(mode,reference=True))
            cmd.extend(["--thread-reference",ref])
        if align:
            cmd.append("align-2x")
        if uhd_preview:
            cmd.append("--uhd-preview")
        return run(model,cmd,stdin=frame_text(samples or timeline()).encode("ascii"))

def export_slot(model,mode):
    from slot_cases import binary
    with TemporaryDirectory() as temp:
        main,art = Path(temp)/"dial.hcb",Path(temp)/"art.bin"
        main.write_bytes(script(mode))
        art.write_bytes(assets())
        return binary(model,["slot-export",main,SLOT,"--bin","art",art],
                      frame_text(timeline()[:4]).encode("ascii"))

def timeline_data(rows):
    def item(watch):
        track = watch["rotation"]
        worker = next((t for t in watch["threads"] if t["id"]==9),None)
        return dict(angle=watch["angle"],elapsed=track and track["elapsed"],
                    duration=track and track["duration"],curve=track and track["curve"],
                    thread=worker and worker["pc"],stack=worker and worker["sp"],
                    x=watch["position"][0])
    return [dict(ticks=t,**item(row["watch"]),
                 **({"restored":item(row["after_load"])} if "after_load" in row else {}))
            for t,row in zip(TICKS,rows,strict=True)]
