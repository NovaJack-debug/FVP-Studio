"""Synthetic multi-slot resources, tile boundary edits and scene scripts."""
from collections import Counter
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
import struct
from tempfile import TemporaryDirectory

from fixtures import Fixture, archive, compressed, frame_text, require, sample
from support import run, screen_args

TICKS = (16, 16, 16, 1, 4, 11, 5, 16, 16, 16, 16, 16, 16, 16)
CANVAS = {0: (640,480), 14: (1920,1080), 17: (3840,2160)}
SIZES = {"ground": (291,263,0), "glass": (262,259,1),
         "swap": (33,29,0), "strip": (8,7,2)}
ALPHA = (0, 1, 63, 127, 128, 129, 191, 254, 255)


def client(mode):
    return (1280,960) if mode == 0 else CANVAS[17]


def timeline(mode):
    return [sample(t, client=client(mode)) for t in TICKS]


def stage(mode=14):
    f = Fixture(mode=mode).label("main").emit("init",0,0)
    f.call("WindowMode", 0 if mode == 17 else 1)
    scale = 1 if mode == 17 else 2
    w,h = client(mode)
    # The BIN load order is deliberately different from sorted slot order.
    f.call("GraphLoad", 21, "art/ground").call("GraphLoad", 3, "art/glass")
    for layer, slot, dx, dy in ((4,21,300,288), (5,3,286,276), (8,3,562,276)):
        f.call("PrimSetSprt", layer, slot, (w-dx)//scale, (h-dy)//scale)
        f.call("PrimSetRS", layer, 0, 1000//scale).call("PrimGroupIn", layer, 0)
    f.call("ThreadNext")
    f.call("PrimSetAlpha", 5, 173).call("PrimSetBlend", 5, 1).call("ThreadNext")
    f.call("GraphRGB", 3, 30, 145, 100).call("ThreadNext")
    f.call("PartsAssign", 1, 3).call("PartsLoad", 1, "art/strip")
    f.call("PartsSelect", 1, 1).call("PartsMotion", 1, 2, 21).call("ThreadNext")
    f.call("ThreadNext").call("ThreadNext").call("ThreadNext")
    f.call("PartsLoad", 1, None).call("PrimSetBlend", 5, 0)
    f.call("GraphLoad", 3, "art/glass").call("ThreadNext")
    f.call("GraphLoad", 3, "art/swap").call("ThreadNext")
    f.call("GraphLoad", 3, None).call("GraphRGB", 3, 200, 0, 20).call("ThreadNext")
    f.call("GraphLoad", 3, "art/swap").call("GraphLoad", 3, "art/glass").call("ThreadNext")
    f.call("GraphRGB", 3, 200, 0, 20).call("GraphRGB", 3, 100, 100, 15)
    f.call("GraphRGB", 21, 110, 123, 34).call("ThreadNext")
    f.call("PrimSetAlpha", 5, 0).call("PrimSetDraw", 8, 0).call("ThreadNext")
    f.call("GraphLoad", 21, None).call("GraphLoad", 3, None)
    return f.call("ThreadNext").emit("ret").finish()


@lru_cache(maxsize=4)
def raw(key):
    w,h,kind = SIZES[key]
    part = kind == 2
    frames = 3 if part else 1
    dx,dy = (254,252) if part else (0,0)
    data = bytearray(struct.pack("<4sHHhhhh4xh10x", b"NVSG",1,kind,w,h,dx,dy,frames))
    for z in range(frames):
        for y in range(h):
            for x in range(w):
                if not kind:
                    data.extend(((x+13*y+55)&255, (3*x+y+11)&255, (x^y^123)&255))
                else:
                    data.extend(((x+3*y+69*z)&255, (y+5*x+87*z)&255, (x^y^211^z)&255,
                                 ALPHA[(x+2*y+3*z)%len(ALPHA)]))
    return bytes(data)


@lru_cache(maxsize=1)
def pack():
    return archive({k: compressed(raw(k)) for k in SIZES})


def sequence(model, mode=14, detail="--graph-pixels", adapter=None, script=None, samples=None, assets=None):
    with TemporaryDirectory() as tmp:
        src, file = (Path(tmp)/f"tiles.{suffix}" for suffix in ("hcb","bin"))
        src.write_bytes(script or stage(mode))
        file.write_bytes(pack() if assets is None else assets)
        opts = [x for x in (detail, adapter) if x]
        return run(model, ["sequence", src, *screen_args([client(mode)]), "studio", *opts,
                           "--bin", "art", file], stdin=frame_text(samples or timeline(mode)).encode())


DYNAMIC = (
    ((19, 86, 205, 255), 255),
    ((-1, 256, 400, 211), 167),
    ((True, 64.0, None, 255), 123),
    ((44, 215, 71, "x"), 255),
    ((121, 45, 78, 255), 0),
    ((55, -8, 504, -1), 100),
)


def colors(base=11, mode=14):
    f = Fixture(mode=mode,counts=(base,9)).label("main").emit("init",0,0)
    f.call("WindowMode", 0 if mode == 17 else 1)
    k = 2 if mode == 17 else 1
    for i, value in enumerate((212, 35, 151, 88)):
        f.push(value).emit("setglobal",5+i)
    f.call("ColorSet",255,30,51,72,127)
    for layer, index, x in ((7,-1,300),(6,255,60)):
        f.call("PrimSetTile",layer,index,x*k,61*k,200*k,180*k).call("PrimGroupIn",layer,0)
    for values, alpha in DYNAMIC:
        for i,value in enumerate(values):
            f.push(value).emit("setglobal",base+5+i)
        f.call("PrimSetAlpha",7,alpha).call("ThreadNext")
    return f.emit("ret").finish()


def ramp():
    """256 scan lines. Texture alpha is x and sprite opacity is y."""
    f = Fixture(mode=0).label("main").emit("init",0,0)
    f.call("GraphLoad", 3, "art/ramp")
    f.push(0).emit("setglobal",0)
    f.label("line").emit("global",0).push(1).emit("add").emit("setglobal",1)
    f.emit("global",1).push(3).push(0).emit("global",0).emit("sys","PrimSetSprt")
    f.emit("global",1).emit("global",0).emit("sys","PrimSetAlpha")
    f.emit("global",1).push(0).emit("sys","PrimGroupIn")
    f.emit("global",1).emit("setglobal",0).emit("global",0).push(256)
    f.emit("lt").emit("jz","done").emit("jmp","line")
    return f.label("done").call("ThreadNext").emit("ret").finish()


def ramp_asset():
    return struct.pack("<4sHHhh20x", b"NVSG",1,1,256,1) + b"".join(
        bytes((255,255,255,x)) for x in range(256))


def native_header():
    rows = ["// Generated from the two original scripts in tests/graph_cases.py.", "#pragma once"]
    for data, key in ((stage(14), "hd"), (stage(17), "uhd"), (ramp(), "alpha")):
        rows.append(f"constexpr unsigned char graph_{key}_hcb[] = {{")
        rows.extend("    " + ", ".join(f"0x{b:02x}" for b in data[i:i+16]) + ","
                    for i in range(0, len(data), 16))
        rows.append("};")
    rows.append("constexpr int graph_ticks[] = {" + ", ".join(map(str, TICKS)) + "};")
    return "\n".join(rows) + "\n"


def color_rows(model, base, mode):
    return sequence(model, mode, None, script=colors(base,mode),
                    samples=[sample(16) for _ in DYNAMIC])


def color_summary(rows):
    values = []
    for row in rows:
        solids = [c for c in row["calls"] if c[0] == "solid"]
        require(solids[-1][1][4] == 0x7f1e3348, "constant tile changed")
        values.append(solids[0][1][4] if len(solids) == 2 else None)
    require(values == [0xff1356cd, 0x8aff0090, 0x7b000000, 0x002cd747, None, 0x6437f8f8],
            "expected RGBA low bytes and truncated alpha")
    return dict(argb=values, frames=len(rows), records=sum(len(row["calls"]) for row in rows),
                draws=sum(c[0] in ("draw","solid") for row in rows for c in row["calls"]))


def ramp_prediction(model):
    data = ramp_asset()
    with TemporaryDirectory() as tmp:
        src = Path(tmp)/"alpha.hcb"
        src.write_bytes(ramp())
        asset = src.with_suffix(".nvsg")
        asset.write_bytes(data)
        row, = run(model, ["sequence", src, "640x480", "--graph-pixels",
                           "--loose", "art/ramp", asset],
                   stdin=frame_text([sample(1,client=CANVAS[0])]).encode())
    return row


def modulate(a, b):
    level = a*b*4096 // (255*255)
    return (level*255+2047) // 4096


def alpha_summary(table):
    require(len(table) == 65536, "alpha table size")
    plain, fitted = Counter(), Counter()
    for i, value in enumerate(table):
        y,x = divmod(i,256)
        plain[value-(x*y+127)//255] += 1
        fitted[value-modulate(x,y)] += 1
    require(table[255::256] == table[255*256:] == bytes(range(256)), "opaque endpoints")
    return dict(pairs=len(table), sha256=sha256(table).hexdigest(), sample=table[173*256+129],
                nearest_diff=len(table)-plain[0], measured_diff=len(table)-fitted[0],
                nearest_delta={str(k):v for k,v in sorted(plain.items())})


def alpha_hardware(paths):
    a,b = (json.loads(p.read_text(encoding="ascii")) for p in paths)
    require(a == b and a["case"] == "alpha" and a["draws"] == 255, "different alpha sweeps")
    return alpha_summary(bytes.fromhex(a["values"]))


def hardware(paths, cases):
    a,b = (list(map(json.loads, p.read_text(encoding="ascii").splitlines())) for p in paths)
    n = len(TICKS)
    require(a == b and len(a) == n*2, "GPU builds or frame count")
    frames = []
    patches = []
    for i, (direct, aligned) in enumerate(zip(a[:n],a[n:],strict=True)):
        for key,row,mode in (("direct",direct,"uhd"),("aligned",aligned,"hd")):
            native = cases[mode]["frames"][i]
            require(row["case"] == key and row["back"] == [3840,2160] and
                    all(row[k] == native[k] for k in ("frame","live","draws","edits")),
                    "unexpected GPU frame")
            require(row["scene_rgb32"] == row["back_rgb32"] and
                    row["scene_exact"] == row["back_exact"] and row["max_error"] <= 1,
                    "GPU scene or presentation")
        require(all(direct[k] == aligned[k] for k in ("patch","back_exact","back_rgb32","nearest_diff")),
                "old coordinates changed output")
        patch = direct["patch"]
        require(len(bytes.fromhex(patch)) == 48*20*3, "invalid crop")
        if patch not in patches:
            patches.append(patch)
        frames.append(dict(frame=i+1, patch=patches.index(patch), rgb32=direct["back_rgb32"],
                           exact=direct["back_exact"], max_error=direct["max_error"],
                           nearest_diff=direct["nearest_diff"]))
    require(len({row["patch"] for row in frames[3:7]}) == 4, "parts edits missing from GPU")
    return dict(frames=len(a), pixels=len(a)*3840*2160, timeline=frames,
                nearest_diff=sum(r["nearest_diff"] for r in frames),
                measured_diff=sum(3840*2160-r["exact"] for r in frames),
                region=[3776,2126,48,20], rgb24=patches)
