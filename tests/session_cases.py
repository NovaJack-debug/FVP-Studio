"""Synthetic settings entering and leaving the window loop."""
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from fixtures import Fixture
from layout import require
from slot_cases import binary
from support import digest, run, screen_args
from window_cases import Case, child, idle, messages, parent

CANVAS = (1920,1080)
UHD = (3840,2160)
DESKTOP = (2560,1600)
BOX = (216,132,1488,816)
BACK = (16,26,45)
MINT = (42,196,132,255)
ORANGE = (224,89,48,255)
SLOT = 84
BASE = 8


def color(f, rgba):
    for i,n in enumerate(rgba,5):
        f.push(n).emit("setglobal",BASE+i)


def setup(mode=1, background=0, rgba=MINT):
    f = Fixture(14,(BASE,32)).label("main").emit("init",0,0)
    color(f,rgba)
    f.push(background).emit("setglobal",BASE+18)
    f.push(3).emit("setglobal",BASE).push(1).emit("setglobal",BASE+15)
    f.call("WindowMode",mode).call("CursorChange",3).call("ExitMode",2)
    return f.call("ThreadNext").emit("ret").finish()


def scene(save=False, quit_after=False, uhd=False):
    f = Fixture(17 if uhd else 14,(BASE,32)).label("main").emit("init",0,0)
    scale = 2 if uhd else 1
    f.call("ColorSet",1,*BACK,255)
    f.call("PrimSetTile",1,1,0,0,*(UHD if uhd else CANVAS)).call("PrimGroupIn",1,0)
    f.call("PrimSetTile",2,-1,*(v*scale for v in BOX)).call("PrimGroupIn",2,0)
    f.push(1).emit("setglobal",0)
    for i,k in enumerate((0,5,6,7,8,15,18),1):
        f.emit("global",BASE+k).emit("setglobal",i)
    if save:
        f.call("SaveCreate",3,SLOT).call("ThreadNext").emit("result").emit("jz","edit")
        f.emit("jmp","repeat").label("edit")
        color(f,ORANGE)
        f.call("PrimSetXY",2,24,40).call("ThreadNext").call("Load",SLOT).emit("ret")
    else:
        f.call("ThreadNext")
        if quit_after:
            return f.call("ThreadExit",0).emit("ret").finish()
        color(f,ORANGE)
    f.label("repeat").emit("global",0).push(1).emit("add").emit("setglobal",0)
    return f.call("ThreadNext").emit("jmp","repeat").finish()


@dataclass
class Observation:
    case: Case
    previous: bytes
    initial: dict
    rows: list
    saved: bytes
    closed: bytes


def prepare(folder, case, previous):
    path = folder/"window.hcb"
    path.write_bytes(case.script)
    options = ["--fresh"]
    if previous:
        data = folder/"input.bin"
        data.write_bytes(previous)
        options = ["--settings",data]
    return path,options


def simulate(model, case, previous=b"", save=False):
    with TemporaryDirectory(prefix="session-") as tmp:
        script,options = prepare(Path(tmp),case,previous)
        command = ["pump",script,*screen_args((case.canvas,case.monitor)),*options,"--graph-updates"]
        stream = messages(case.steps)
        initial,*rows = run(model,command,stdin=stream)
        require(len(rows)==len(case.steps) and rows[-1]["state"][-1],"session exit")
        cmd = [*command,"--settings-export"]
        saved = binary(model,[*cmd,"--last-save"],stream) if save else b""
        closed = binary(model,cmd,stream)
        return Observation(case,previous,initial,rows,saved,closed)


def trials(model):
    runs = {}
    quit_ = ("quit",)
    off,on = parent(28),parent(28,1)
    paint = child(15)
    toggle = parent(0x111,1)
    def record(name, code, steps, prior=None, save=False, size=CANVAS, monitor=DESKTOP):
        previous = b"" if prior is None else runs[prior].closed
        runs[name] = simulate(model,Case(steps,code,size,monitor),previous,save)
    for name,code in (("fit",setup()),("window",setup(0)),
                      ("allow",setup(1,1,(298,196,-124,255))),
                      ("typed",setup(1,True,(True,9.5,None,255)))):
        record(name,code,[idle(),quit_])
    for prior in ("fit","window","allow","typed"):
        record("focus_"+prior,scene(),[idle(),paint,off,idle(),on,idle(),paint,idle(),quit_],prior)
    record("pending",scene(),[idle(),toggle,quit_],"fit")
    record("accepted",scene(),[idle(),parent(16,0,0,"yes"),quit_],"fit")
    record("exit",scene(quit_after=True),[idle(),idle()],"window")
    record("reload",scene(save=True),[idle(),idle(),idle(),paint,idle(),idle(),quit_],"fit",True)
    record("next",scene(),[idle(),paint,idle(),quit_],"reload")
    record("native",scene(uhd=True),[idle(),toggle,idle(),paint,idle(),quit_],
           "allow",size=UHD,monitor=UHD)
    return runs


def report(runs):
    stats = {}
    for name,obs in runs.items():
        initial,rows = obs.initial,obs.rows
        require(initial["startup"]["mode"] == (obs.previous[32*8] if obs.previous else 0),
                name+" startup mode")
        calls = [call for row in rows for call in row["calls"]]
        colors = [c[1][-1] for c in calls if c[0]=="solid" and c[1][-1] != 0xff101a2d]
        files = [s for s in (obs.saved,obs.closed) if s]
        stats[name] = dict(boot=initial["startup"], steps=len(rows),
                           startup_calls=len(initial["calls"]), calls=len(calls),
                           frames=sum(c[0]=="present" for c in calls),
                           sweeps=sum(row["state"][4] for row in rows),
                           writes=rows[-1]["checkpoint"][0], loads=rows[-1]["checkpoint"][1],
                           last_mode=obs.closed[32*8], colors=colors, files=len(files),
                           bytes=sum(map(len,files)), sha256=[sha256(s).hexdigest() for s in files],
                           startup_sha256=digest(initial), trace_sha256=digest(rows))
    total = dict(boots=len(runs))
    for k in ("steps","startup_calls","calls","frames","sweeps","writes","loads","files","bytes"):
        total[k] = sum(row[k] for row in stats.values())
    return dict(per_image=total,cases=stats)
