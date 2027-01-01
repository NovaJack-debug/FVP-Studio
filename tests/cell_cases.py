"""System cells without the object pools, and numbered slots with both pools."""
from hashlib import sha256
from struct import iter_unpack
from pathlib import Path
from tempfile import TemporaryDirectory

from fixtures import Fixture, frame_text, header, sample
from layout import require
from settings_cases import experiment, inspect
from slot_cases import binary
from support import digest

BASE = 24
COUNT = 7
SLOT = 83


def objects(f, last, previous):
    for i in range(last+1):
        f.push("prior" if previous else "fresh").push(str(i)).emit("add").emit("setglobal",8+i)
        f.push(0).push((21 if previous else 47) + i).emit("setgtable",16+i)


def script(last=0, label="abc"):
    require(0 <= last < 8, "fixture object count")
    f = Fixture(counts=(BASE,COUNT)).label("main").emit("init",0,0)
    f.emit("global",BASE).emit("jz","cold").call("ThreadNext")
    f.push(0).emit("gtable",BASE+3).emit("setglobal",0)
    f.emit("global",BASE+1).push(label).emit("eq").emit("setglobal",1)
    f.call("ThreadNext")
    objects(f,last,False)
    f.emit("global",BASE+2).push("fresh"+str(last)).emit("eq").emit("setglobal",2)
    f.push(0).emit("gtable",BASE+3).emit("setglobal",3)
    f.emit("global",BASE+2).push("prior"+str(last)).emit("eq").emit("setglobal",4)
    f.emit("global",BASE+1).push("abc").emit("eq").emit("setglobal",5)
    f.call("ThreadNext").emit("ret")
    f.label("cold")
    objects(f,last,True)
    f.push(117).emit("setglobal",BASE).push(label).emit("setglobal",BASE+1)
    f.emit("global",8+last).emit("setglobal",BASE+2)
    f.emit("global",16+last).emit("setglobal",BASE+3)
    f.push(5).push(5).emit("eq").emit("setglobal",BASE+4)
    f.push(0.25).emit("setglobal",BASE+5).push(None).emit("setglobal",BASE+6)
    f.push(0).emit("gtable",BASE+3).emit("setglobal",3)
    return f.call("ThreadNext").emit("ret").finish()


def slot_script():
    f = Fixture(counts=(BASE,COUNT)).label("main").emit("init",0,0)
    f.push("saved").push("!").emit("add").emit("setglobal",8)
    for i, v in enumerate((21,62)):
        f.push(0).push(v).emit("setgtable",16+i)
    f.emit("global",8).emit("setglobal",BASE+2)
    f.emit("global",16).emit("setglobal",BASE+3)
    f.push(0).emit("gtable",BASE+3).emit("setglobal",3)
    f.call("SaveCreate",3,SLOT).call("ThreadNext").emit("result").emit("jz","edit")
    f.emit("global",BASE+2).push("saved!").emit("eq").emit("setglobal",2)
    f.push(0).emit("gtable",BASE+3).emit("setglobal",3)
    f.call("ThreadNext").emit("ret")
    f.label("edit").emit("global",17).emit("setglobal",BASE+3)
    f.push(0).push(47).emit("setgtable",17)
    f.push(0).emit("gtable",BASE+3).emit("setglobal",3)
    return f.call("Load",SLOT).emit("ret").finish()


def trials(model):
    runs = {}
    for n in (0,2,7):
        data = script(n)
        cold = experiment(model,data,[sample(8)],references=True)
        runs[f"cold_{n}"] = cold
        for name,code in (("warm",data),("changed",script(n,"xyz"))):
            runs[f"{name}_{n}"] = experiment(model,code,[sample(8)]*3,cold.closed,references=True)

    data = slot_script()
    runs["slot"] = slot = experiment(model,data,[sample(8)]*4,save=True,references=True)
    for name,prior in (("saved",slot.saved),("closed",slot.closed)):
        runs["boot_"+name] = experiment(model,data,[],prior,references=True)
    with TemporaryDirectory(prefix="synthetic-slot-") as tmp:
        path = Path(tmp)/"script.hcb"
        path.write_bytes(data)
        snap = binary(model,["slot-export",path,SLOT,"1920x1080","--fresh"],
                      frame_text(slot.frames[:1]).encode("ascii"))
    return runs, snap


def report(model, runs, snap):
    stats = {}
    for name,run in runs.items():
        require(header(run.code).volatile == COUNT, "fixture settings count")
        files = [b for b in (run.saved,run.closed) if b]
        for b in files:
            inspect(model,b,COUNT)
        require(run.boot["system_integers"] == [
            bits if raw&255 == 2 else 0 for raw,bits in
            iter_unpack("<II",(run.previous or bytes(COUNT*8))[:COUNT*8])],
            "integer-only system getter")
        totals = run.boot["references"]
        require(not any(totals[k]["used"] or totals[k]["refs"] or totals[k]["objects"]
                        for k in ("strings","tables")), "pools unexpectedly restored on restart")
        cells = [row for row in totals["globals"] if row[0]>=BASE]
        if run.previous:
            require(run.closed == run.previous, "restart altered a raw cell")
        table = [r["globals"][3] for r in run.trace if "op" in r and r.get("native") in
                 ("ThreadNext","Load")]
        summary = dict(steps=sum("op" in r for r in run.trace), frames=len(run.frames),
                       copies=int(bool(run.previous))+len(files), bytes=sum(map(len,files)),
                       files=[sha256(b).hexdigest() for b in files], loaded=cells,
                       boot_sha256=digest(run.boot),trace_sha256=digest(run.trace),table=table)
        if name.startswith(("warm_", "changed_")):
            n = int(name.split("_")[-1])
            marker = run.trace[-2]["globals"][:6]
            require(marker == [[0,0],[1,0],[1,0],[2,47+n],[0,0],
                               [int(name.startswith("warm_")),0]], "script or handle lookup")
            require([BASE+2,5,n] in cells and [BASE+3,6,n] in cells, "wrong saved handles")
            summary["observations"] = marker
        if name == "slot":
            require(table == [[2,21],[2,47],[2,62]], "slot and global ownership")
            require(run.saved[:8*3] == run.closed[:8*3] and run.saved[8*4:] == run.closed[8*4:],
                    "unrelated system state changed")
        stats[name] = summary
    count = dict(files=sum(len(v["files"]) for v in stats.values()),
                 boots=len(stats),integer_reads=len(stats)*COUNT,copied_bytes=sum(v["copies"]*8*COUNT for v in stats.values()),
                 slot_bytes=len(snap))
    for k in ("steps","frames","copies","bytes"):
        count[k] = sum(v[k] for v in stats.values())
    return dict(per_image=count,slot_sha256=sha256(snap).hexdigest(),cases=stats)
