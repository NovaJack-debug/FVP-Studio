"""Compare procedurally generated RGB24 input to every pixel of hidden HAL captures."""
import argparse
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from film_cases import HD, UHD, SMALL, cases, predict, prepare
from layout import DB, json_text, read_json, require
from player_gpu import validate
from presenter_diff import pixels
from slot_cases import binary
from support import DEFAULT_MODEL, run
from window_cases import messages


def check_image(screen, size, clip, index):
    # Compare against the input triplets directly. No texture, draw coordinates
    # or checksum from the renderer contribute to the reference pixels.
    w,h = size
    source = clip.frame(index) if index is not None else b""
    black = b"\0\0\0\xff"*w
    sw,sh = clip.width,clip.height
    stride = (3*sw+3)&~3
    require(sw<=w and sh<=h and len(screen)==4*w*h, "film capture extent")
    for y in range(h):
        row = screen[4*y*w:4*(y+1)*w]
        if y>=sh or index is None:
            require(row==black,f"uncleared row {y}")
            continue
        start = stride*(sh-y-1)
        expected = source[start:start+3*sw]
        require(row[4*sw:]==black[4*sw:] and row[3:4*sw:4]==b"\xff"*sw and
                all(expected[k::3]==row[k:4*sw:4] for k in range(3)), f"movie frame {index}, row {y}")
    return sha256(screen).hexdigest()


def verify(model):
    # One-based presentations, zero-based source samples. None is a clear frame.
    large = {1:None,2:0,3:1,6:1,7:0}
    captures = {
        "align": {**large,4:1,5:1},
        "native": large,
        "hold": {1:None,2:None,3:0,4:1,5:2,6:2,7:2},
        "restore": {1:None,2:0,3:1,4:None,5:None,6:0,7:1,8:2,9:2,10:2},
        "automatic": {1:None,2:1,3:2,4:2,5:0,6:1,7:2,8:2,9:0},
        "replace": {1:None,2:0,3:1,4:None,5:None,6:1,10:None,11:None},
    }
    report = {}
    for name,case in cases().items():
        if name not in captures:
            continue
        expected = predict(model,case)
        size = SMALL if case.canvas==SMALL else UHD
        with TemporaryDirectory(prefix="movie-surface-") as folder:
            script,options = prepare(Path(folder),case)
            stream = messages(case.steps)
            command = ["play",script,"--replay=%dx%d"%case.monitor,
                       "align-2x" if case.canvas==HD else "studio",*options]
            data = run(model,command,stdin=stream)
            stats,frames,_ = validate(data,expected,case,name)
            require(all(f["scene"]==list(size) for f in frames),name+" unexpected scene")
            stats["back"] = [f["back"] for f in frames]
            if size == UHD:
                fitted = [[2560,1440]]*2 if name=="native" else [list(UHD)]*2
                require(stats["back"] == [list(UHD)]*3+fitted+[list(UHD)]*2,name+" fit and reset")
            if name in ("hold","replace","restore"):
                # A stop or failed open without another immediate movie draw
                # should leave no stale managed texture in the next frame.
                cut = {"hold":[(8,"clip")],"replace":[(4,"clip"),(10,"other")],
                       "restore":[(4,"clip")]}[name]
                for position,alias in cut:
                    left,right = frames[position-2:position]
                    clip = case.clips[alias]
                    require(left["textures"]==right["textures"]+1 and
                            left["texture_bytes"]-right["texture_bytes"]==clip.width*clip.height*4,
                            name+" movie allocation survived stop")
            stats["captures"] = {}
            for n,index in sorted(captures[name].items()):
                require(frames[n-1]["back"]==list(size),name+" scaled capture")
                clip = case.clips["other" if name=="replace" and n==6 else "clip"]
                bmp = binary(model,[*command,"--bmp="+str(n)],stream)
                stats["captures"][str(n)] = check_image(pixels(bmp,*size),size,clip,index)
            stats["uhd"] = len(stats["captures"]) if size==UHD else 0
            stats["pixels"] = size[0]*size[1]*len(stats["captures"])
            report[name] = stats
            print(f"{name:10} {len(frames)} frames, {len(stats['captures'])} captures, "
                  f"{stats['pixels']:,} pixels",flush=True)
    for n in large:
        require(report["align"]["captures"][str(n)]==report["native"]["captures"][str(n)],
                f"native vs aligned {n}")
    total = {k:sum(r[k] for r in report.values()) for k in
             ("messages","steps","sweeps","paints","frames","resets","uhd","pixels")}
    total["captures"] = sum(len(r["captures"]) for r in report.values())
    return dict(cases=report,total=total)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model",type=Path,default=DEFAULT_MODEL)
    parser.add_argument("--also-model",type=Path)
    parser.add_argument("--strict",action="store_true")
    parser.add_argument("--write",action="store_true")
    args = parser.parse_args()
    require(not args.write or args.also_model,"verify both architectures before writing")
    report = verify(args.model.resolve())
    if args.also_model:
        require(report==verify(args.also_model.resolve()),"different movie results")
    if args.strict:
        require(report==read_json("film_gpu"),"film GPU or local hardware changed")
    if args.write:
        (DB/"film_gpu.json").write_text(json_text(report),encoding="utf-8",newline="\n")
    print(report["total"])


if __name__ == "__main__":
    main()
