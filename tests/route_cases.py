"""Small original thread call graphs. Never run the static-only cycles on the VM."""
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory

from fixtures import Fixture,sample
from layout import require
from support import run,trace,digest
from thread_routes import explain,scan
from thread_cases import cases as standard


def multiple():
    # The shared helper can run in the main thread and two worker slots.
    f = Fixture(counts=(8,0)).label("unused").emit("init",0,0)
    f.spawn(16,"end").emit("ret")
    f.label("main").emit("init",0,0).emit("call","helper")
    f.spawn(9,"worker").spawn(31,"worker").call("ThreadNext")
    f.emit("jmp","leave").spawn(14,"end")
    f.label("leave").call("ThreadNext").call("ThreadNext").emit("ret")
    f.label("worker").emit("init",0,1).emit("call","helper").emit("ret")
    f.label("helper").emit("init",0,0).spawn(2,"end").emit("ret")
    f.label("end").emit("init",0,0).push(123).emit("setglobal",1).emit("ret")
    return f.finish()


def all_slots():
    f=Fixture(counts=(8,0)).label("main").emit("init",0,0)
    for i in range(1,32):
        f.spawn(i,"worker")
    f.call("ThreadNext").call("ThreadNext").emit("ret")
    f.label("worker").emit("init",0,0).emit("global",0).push(1).emit("add").emit("setglobal",0)
    return f.emit("ret").finish()


def dormant():
    # A dormant caller, its callee, and a separate literal referring to a
    # function are all distinct from a transfer from the main thread.
    from thread_cases import entry
    f = Fixture().label("main").emit("init",0,0)
    entry(f,"mentioned").emit("setglobal",1).emit("ret")
    f.label("spare").emit("init",0,0).emit("call","dead").emit("ret")
    f.label("mentioned").emit("init",0,0).spawn(6,"child").emit("ret")
    f.label("dead").emit("init",0,0).spawn(12,"child").emit("ret")
    f.label("child").emit("init",0,0).emit("ret")
    return f.finish()


def paths_only():
    f = Fixture().label("main").emit("init",0,0).spawn(31,"shared").emit("call","shared").emit("ret")
    f.label("shared").emit("init",0,0).spawn(31,"leaf").emit("call","main").emit("ret")
    f.label("leaf").emit("init",0,0).emit("ret")
    return f.finish()


def join():
    # A conditional jump goes into the second function after its header.
    f=Fixture().label("main").emit("init",0,0).push(True).emit("jz","inside").emit("ret")
    f.label("next").emit("init",0,0).label("inside").spawn(9,"leaf").emit("ret")
    f.label("leaf").emit("init",0,0).emit("ret")
    return f.finish()


def cases():
    return dict(standard(),shared=(multiple(),4),all_slots=(all_slots(),3),dormant=(dormant(),1),
                cycle_static=(paths_only(),0),join_static=(join(),0))


def model_routes(model,data,reference=None):
    with TemporaryDirectory() as tmp:
        first=Path(tmp)/"main.hcb"
        first.write_bytes(data)
        cmd=["thread-routes", first]
        if reference is not None:
            second=Path(tmp)/"reference.hcb"
            second.write_bytes(reference)
            cmd.extend(["--thread-reference",second])
        report,=run(model,cmd)
        return report


def observed(rows):
    hits=defaultdict(set)
    for event in rows:
        if event.get("native")=="ThreadStart":
            hits[event["at"]].add(event["thread"])
    return {k:sorted(v) for k,v in hits.items()}


def predictions(model):
    results={}
    for name,(data,count) in cases().items():
        routes=scan(data)
        require(routes==model_routes(model,data),name+" different route readers")
        for row in routes["sites"]:
            details=explain(data,row["at"])
            require(set(map(str,row["sources"]))==set(details["witnesses"]),"missing route")
        frames=[sample(8)]*count
        rows=trace(model,data,schedule=True,frames=frames,references=True) if count else []
        expected={s["at"]:s["sources"] for s in routes["sites"]}
        for at,slots in observed(rows).items():
            require(set(slots)<=set(expected[at]),name+" missed a real source")
        results[name]=dict(data=data,rows=rows,frames=frames,
                           report=dict(summary=routes["summary"],sha256=digest(routes),
                                       steps=len(rows)-count,frames=count,trace_sha256=digest(rows)))
    return results
