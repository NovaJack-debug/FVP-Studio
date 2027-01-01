"""Original HCB examples for shared references, release order and slot recovery."""
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

import fixtures
from fixtures import Fixture, sample, header, frame_text, require
from slot_cases import binary, inspect
from support import trace, digest


@dataclass
class Case:
    data: bytes
    frames: list
    points: tuple = ()


def main(locals_=0):
    return Fixture(counts=(8, 0)).label("main").emit("init", 0, locals_)


def finish(f, n=1, points=()):
    return Case(f.emit("ret").finish(), [sample(8) for _ in range(n)], points)


def checkpoint(f, slot):
    return f.call("SaveCreate", 3, slot).call("ThreadNext")


def clear(f, *ids):
    for i in ids:
        f.push(None).emit("setglobal", i)


def chain(depth, save=False):
    f = main()
    f.push(10).push("A").push("B").emit("add").emit("setgtable", 0)
    for i in range(1, depth):
        f.push(10+i).emit("global", (i-1)%2).emit("setgtable", i%2)
        clear(f, (i-1)%2)
    if save:
        checkpoint(f, 70)
    clear(f, (depth-1)%2)
    if save:
        checkpoint(f, 71)
    for i in range(min(depth, 5)):
        f.push(i).push(7).emit("setgtable", 3+i)
    f.push("C").push("D").emit("add").emit("setglobal", 2)
    if save:
        checkpoint(f, 72)
        return finish(f, 4, ((1,70), (2,71), (3,72)))
    return finish(f)


def siblings():
    f = main()
    for i in range(4):
        f.push(10).push("name").push(str(i)).emit("add").emit("setgtable", i)
        f.push(-i).emit("global", i).emit("setgtable", 4)
        clear(f, i)
    # Keep a second owner of one child while releasing the root.
    f.push(-1).emit("gtable", 4).emit("setglobal", 5)
    checkpoint(f, 73)
    clear(f, 4)
    f.push(10).emit("gtable", 5).push("name1").emit("eq").emit("setglobal", 6)
    clear(f, 5)
    for i in range(5):
        f.push(0).push(i).emit("setgtable", i)
    checkpoint(f, 74)
    return finish(f, 3, ((1,73), (2,74)))


def dag():
    f = main()
    f.push(0).push(51).emit("setgtable", 0)
    for i in (1, 2):
        f.push(1).emit("global", 0).emit("setgtable", i)
        f.push(-i).emit("global", i).emit("setgtable", 3)
    clear(f, 0, 1, 2)
    f.push(-1).emit("gtable", 3).emit("setglobal", 4)
    f.push(1).emit("gtable", 4).emit("setglobal", 5)
    f.push(0).push(81).emit("setgtable", 5)
    clear(f, 4, 5)
    f.push(-2).emit("gtable", 3).emit("setglobal", 4)
    f.push(1).emit("gtable", 4).emit("setglobal", 5)
    f.push(0).emit("gtable", 5).emit("setglobal", 6)
    clear(f, 3, 4, 5)
    return finish(f)


def cycle(break_link):
    f = main()
    f.push(0).push(7).emit("setgtable", 0)
    f.push(0).emit("global", 0).emit("setgtable", 1)
    f.push(0).emit("global", 1).emit("setgtable", 0)
    clear(f, 1)
    if break_link:
        f.push(0).push(17).emit("setgtable", 0)
    clear(f, 0)
    f.push(0).push(19).emit("setgtable", 2)
    return finish(f)


def mixed_keys():
    f = main(1)
    for i, key in enumerate((None, True, "k", 0.5)):
        f.push(i).push(i).emit("setgtable", i)
        f.push(key).push(0).emit("setgtable", i)
    f.push(100).emit("setglobal", 4)
    f.push("a").push("b").emit("add").push(1).emit("setgtable", 4)
    f.push(0).push(40).emit("setltable", 0)
    f.emit("local", 0).push("x").push("y").emit("add").emit("setltable", 0)
    f.emit("local", 0).emit("setglobal", 5)
    return finish(f)


def event_overwrite():
    f = main()
    f.push(0).push("a").push("b").emit("add").emit("setgtable", 0)
    f.push(0).push(9).emit("setgtable", 1)
    f.push(-1).emit("global", 1).emit("setgtable", 0)
    f.call("InputGetEvent").emit("result").emit("setglobal", 2)
    for i in range(3):
        f.push(i).emit("gtable", 0).emit("setglobal", 3+i)
    clear(f, 0, 1, 2)
    return Case(f.emit("ret").finish(), [sample(1, events=((25, 111, -99),))])


def event_after_call():
    f = main()
    for i in range(3):
        f.push(0).push(i+50).emit("setgtable", i)
    f.emit("call", "outer").call("InputGetEvent").emit("result").emit("setglobal", 3)
    for i in range(4):
        f.push(0).emit("gtable", i).emit("setglobal", 4+i)
    f.emit("ret")
    f.label("outer").emit("init", 0, 0).emit("call", "inner").push(42).emit("retv")
    f.label("inner").emit("init", 0, 2).emit("ret")
    return Case(f.finish(), [sample(2, events=((25,111,-99),))])


