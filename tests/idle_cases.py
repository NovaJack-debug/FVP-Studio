"""Snapshots, input messages and device changes in the same outer loop."""
from pathlib import Path
from tempfile import TemporaryDirectory

from fixtures import Fixture, card, compressed, archive
from support import run, screen_args, digest, require
from window_cases import Case, parent, child, idle, messages

CANVAS, DESKTOP = (640,480), (960,760)


def resources():
    return (("--bin","art",archive({"first":compressed(card(261,72)),
                                     "other":compressed(card(31,19,0))})),)


def scene(images=False, text=False, save=True, revert=True):
    f = Fixture(0,(8,32)).label("main").emit("init",0,0)
    f.call("ColorSet",1,247,253,253,255).call("ColorSet",2,34,89,152,255)
    f.call("PrimSetTile",1,2,30,60,212,120).call("PrimGroupIn",1,0)
    f.call("TimerSet",0,100000).push(0).emit("setglobal",0)
    if not revert:
        f.call("WindowMode",5)
    if images:
        f.call("GraphLoad",7,"art/first").call("PrimSetSprt",2,7,42,100).call("PrimGroupIn",2,0)
    if text:
        f.call("TextBuff",5,191,60).call("TextPrint",5,"Before")
        f.call("PrimSetText",3,5,48,74).call("PrimGroupIn",3,0)
    f.call("ThreadNext")
    if save:
        f.call("SaveCreate",3,51).call("ThreadNext").emit("result").emit("jz","change")
    f.label("resumed")
    if text:
        f.call("TextPrint",5,"!")
    f.label("again").emit("global",0).push(1).emit("add").emit("setglobal",0)
    f.push(1).emit("global",0).push(97).emit("sys","PrimSetXY")
    for i,(name,*args) in enumerate((("InputGetWheel",),("InputGetCursIn",),("InputGetRepeat",),
            ("InputGetState",),("TimerGet",0,None),("ExitMode",0),("WindowMode",2)),1):
        f.call(name,*args).emit("result").emit("setglobal",i)
    f.call("ThreadNext").emit("jmp","again")
    if save:
        f.label("change")
        if images:
            f.call("GraphLoad",7,"art/other")
        if text:
            f.call("TextBuff",5,241,81).call("TextPrint",5,"Discard")
            f.call("TextBuff",6,65,52).call("TextPrint",6,"Later")
        f.call("Load",51).emit("ret")
    return f.finish()


def timed(ms, x, y, saved=0, baseline=0):
    return idle(ms,x,y,"time",saved,baseline)


def write_sample(kind):
    f = Fixture(0,(8,32)).label("main").emit("init",0,0)
    f.call("TimerSet",0,100000)
    f.call("PrimSetTile",1,1,5,6,20,21).call("PrimGroupIn",1,0)
    f.call("ThreadNext")
    if kind == "resize":
        f.call("SaveThumbSize",130,96).call("SaveThumbSize",130,96)
    if kind == "resource":
        f.call("GraphLoad",7,"art/first")
    f.call("SaveCreate",3,None if kind == "defer" else 51).call("ThreadNext")
    if kind == "defer":
        f.call("SaveWrite",51)
    if kind == "resize":
        f.call("SaveThumbSize",96,72)
    f.label("repeat").call("TimerGet",0,None).emit("result").emit("setglobal",0)
    f.call("ThreadNext").emit("jmp","repeat")
    return f.finish()


def cases():
    enter,leave = child(512),child(0x2a3)
    down,up = parent(256,13,1),parent(257,13,0xc0000001)
    wheel = parent(0x20a,120<<16)
    off,on = parent(28),parent(28,1)
    toggle = parent(0x104,13,0x20000001,"alt")
    paint,quit_ = child(15),("quit",)
    first = [enter,idle(16,1,2),timed(22,4,6,2),idle(40,9,10)]
    after = [down,wheel,idle(55,210,211),idle(66,212,213),up,idle(5,34,59),quit_]
    def make(rows, images=False, text=False, save=True, revert=True):
        return Case(rows,scene(images,text,save,revert),CANVAS,DESKTOP,False,
                    resources() if images else ())
    return {
        **{name: Case([enter,idle(14),timed(30,3,4,8),paint,timed(40,7,8,33),idle(51),quit_],
                       write_sample(name),CANVAS,DESKTOP,False,resources() if name == "resource" else ())
           for name in ("defer","resource","resize")},
        "resume": make(first+after),
        "baseline": make(first+[down,wheel,timed(55,210,211,0,8),*after[3:]]),
        "stack": make(first+[down,wheel,timed(55,210,211,0,29),*after[3:]]),
        "message": make(first+[leave,child(513,77,80),child(514,78,81),paint,*after]),
        "focus": make(first+[down,off,paint,idle(500,100,200),on,*after]),
        "text": make([enter,idle(4),paint,timed(27,70,112,17),idle(31),paint,*after],text=True),
        "graphic": make(first+[paint,*after],images=True,text=True),
        "switch": make([enter,idle(13),toggle,paint,timed(25,22,13,8),idle(42,70,72),off,
                        idle(98),paint,on,child(513,100,220),child(514,101,221),*after],True,True),
        "preserve": make([enter,idle(11),toggle,idle(19),paint,off,idle(700),on,paint,down,
                          idle(29),up,idle(33),toggle,idle(),paint,idle(),quit_],True,True,False,False),
        "device": make([enter,idle(11),idle(13),idle(24,1,2,"lost","ok","ok"),
                        idle(30,3,4,"recover","ok","ok"),paint,down,idle(),up,idle(),quit_],
                       True,True,False),
    }


def predictions(model):
    results = {}
    with TemporaryDirectory() as tmp:
        path = Path(tmp)/"test.hcb"
        for key,c in cases().items():
            path.write_bytes(c.script)
            args = ["pump",path,*screen_args((c.canvas,c.monitor)), "--graph-pixels"]
            for i,(kind,alias,data) in enumerate(c.mounts):
                src = Path(tmp)/f"art{i}.bin"
                src.write_bytes(data)
                args.extend((kind,alias,src))
            results[key] = run(model,args,stdin=messages(c.steps))
    return results


def summary(outputs):
    data, samples = {}, []
    for name,c in cases().items():
        rows = outputs[name]
        require(len(rows) == len(c.steps), "window fixture length")
        events = [cmd for r in rows for cmd in r["calls"]]
        changes = [e for r in rows for e in r["graph_updates"]]
        writes,loads = rows[-1]["checkpoint"][:2]
        count = lambda op: sum(cmd[0]==op for cmd in events)
        stats = dict(steps=len(rows),sweeps=sum(r["state"][4] for r in rows),
                     records=len(events),presents=count("present"),resets=count("reset"),
                     polls=count("poll"),clocks=count("clock"),writes=writes,loads=loads,
                     uploads=len(changes))
        data[name] = dict(counts=stats,digest=digest(rows))
        if name in ("resume","stack","baseline","graphic","defer","resource","switch"):
            for i,(step,row) in enumerate(zip(c.steps,rows)):
                if step[0] != "idle":
                    continue
                samples.append(dict(case=name,index=i+1,step=list(step),state=row["state"],
                                    slot=row["checkpoint"],mouse=row["input"][8:10],
                                    timer=row["variables"][5],raw=row["input"][0],down=row["input"][2],
                                    clocks=[c[1] for c in row["calls"] if c[0]=="clock"]))
    totals = {k:sum(t["counts"][k] for t in data.values()) for k in stats}
    return dict(cases=data,per_image=totals,timeline=samples)
