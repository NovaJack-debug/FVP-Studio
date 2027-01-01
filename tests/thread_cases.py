"""Small synthetic HCB graphs, including the cases a static reader must not guess."""
from pathlib import Path
from tempfile import TemporaryDirectory
from fixtures import Fixture, sample
from hcb import analyse, header
from entrypoints import first_yield
from layout import require
from support import trace, run, digest


def entry(f, name):
    f.push(0)
    f.fixups.append((len(f.code)-4, name))
    return f


def tree():
    f = Fixture(counts=(8,0)).label("main").emit("init",0,0)
    f.emit("i8", 9)
    entry(f, "outer").emit("sys", "ThreadStart")
    f.emit("call", "bridge").call("ThreadNext").call("ThreadNext").emit("ret")
    f.label("outer").emit("init",1,0).spawn(2, "low").spawn(31, "high")
    f.push(9).emit("setglobal",0).emit("ret")
    f.label("low").emit("init",0,0).push(2).emit("setglobal",1).emit("ret")
    f.label("high").emit("init",2,1).push(31).emit("setglobal",2).emit("ret")
    f.label("bridge").emit("init",0,0).emit("call","leaf").emit("ret")
    f.label("leaf").emit("init",0,0).push(12).emit("setglobal",3).emit("ret")
    f.label("unused").emit("init",0,0).spawn(21, "leaf").emit("ret")
    return f.finish()


def replace():
    f = Fixture().label("main").emit("init",0,0)
    f.spawn(9,"unused").spawn(9,"used").call("ThreadNext").emit("ret")
    f.label("unused").emit("init",0,0).push(10).emit("setglobal",0).emit("ret")
    f.label("used").emit("init",0,0).push(11).emit("setglobal",0).emit("ret")
    return f.finish()


def cancel():
    f = Fixture().label("main").emit("init",0,0)
    f.spawn(9,"unused").call("ThreadExit",9).call("ThreadNext").emit("ret")
    f.label("unused").emit("init",0,0).push(1).emit("setglobal",0).emit("ret")
    return f.finish()


def dynamic():
    f = Fixture().label("main").emit("init",0,1)
    entry(f,"worker").emit("setlocal",0)
    f.push(7).emit("local",0).emit("sys","ThreadStart").call("ThreadNext").emit("ret")
    f.label("worker").emit("init",0,0).push(7).emit("setglobal",0).emit("ret")
    return f.finish()


def branches(second):
    f = Fixture().label("main").emit("init",0,0)
    f.push(None if second else True).emit("jz","choice")
    f.push(3).emit("jmp","join")
    f.label("choice").push(4).label("join")
    entry(f,"worker").emit("sys","ThreadStart").call("ThreadNext").emit("ret")
    f.label("worker").emit("init",0,0).push(20).emit("setglobal",0).emit("ret")
    return f.finish()


def widths():
    f = Fixture().label("main").emit("init",0,0)
    for i, name in enumerate(("i8","i16","i32"),1):
        f.emit(name, i)
        entry(f,"worker").emit("sys","ThreadStart")
    f.call("ThreadStart",-1,4).call("ThreadStart",32,4)
    f.call("ThreadStart",6,None).call("ThreadStart",None,4)
    f.call("ThreadNext").emit("ret")
    f.label("worker").emit("init",1,0).push(6).emit("setglobal",0).emit("ret")
    return f.finish()


def reset():
    f = Fixture().label("main").emit("init",0,0)
    f.spawn(3,"switch").spawn(6,"stopped").call("ThreadNext").emit("ret")
    f.label("switch").emit("init",0,0).spawn(0,"new").emit("ret")
    f.label("stopped").emit("init",0,0).push(1).emit("setglobal",0).emit("ret")
    f.label("new").emit("init",0,0).push(81).emit("setglobal",1).emit("ret")
    return f.finish()


def stop_loop():
    f = Fixture().label("main").emit("init",0,0)
    f.spawn(1,"worker").label("loop").emit("jmp","loop")
    f.label("worker").emit("init",0,0).emit("ret")
    return f.finish()


def shape():
    # Inspection only. These numbers are markers, never VM entry points.
    f = Fixture().label("main").emit("init",0,0).push("shape").emit("setglobal",0)
    for n in (7, 11, -12, 0x4000000):
        f.call("ThreadStart",9,n)
    return f.call("ThreadNext").emit("ret").finish()


def cases():
    return dict(tree=(tree(),3), replace=(replace(),2), cancel=(cancel(),2), dynamic=(dynamic(),2),
                left=(branches(False),2), right=(branches(True),2), widths=(widths(),2),
                reset=(reset(),3), shape=(shape(),0), loop=(stop_loop(),0))


def records(model, data):
    with TemporaryDirectory(prefix="hcb-threads-") as tmp:
        path = Path(tmp) / "threads.hcb"
        path.write_bytes(data)
        graph, = run(model, ["threads",path])
    return graph


def estimates(model):
    results = {}
    for key,(data,n) in cases().items():
        graph = analyse(data,graph=True)["thread_graph"]
        require(graph == records(model,data), key+" independent thread readers")
        h = header(data)
        paths = [first_yield(data,h,graph,r["at"]) for r in graph["sites"]]
        frames = [sample(8) for _ in range(n)]
        rows = trace(model,data,schedule=True,frames=frames,references=True) if n else []
        starts = []
        for a,b in zip(rows,rows[1:]):
            if b.get("native") != "ThreadStart":
                continue
            dest,pc = a["stack"][-2:]
            if dest[0] == pc[0] == 2 and dest[1] < 32:
                starts.append([dest[1],pc[1],data[pc[1]+1]])
        report = dict(summary=graph["summary"],graph_sha256=digest(graph),paths=paths,
                      steps=len(rows)-n,frames=n,starts=starts,trace_sha256=digest(rows))
        results[key] = dict(data=data, frames=frames, rows=rows, graph=graph, report=report)
    return results
