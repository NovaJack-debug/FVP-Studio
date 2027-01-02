"""Paired synthetic HCBs with different string lengths and matching instruction order."""
from pathlib import Path
from tempfile import TemporaryDirectory
import struct

from fixtures import Fixture, sample, frame_text
from hcb import analyse, header
from layout import require
from support import run, trace, digest
from thread_cases import entry
from thread_pair import compare


def script(style, reference=False, cancel=False):
    require(style in ("nil","inside","valid"), "unknown fixture")
    f = Fixture(counts=(8,0), title="layout-B" if reference else "A")
    # An unused label shifts main and keeps a legitimate nil and a 28-byte
    # string in both layouts. No thread should execute this function.
    f.label("prefix").emit("init",0,0).label("literal")
    f.push("ref" if reference else "x"*28).emit("setglobal",3).label("nil").push(None).emit("ret")
    f.label("main").emit("init",0,0).push(0).emit("setglobal",0)
    f.label("regular_slot").emit("i8",5).label("regular_target")
    entry(f,"other").emit("sys","ThreadStart")
    count = 2 if style == "inside" else 1
    for i in range(count):
        f.label("slot"+str(i)).emit("i8",9).label("push"+str(i))
        entry(f,"worker").label("sys"+str(i)).emit("sys","ThreadStart")
        if cancel:
            f.call("ThreadExit",9)
        f.emit("call","yield")
        f.push("new"*18 if reference else "short").emit("setglobal",4)
    f.push(True).label("branch").emit("jz","done").push(47).emit("setglobal",2)
    f.label("jump").emit("jmp","done").label("done").emit("ret")
    f.label("yield").emit("init",0,0).call("ThreadNext").emit("ret")
    f.label("worker").emit("init",0,1).emit("global",0).push(1).emit("add")
    f.emit("setlocal",0).emit("local",0).emit("setglobal",0).emit("ret")
    f.label("other").emit("init",0,0).push(5).emit("setglobal",1).emit("ret")
    clean = f.finish()
    data = bytearray(clean)
    if not reference and style != "valid":
        at = f.labels["nil"] if style=="nil" else f.labels["literal"]+29
        for i in range(count):
            struct.pack_into("<I",data,f.labels["push"+str(i)]+1,at)
    return bytes(data), clean, f.labels, [sample(8)]*(count+1)


def sample_pair(style, cancel=False):
    data, clean, at, frames = script(style, False, cancel)
    ref = script(style, True, cancel)[0]
    return data, ref, clean, at, frames


def write_pair(folder, data, ref):
    main, source = folder/"target.hcb", folder/"reference.hcb"
    main.write_bytes(data)
    source.write_bytes(ref)
    return main, source


def predictions(model):
    outputs = {}
    for style in ("nil","inside","valid"):
        data, ref, clean, at, frames = sample_pair(style)
        expected, corrected = compare(data,ref)
        require(clean == corrected, "wrong corrected script")
        rows = trace(model,clean,schedule=True,frames=frames,references=True)
        with TemporaryDirectory(prefix="thread-pair-") as tmp:
            main, source = write_pair(Path(tmp),data,ref)
            options = ["--thread-reference",source]
            result, = run(model,["thread-map",main,source])
            require(result==expected, "different thread mapping")
            graph, = run(model,["threads",main,*options])
            require(graph==analyse(clean,threads=True)["thread_graph"], "different mapped graph")
            payload = frame_text(frames).encode("ascii")
            actual = run(model,["schedule",main,*options,"--references"],stdin=payload)
            require(actual==rows and any(r.get("thread")==9 for r in rows), "different mapped execution")
            if style!="valid":
                run(model,["schedule",main],stdin=payload,expected_error="expects a function entry")
            require(main.read_bytes()==data and source.read_bytes()==ref, "input file changed")
        report = dict(pair=expected, frames=len(frames), steps=len(rows)-len(frames),
                      trace_sha256=digest(rows), corrected_sha256=digest(list(clean)))
        outputs[style] = dict(data=clean, frames=frames, rows=rows, report=report)
    return outputs
