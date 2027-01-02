"""Check every decoded movie frame in a real D3D9 window and wait for timed EOF."""
import argparse
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

from film_cases import SMALL, messages
from film_gpu import check_image
from layout import DB, json_text, read_json, require
from player_gpu import validate
from presenter_diff import pixels
from slot_cases import binary
from support import DEFAULT_MODEL, run
import timed_movies
import wmv_input


def live(model,source,root):
    script=root/"once.hcb"
    script.write_bytes(timed_movies.play_once())
    start=monotonic()
    rows=run(model,["play",script,"--hidden=1000","--movie-wmv","clip",source])
    elapsed=monotonic()-start
    end=rows[-1]
    require(end["hidden"] and not end["replay"] and 1<end["frames"]<1000 and
            end["video"]["complete"]==1 and end["video"]["received"]==12 and
            end["video"]["seeks"]==0 and 1.19<=elapsed<30,"real movie clock")
    require(all(f["scene"]==f["back"]==list(SMALL) and not f["different"] for f in rows[:-1]),
            "real movie output")
    print(f"real clock: {end['frames']} submissions, {elapsed:.3f}s including startup, "
          f"{end['video']['overwritten']} intermediate samples",flush=True)
    # The rate is deliberately not part of the fixed machine report.
    return dict(complete=1,received=12,seeks=0)


def verify(model,source,root):
    clip,meta=wmv_input.decode(model,source)
    data={}
    for name,(case,draws) in timed_movies.cases(clip).items():
        expected=timed_movies.predict(model,case,draws,source)
        script,options=timed_movies.prepare(root,case,source)
        stream=messages(case.steps)
        command=["play",script,"--replay=960x760",*options]
        actual=run(model,command,stdin=stream)
        stats,frames,_=validate(actual,expected,case,name)
        require(len(frames)==len(draws) and all(f["scene"]==f["back"]==list(SMALL) and
                not f["different"] for f in frames),"unexpected screen")
        stats["video"]=actual[-1]["video"]
        timeline=timed_movies.summary(draws,expected)
        require(stats["video"]==dict(complete=timeline["ends"],received=timeline["samples"],
                overwritten=timeline["samples"]-timeline["uploads"],seeks=timeline["seeks"]),
                name+" movie events")
        captures=[]
        for n,d in enumerate(draws,1):
            bmp=binary(model,[*command,"--bmp="+str(n)],stream)
            captures.append(check_image(pixels(bmp,*SMALL),SMALL,clip,d.visible))
        stats["captures"]=captures
        stats["pixels"]=len(captures)*SMALL[0]*SMALL[1]
        data[name]=stats
        print(f"{name:8} {len(captures)} captures, {stats['pixels']:,} pixels",flush=True)
    require(len(set(data["pace"]["captures"]))==13,"expected twelve distinct frames plus blank")
    total={k:sum(r[k] for r in data.values()) for k in ("frames","messages","sweeps","paints","pixels")}
    return dict(wmv=meta,cases=data,total=total,live=live(model,source,root))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model",type=Path,default=DEFAULT_MODEL)
    parser.add_argument("--also-model",type=Path)
    parser.add_argument("--fixture",type=Path,default=DEFAULT_MODEL.parent/"fvp-wmv-fixture.exe")
    parser.add_argument("--write",action="store_true")
    parser.add_argument("--strict",action="store_true")
    args=parser.parse_args()
    require(not args.write or args.also_model,"verify both architectures before writing")
    with TemporaryDirectory(prefix="wmv-hal-") as folder:
        root=Path(folder)
        source=wmv_input.generate(args.fixture.resolve(),root)
        report=verify(args.model.resolve(),source,root)
        if args.also_model:
            require(report==verify(args.also_model.resolve(),source,root),"different WMV captures")
    if args.strict:
        require(report==read_json("wmv_gpu"),"WMV decoder or hardware changed")
    if args.write:
        require(report["wmv"]==read_json("wmv")["wmv"],"WMV input changed")
        (DB/"wmv_gpu.json").write_text(json_text(report),encoding="utf-8",newline="\n")
    print(report["total"])


if __name__=="__main__":
    main()
