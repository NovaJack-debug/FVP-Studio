"""Compare the 4K thumbnail reductions and the first restored rotation, on D3D9."""
import argparse
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

import preview_cases as pc
from layout import DB,read_json,json_text,require
from presenter_diff import replay,pixels
from rotation_gpu import checksum,encode
from support import DEFAULT_MODEL,run
from window_cases import messages,idle

WAYS = (("logical",14,False),("corrected",14,True),("direct",17,False))


def output(model,mode,fix,number=0,dial=False):
    args = ["studio"]+(["align-2x"] if mode==14 else [])+(["--uhd-preview"] if fix else [])
    script = pc.rt.script(mode) if dial else pc.series(mode)
    frames = pc.rt.timeline()[:5] if dial else pc.frames()
    return replay(model,script,frames,args,[("--bin","art",pc.rt.assets())],preview=number)


def samples(a,b,w,h):
    scans = [bytearray() for _ in range(3)]
    for y in range(h):
        for scan in scans:
            scan.append(0)
        for x in range(w):
            p = 4*(y*w+x)
            left,right = a[p:p+3][::-1],b[p:p+3][::-1]
            scans[0].extend(left)
            scans[1].extend(right)
            scans[2].extend((245,166,63) if left!=right else (11,26,49))
    return [encode(w,h,scan) for scan in scans]


def player(model,series,back):
    """Move one device reset across the first thumbnail in each coordinate system."""
    stream = messages([idle()]*len(back)+[("quit",)])
    result = {}
    with TemporaryDirectory() as temp:
        main,art = Path(temp)/"previews.hcb",Path(temp)/"art.bin"
        art.write_bytes(pc.rt.assets())
        for mode in (14,17):
            main.write_bytes(pc.series(mode))
            for fit in (False,True):
                cmd = ["play",main,"studio","--replay=3840x2160","--bin","art",art]
                if mode==14:
                    cmd.extend(["align-2x","--uhd-preview"])
                if fit:
                    cmd.append("--fit")
                rows = run(model,cmd,stdin=stream)
                frames = [r for r in rows if r["backend"]=="d3d9"]
                require([q["back_rgb32"] for q in frames]==back,"player back buffer changed")
                previews = [q["preview_rgb32"] for q in frames if q["previews"]]
                expected = [p["native_checksum"] for p in series]
                late = (mode==14)!=fit
                if late:
                    expected[0] = checksum(bytes(96*72*4))
                require(previews==expected and frames[0]["resets"]==int(fit) and
                        frames[1]["resets"]==int(fit)+int(late), "player reset or thumbnail order")
                result[str(mode)+("_fit" if fit else "_window")] = dict(frames=len(frames),
                    resets=frames[-1]["resets"],reset_before_capture=late,first_rgb32=previews[0])
    return result


def measure(model):
    raws, measured = {}, {}
    for name,mode,fix in WAYS:
        rows = output(model,mode,fix)
        require(len(rows)==len(pc.frames()) and not rows[0]["previews"] and
                all(r["different"]==0 and r["back"]==[3840,2160] for r in rows) and
                all(r["previews"]==1 for r in rows[1:]),"4K path")
        measured[name] = dict(back=[r["back_rgb32"] for r in rows],
                              peak_bytes=max(r["peak_bytes"] for r in rows))
        shots = []
        for i,size in enumerate(pc.SIZES,1):
            data = pixels(output(model,mode,fix,i),*size)
            require(checksum(data)==rows[i]["preview_rgb32"],"captured the wrong thumbnail")
            shots.append(data)
        # The save in the dial test observes the 675 frame, drawn immediately
        # before the 900 frame that goes into the slot. Test with an unrelated
        # script that first renders an identical 675-unit still.
        dial = pixels(output(model,mode,fix,1,True),96,72)
        require(dial==shots[0],"thumbnail source or capture order changed")
        raws[name] = shots
        print(model.name,name,len(shots)+1,"captures",flush=True)
    require(measured["logical"]["back"]==measured["corrected"]["back"]==measured["direct"]["back"],
            "preview affected the main image")
    require(raws["corrected"]==raws["direct"], "different native and corrected preview")
    points = []
    for i,((w,h),angle) in enumerate(zip(pc.SIZES,pc.ANGLES,strict=True)):
        a,b = raws["logical"][i],raws["direct"][i]
        diff = sum(a[n:n+4]!=b[n:n+4] for n in range(0,len(a),4))
        points.append(dict(size=[w,h],input_angle=angle,source_angle=angle%3600,pixels=w*h,logical_differences=diff,
                           corrected_differences=0,logical_sha256=sha256(a).hexdigest(),
                           native_sha256=sha256(b).hexdigest(),logical_checksum=checksum(a),
                           native_checksum=checksum(b)))
    require(any(p["logical_differences"] for p in points),"empty control")
    result = dict(ways=measured,series=points,captures=3*(len(points)+1),
                  compared_pixels=sum(p["pixels"] for p in points),
                  differences=sum(p["logical_differences"] for p in points))
    result["samples"] = samples(raws["logical"][0],raws["direct"][0],*pc.SIZES[0])
    result["player"] = player(model,points,measured["direct"]["back"])
    print(result["compared_pixels"],"pixels,",result["differences"],"changes before and 0 after",flush=True)
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model",type=Path,default=DEFAULT_MODEL)
    p.add_argument("--also-model",type=Path)
    p.add_argument("--strict",action="store_true")
    p.add_argument("--write",action="store_true")
    args=p.parse_args()
    require(not args.write or args.also_model,"need two architectures")
    data=measure(args.model.resolve())
    if args.also_model:
        other=args.also_model.resolve()
        require(other!=args.model.resolve() and measure(other)==data,"different architectures")
    if args.strict:
        require(read_json("preview_gpu")==data,"different recorded previews")
    if args.write:
        (DB/"preview_gpu.json").write_text(json_text(data),encoding="utf-8",newline="\n")


if __name__=="__main__":
    main()
