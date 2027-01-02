"""Supply each full decoded WMV3 frame to the original x86 RGB24 callback."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory

from idle_diff import compare
from layout import DB, json_text, read_json, require, select_games
from movie_types import GOOD
from support import DEFAULT_MODEL
from timed_film_oracle import TimedReference
import timed_movies
import wmv_input
import wmv_streams


def verify(args):
    image,case,draws,rows=args
    ref=TimedReference(image,case,draws,GOOD)
    compare(image,"wmv-uhd",case,rows,lambda image,case:ref)
    require(ref.index==len(draws) and not ref.overwritten,"missing UHD sample")
    return image.profile["id"],dict(presents=ref.hits[0x42C4B0],samples=ref.hits[0x421C90],
                                   textures=ref.hits[0x421F50],seeks=ref.hits[0x4222B7],pixels=ref.checked)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model",type=Path,default=DEFAULT_MODEL)
    parser.add_argument("--also-model",type=Path)
    parser.add_argument("--fixture",type=Path,default=DEFAULT_MODEL.parent/"fvp-wmv-fixture.exe")
    parser.add_argument("--write",action="store_true")
    parser.add_argument("--jobs",type=int,choices=range(1,8),default=1)
    parser.add_argument("folders",nargs="+")
    args=parser.parse_args()
    require(not args.write or args.also_model,"verify both architectures before writing")
    with TemporaryDirectory(prefix="wmv-uhd-") as folder:
        root=Path(folder)
        path=wmv_input.generate(args.fixture.resolve(),root,"uhd")
        clip,meta=wmv_streams.decoded(args.model.resolve(),root,path,"uhd")
        case,draws=wmv_streams.full(clip)
        rows=timed_movies.predict(args.model.resolve(),case,draws,path)
        if args.also_model:
            other=args.also_model.resolve()
            require(wmv_streams.decoded(other,root,path,"uhd",True)==(clip,meta) and
                    timed_movies.predict(other,case,draws,path)==rows,"different UHD model results")
        report=dict(source=meta,playback=timed_movies.summary(draws,rows))
        profiles=[]
        pairs=((image,case,draws,rows) for _,image,_ in select_games(args.folders,all_seven=args.write))
        with ProcessPoolExecutor(max_workers=args.jobs) as pool:
            for name,stats in pool.map(verify,pairs):
                profiles.append(name)
                require(report.setdefault("native",stats)==stats,"different EXE results")
                require(stats["samples"]==report["playback"]["samples"] and stats["textures"]==1 and
                        stats["pixels"]==stats["samples"]*3840*2160 and stats["seeks"]==1,"sample totals")
                print(f"{name:10} {stats['presents']} draws, {stats['samples']} samples, "
                      f"{stats['pixels']:,} UHD pixels",flush=True)
    if args.write:
        report["verified_profiles"]=profiles
        (DB/"wmv_uhd.json").write_text(json_text(report),encoding="utf-8",newline="\n")
    else:
        old=read_json("wmv_uhd")
        require(all(old[k]==v for k,v in report.items()),"WMV decoder or EXE trace changed")
        require(set(profiles)<=set(old["verified_profiles"]),"unverified image")


if __name__=="__main__":
    main()
