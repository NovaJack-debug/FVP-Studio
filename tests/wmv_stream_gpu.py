"""Decode beyond the export limit, compare HAL readbacks and interrupt queued video."""
import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from film_cases import HD, UHD, messages
from film_gpu import check_image
from layout import DB, json_text, read_json, require
from player_gpu import validate
from presenter_diff import pixels
from slot_cases import binary
from support import DEFAULT_MODEL, run, screen_args
import timed_movies
import wmv_input
import wmv_streams


def verify(model,root,mode,source,check):
    clip,meta=wmv_streams.decoded(model,root,source,mode,check)
    size=(clip.width,clip.height)
    stride=clip.width*clip.height*3
    report={"source":meta}
    variants={"native":size}
    if size==UHD:
        variants["align"]=HD
    for name,canvas in variants.items():
        case,draws=wmv_streams.full(clip,canvas)
        expected=timed_movies.predict(model,case,draws,source)
        script,options=timed_movies.prepare(root,case,source)
        stream=messages(case.steps)
        command=["play",script,"--replay=%dx%d"%case.monitor,
                 "align-2x" if name=="align" else "studio",*options]
        actual=run(model,command,stdin=stream)
        stats,frames,_=validate(actual,expected,case,name)
        require(len(frames)==len(draws) and all(f["scene"]==f["back"]==list(size) and
                not f["different"] for f in frames),"bad scene or back buffer")
        end=actual[-1]
        require(end["video"]==dict(received=clip.count+1,overwritten=0,complete=1,seeks=1),
                "seek or frame count")
        require(end["video_cache"]==3*stride,"unexpected pool size")
        stats.update(cache=end["video_cache"],video=end["video"],captures={})
        for n,d in enumerate(draws,1):
            if d.visible is not None and str(d.visible) not in meta["selected"]:
                continue
            raw=binary(model,[*command,"--bmp="+str(n)],stream)
            stats["captures"][str(n)]=check_image(pixels(raw,*size),size,clip,d.visible)
        expect=stats["captures"]
        require(expect["2"]==expect[str(len(draws))] and expect["1"]!=expect["2"],
                "reset did not restore first frame")
        require(len(set(expect.values()))==len(meta["selected"])+1,"missing WMV pattern")
        stats["pixels"]=size[0]*size[1]*len(expect)
        report[name]=stats
        print(f"{mode:6} {name:7} {len(frames)} frames, {len(expect)} captures, "
              f"{stats['pixels']:,} pixels, {stats['cache']:,} cached bytes",flush=True)
    if "align" in report:
        require(report["native"]["captures"]==report["align"]["captures"],"different UHD paths")
    case=wmv_streams.interrupted(clip)
    script,opts=timed_movies.prepare(root,case,source)
    stream=messages(case.steps)
    rows=run(model,["pump",script,*screen_args((case.canvas,case.monitor)),"--graph-pixels",*opts],stdin=stream)
    require(rows[-1]["film"][4:7]==[4,4,3],"expected 3 early stops")
    actual=run(model,["play",script,"--replay=%dx%d"%case.monitor,*opts],stdin=stream)
    stats,frames,_=validate(actual,rows,case,mode)
    require(actual[-1]["video"]==dict(received=4,overwritten=0,complete=0,seeks=0) and
            actual[-1]["video_cache"]<=3*stride,"stale stream")
    sums=[r["back_rgb32"] for r in frames]
    require(len(set(sums))==2 and len(set(sums[1::3]))==1 and sums[0]!=sums[1],"bad restart")
    report["interrupt"]=stats
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model",type=Path,default=DEFAULT_MODEL)
    parser.add_argument("--also-model",type=Path)
    parser.add_argument("--fixture",type=Path,default=DEFAULT_MODEL.parent/"fvp-wmv-fixture.exe")
    parser.add_argument("--write",action="store_true")
    parser.add_argument("--strict",action="store_true")
    args=parser.parse_args()
    require(not args.write or args.also_model,"verify both architectures before writing")
    report={}
    with TemporaryDirectory(prefix="wmv-stream-") as folder:
        root=Path(folder)
        for mode in ("uhd","long"):
            source=wmv_input.generate(args.fixture.resolve(),root,mode)
            report[mode]=verify(args.model.resolve(),root,mode,source,False)
            if args.also_model:
                other=verify(args.also_model.resolve(),root,mode,source,True)
                require(report[mode]==other,"different WMV stream results")
    if args.strict:
        require(report==read_json("wmv_stream_gpu"),"WMV stream decoder or local hardware changed")
    if args.write:
        (DB/"wmv_stream_gpu.json").write_text(json_text(report),encoding="utf-8",newline="\n")


if __name__=="__main__":
    main()