def return_table():
    f = main(1)
    f.push("foo").push("bar").emit("add").emit("call", "make")
    f.emit("result").emit("setlocal", 0)
    f.push(5).emit("ltable", 0).push("foobar").emit("eq").emit("setglobal", 1)
    f.emit("local", 0).emit("setglobal", 0).emit("ret")
    f.label("make").emit("init", 1, 1)
    f.push(5).emit("local", -2).emit("setltable", 0)
    f.emit("local", 0).emit("retv")
    return Case(f.finish(), [sample(1)])


def grow():
    f = main()
    for i in range(66):
        f.push(-i).push("p").push(str(i)).emit("add").emit("setgtable", 0)
    for i in range(0, 66, 3):
        f.push(-i).push(i).emit("setgtable", 0)
    f.push(-65).emit("gtable", 0).push("p65").emit("eq").emit("setglobal", 1)
    checkpoint(f, 75)
    clear(f, 0)
    f.push("m").push("n").emit("add").emit("setglobal", 2)
    checkpoint(f, 76)
    return finish(f, 3, ((1,75), (2,76)))


def worker(stop):
    f = main()
    f.push(0).push("base").push("!").emit("add").emit("setgtable", 0)
    f.emit("global", 0).emit("setglobal", 1)
    # Keep an additional string owner while the worker is stopped. Ending
    # a thread drains its ledger before recursively dropping its local table.
    f.push(0).emit("gtable", 0).emit("setglobal", 7)
    f.spawn(9, "worker").call("ThreadNext")
    if stop:
        f.call("ThreadExit", 9)
    else:
        f.call("ThreadRaise", 32)
    f.call("ThreadNext")
    f.push(0).emit("gtable", 0).push("base!").emit("eq").emit("setglobal", 4)
    f.emit("ret")
    f.label("worker").emit("init", 0, 3)
    f.emit("global", 0).emit("setlocal", 0)
    f.push(0).emit("ltable", 0).emit("setlocal", 1)
    f.push(0).emit("local", 1).emit("setltable", 2)
    clear(f, 1)
    f.call("ThreadSleep", 32)
    f.push(0).emit("ltable", 2).push("base!").emit("eq").emit("setglobal", 3)
    return finish(f, 3)


def resume():
    f = main()
    f.push(0).push("a").push("b").emit("add").emit("setgtable", 0)
    f.push(1).emit("global", 0).emit("setgtable", 1)
    f.push(2).emit("global", 1).emit("setgtable", 2)
    f.emit("global", 0).emit("setglobal", 3)
    clear(f, 0, 1)
    f.spawn(11, "worker")
    checkpoint(f, 77).emit("result").emit("jz", "remove")
    f.call("ThreadRaise", 43).call("ThreadNext")
    f.push(0).emit("gtable", 3).push("new!").emit("eq").emit("setglobal", 4)
    clear(f, 2, 3)
    f.push(0).push(28).emit("setgtable", 5)
    checkpoint(f, 78).emit("ret")
    f.label("remove").call("ThreadExit", 11)
    clear(f, 2, 3)
    f.call("Load", 77).emit("ret")
    f.label("worker").emit("init", 0, 2)
    f.push(2).emit("gtable", 2).emit("setlocal", 0)
    f.push(1).emit("ltable", 0).emit("setlocal", 1)
    f.call("ThreadSleep", 43)
    f.push(0).push("new").push("!").emit("add").emit("setltable", 1)
    return finish(f, 6, ((1,77), (5,78)))


def cases():
    scripts = dict(chain=chain(3, True), deep=chain(64), siblings=siblings(), diamond=dag(),
                link=cycle(False), unlink=cycle(True), mixed_keys=mixed_keys(),
                event=event_overwrite(), event_frame=event_after_call(), returned=return_table(), grow=grow(),
                wake=worker(False), stop=worker(True), resume=resume())
    for name in ("control", "numeric", "tables", "strings", "entry_args", "table_growth",
                 "conversion", "thread_order", "thread_cancel", "thread_replace", "thread_signals",
                 "save_threads", "save_resume"):
        scripts[name] = Case(getattr(fixtures, name)(), fixtures.FRAMES.get(name, [sample(0)]))
    return scripts


def snapshots(model, case):
    files = {}
    with TemporaryDirectory(prefix="object-probe-") as tmp:
        path = Path(tmp) / "probe.hcb"
        path.write_bytes(case.data)
        for frame, n in case.points:
            data = binary(model, ["slot-export", path, n], frame_text(case.frames[:frame]).encode("ascii"))
            inspect(model, data, "96x72", header(case.data).globals)
            files[frame, n] = data
    return files


def prediction(model, case):
    rows = trace(model, case.data, schedule=True, frames=case.frames, references=True)
    files = snapshots(model, case)
    summary = dict(steps=sum("op" in r for r in rows), frames=len(case.frames),
                   trace_sha256=digest(rows), max_strings=max(r["references"]["strings"]["used"] for r in rows),
                   max_tables=max(r["references"]["tables"]["used"] for r in rows),
                   slots=[dict(frame=f, slot=n, bytes=len(b), sha256=sha256(b).hexdigest())
                          for (f,n),b in files.items()])
    require(len(rows) == summary["steps"] + summary["frames"], "pool trace length")
    return rows, files, summary
