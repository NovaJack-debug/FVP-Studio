"""Full-size D3D9 readbacks for an interrupted rotation in two coordinate systems."""
import argparse
from base64 import b64encode
from hashlib import sha256
from pathlib import Path
import struct
import zlib

import rotation_cases as rt
from presenter_diff import pixels, replay
from support import DEFAULT_MODEL
from layout import DB,json_text,read_json,require

UHD = rt.CANVAS[17]
KEYS = (4,5,9,10,13,17,21)


def diagram(data):
    """Encode a grid of measured RGB points at four-pixel intervals."""
    w,h = 192,128
    scan = bytearray()
    for y in range(h):
        row = 3840*(824+4*y)
        scan.append(0)
        for x in range(w):
            p = 4*(row+1664+4*x)
            scan.extend(data[p:p+3][::-1])
    return encode(w,h,scan)


def encode(w,h,scan):
    require(len(scan)==h*(3*w+1),"RGB scanline length")
    def chunk(tag,payload):
        return struct.pack(">I",len(payload))+tag+payload+struct.pack(">I",zlib.crc32(tag+payload))
    png = (b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">IIBBBBB",w,h,8,2,0,0,0))+
           chunk(b"IDAT",zlib.compress(scan,9))+chunk(b"IEND",b""))
    return b64encode(png).decode("ascii")


def capture(model,mode,shot=0):
    args = ["studio"]+([] if mode==17 else ["align-2x"])
    return replay(model,rt.script(mode),rt.timeline(),args,[("--bin","art",rt.assets())],shot=shot)


def checksum(bgra):
    bgr = bytearray(len(bgra)//4*3)
    for channel in range(3):
        bgr[channel::3] = bgra[channel::4]
    state = 2166136261
    for b in bgr:
        state = ((state ^ b)*16777619)&0xffffffff
    return state


def measure(model):
    rows = {}
    for mode in (14,17):
        frames = capture(model,mode)
        require(len(frames)==len(rt.TICKS), "frame count")
        require(all(r["scene"]==r["back"]==list(UHD) and r["different"]==0 for r in frames),
                "4K scene to back buffer")
        require([r["frame"] for r in frames if r["previews"]]==[4], "preview")
        rows[mode] = frames
    first,second = ([frame["back_rgb32"] for frame in rows[mode]] for mode in (14,17))
    require(first==second and first[4:7]==first[9:12], "restored rotation or coordinate space mismatch")
    require(first[7]==first[8] and first[8]!=first[9] and first[3]!=first[9], "load not visible")
    captures = {}
    for n in KEYS:
        a,b = [pixels(capture(model,mode,n),*UHD) for mode in (14,17)]
        require(a==b, f"pixel disagreement at {n}")
        require(checksum(a)==first[n-1],f"BMP and live checksum differ at {n}")
        captures[str(n)] = dict(sha256=sha256(a).hexdigest(),sample=diagram(a))
        print(model.name,n,captures[str(n)]["sha256"][:12],flush=True)
    require(captures["5"]==captures["10"] and len({c["sha256"] for c in captures.values()})==len(KEYS)-1,
            "unexpected duplicate or different restored BMP")
    return dict(frames=len(first)*2,matched_pairs=len(first),back_rgb32=first,
                captures=captures,full_images=len(KEYS)*2,pixels=len(KEYS)*2*UHD[0]*UHD[1],
                preview_rgb32=[rows[mode][3]["preview_rgb32"] for mode in (14,17)])


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model",type=Path,default=DEFAULT_MODEL)
    p.add_argument("--also-model",type=Path)
    p.add_argument("--strict",action="store_true")
    p.add_argument("--write",action="store_true")
    args=p.parse_args()
    require(not args.write or args.also_model,"need both builds")
    data=measure(args.model.resolve())
    if args.also_model:
        other=args.also_model.resolve()
        require(other!=args.model.resolve() and data==measure(other),"different architectures")
    if args.strict:
        require(data==read_json("rotation_gpu"),"different GPU report")
    if args.write:
        (DB/"rotation_gpu.json").write_text(json_text(data),encoding="utf-8",newline="\n")
    print(data["frames"],"4K frames,",data["full_images"],"BMPs,",data["pixels"],"pixels per build")


if __name__=="__main__":
    main()
