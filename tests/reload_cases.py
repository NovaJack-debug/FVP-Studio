"""Images that predate a save, images created after it and SaveData(13)."""
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from fixtures import Fixture, sample, card, parts_card, archive, compressed, frame_text, require
from slot_cases import binary
import graph_cases as g

TICKS = (11, 27, 19, 37, 20, 38, 29, 19, 11, 10)
FULL = ((0,200,200,200),(0,200,200,200))
SKIP = ((-1,),(-1,))
CASES = (("normal",14,FULL,False), ("discard",17,SKIP,True), ("instant",17,None,False))


def assets():
    return archive({key: compressed(image) for key,image in (
        ("ground", card(17,9,0)), ("glass", card(261,9)), ("swap", card(33,29,0)),
        ("strip", parts_card(8,4,3,(252,4))))})


def restore_stage(mode=14, discard=False):
    f = Fixture(mode=mode).label("main").emit("init",0,0)
    f.call("WindowMode",0 if mode == 17 else 1)
    scale = 1 if mode == 17 else 2
    def show(layer, slot, dx, dy):
        f.call("PrimSetSprt", layer, slot, (3840-dx)//scale, (2160-dy)//scale)
        f.call("PrimSetRS", layer, 0, 1000//scale).call("PrimGroupIn", layer, 0)
    f.call("SaveThumbSize",96,72)
    f.call("GraphLoad",12,"art/glass").call("GraphRGB",12,160,70,30)
    f.call("GraphLoad",3,"art/ground")
    show(4,3,300,288)
    show(5,12,286,276)
    f.call("PartsAssign",1,12).call("PartsLoad",1,"art/strip")
    f.call("PartsRGB",1,50,80,120).call("PartsSelect",1,1)
    f.call("PartsMotion",1,2,300).call("ThreadNext")
    f.call("SaveCreate",3,53).call("ThreadNext")
    f.call("SaveData",13,53,22)
    show(8,22,510,200)
    f.call("ThreadNext").call("SaveCreate",3,54).call("ThreadNext")
    f.emit("result").emit("jz","change")
    f.call("PartsMotionTest",1).call("PartsMotionStop",1)
    # A later binding can survive if the slot was empty when we saved.
    f.call("GraphRGB",27,77,100,165)
    show(2,27,360,160)
    f.call("PartsSelect",1,2)
    # Slot 9 has lost its sheet but kept its Graph assignment and selection.
    f.call("PartsLoad",9,"art/strip").call("PartsMotion",9,1,90).call("ThreadNext")
    f.call("SaveCreate",3,55).call("ThreadNext")
    f.call("SaveData",13,55,22).call("ThreadNext")
    f.call("PartsLoad",1,None).call("PartsLoad",9,None)
    for i in (3,12,22,27):
        f.call("GraphLoad",i,None)
    f.call("ThreadNext").emit("ret")
    f.label("change")
    if discard:
        f.call("PartsLoad",1,None)
        for i in (3,12,22):
            f.call("GraphLoad",i,None)
    f.call("GraphLoad",27,"art/swap")
    f.call("PartsAssign",9,12).call("PartsLoad",9,"art/strip")
    if not discard:
        f.call("PartsSelect",9,2)
    f.call("PartsMotionPause",9,1)
    return f.call("Load",54).emit("ret").finish()


def timeline():
    return [sample(t,client=g.CANVAS[17]) for t in TICKS]


def load_option(phases):
    if not phases:
        return None
    return "load-loop="+"/".join(",".join("s" if n < 0 else str(n) for n in row) for row in phases)


def run_case(model, mode, phases, discard, detail="--graph-pixels"):
    return g.sequence(model, mode, detail, load_option(phases), restore_stage(mode,discard), timeline(), assets())

def snapshots(model, mode, discard):
    with TemporaryDirectory() as tmp:
        script = Path(tmp)/"reload.hcb"
        data = script.with_suffix(".bin")
        script.write_bytes(restore_stage(mode,discard))
        data.write_bytes(assets())
        return {slot:binary(model, ["slot-export",script,slot,"--bin","art",data],
                            frame_text(timeline()[:frame]).encode("ascii"))
                for slot,frame in ((53,2), (54,4), (55,8))}


def report(rows, payloads):
    frames = []
    for i, row in enumerate(rows, 1):
        steps = row.get("graph_updates", [])
        calls = row["calls"]
        frames.append(dict(frame=i, records=len(calls), presents=sum(c[0]=="present" for c in calls),
                           updates=[[s["before"], s["slot"], s["revision"], s["first"], s["action"],
                                     *s.get("sums", [])] for s in steps]))
    require(len(frames) == 10 and sorted(payloads) == [53,54,55], "missing frame or save")
    # One saved thumbnail Graph has dimensions in the snapshot, but no path.
    thumbs = [s for row in rows for s in row.get("graph_updates", [])
              if s["slot"] == 22 and s["action"] != "release"]
    require([t["action"] for t in thumbs] == ["thumbnail", "blank", "thumbnail"] and
            all(t["surface"] == [128,128] and t["size"] == [96,72] for t in thumbs),
            "thumbnail backing or storage type")
    require(thumbs[0]["sums"] == thumbs[2]["sums"] != [0,0] == thumbs[1]["sums"],
            "expected the fixed thumbnail pattern, zeroes, then the pattern again")
    events = [s for row in rows for s in row.get("graph_updates", []) if s["slot"] == 27]
    require([e["action"] for e in events] == ["bgr","tint","release"] and
            len({e["first"] for e in events}) == 1 and len({e["revision"] for e in events}) == 1,
            "unsaved Graph replaced or dropped")
    require(["texture", events[0]["first"]] in rows[6]["calls"], "retained Graph never drawn")
    return dict(timeline=frames, records=sum(f["records"] for f in frames),
                presents=sum(f["presents"] for f in frames),
                slots={str(i):dict(bytes=len(data), sha256=sha256(data).hexdigest())
                       for i,data in payloads.items()}, load=rows[4].get("load", []))
