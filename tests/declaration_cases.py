"""Original metadata fixtures with one common code body and different trailing tables."""
from pathlib import Path
import struct
from tempfile import TemporaryDirectory

from fixtures import Fixture, literal, header, require
from support import run, trace, digest


def fixture(entries):
    f = Fixture(14,(3,0)).label("main").emit("init",0,0)
    f.call("WindowMode",2).emit("result").emit("setglobal",0)
    f.emit("call","function").emit("result").emit("setglobal",1).emit("ret")
    f.label("function").emit("init",0,0).push(17).push(3).emit("add").emit("retv")
    core = f.finish()
    data = bytearray(core[:-2]) + struct.pack("<h",len(entries))
    for word,tag,name in entries:
        data.extend(struct.pack("<Ib",word,tag)+literal(name))
    return bytes(data)


def cases():
    def alphabet(i):
        return 1000+i, i%9, "Item"+chr(65+i//26)+chr(65+i%26)
    return {
        "empty": [],
        "one": [(4,0,"Alpha")],
        "order": [(7,1,"Zulu"),(17,-1,"Bravo"),(27,4,"Alfa"),(1,2,"Delta")],
        "same": [(13,4,"Echo"),(99,6,"Echo"),(7,3,"Bravo"),(81,1,"Echo")],
        "native": [(0,0,"WindowMode"),(4,-128,"ColorSet"),(4294967295,127,"Title")],
        "full": [alphabet(i) for i in range(32)],
        "insert": [alphabet(i) for i in reversed(range(33))],
        "grow": [alphabet((i*11)%65) for i in range(65)],
    }


def observations(model):
    result = {}
    with TemporaryDirectory() as temp:
        source = Path(temp)/"metadata.hcb"
        for name,entries in cases().items():
            raw = fixture(entries)
            source.write_bytes(raw)
            info, = run(model,["inspect",source])
            observed = info.get("declarations",dict(records=[],order=[]))
            require(observed == header(raw).declarations, "reader disagreement")
            result[name] = dict(info=observed,trace=trace(model,raw))
    return result


def summary(outputs):
    result = {}
    for name,entry in outputs.items():
        t = entry["trace"]
        require(t == outputs["empty"]["trace"],"different body trace")
        info = entry["info"]
        result[name] = dict(declared=len(info["records"]),unique=len(info["order"]),
                            steps=len(t),digest=digest(info),execution=digest(t))
    return result
