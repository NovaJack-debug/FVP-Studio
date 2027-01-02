"""Compare the x86 format check, callbacks and timed draw order on seven images."""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory

from idle_diff import compare
from layout import DB, json_text, read_json, require, select_games
from movie_type_oracle import TypeReference
import movie_types
from support import DEFAULT_MODEL
from timed_film_oracle import TimedReference
import timed_movies
import wmv_input


def verify(pair):
    image,decoded,outputs,formats = pair
    checks = TypeReference(image)
    for key,raw in movie_types.cases().items():
        require(checks.inspect(raw)==formats[key],"media type mismatch "+key)
    life=checks.lifecycle(movie_types.GOOD)
    count=Counter()
    for name,(case,draws) in timed_movies.cases(decoded).items():
        ref=TimedReference(image,case,draws,movie_types.GOOD)
        compare(image,name,case,outputs[name],lambda image,case:ref)
        require(ref.index==len(draws),"missing frame")
        count.update(steps=len(case.steps),presents=ref.hits[0x42C4B0],samples=ref.hits[0x421C90],
                     overwritten=ref.overwritten,pixels=ref.checked,events=ref.hits[0x4222D7],
                     seeks=ref.hits[0x4222B7])
    return image.profile["id"],dict(lifecycle=life,per_image=dict(count))


def collect(model,source):
    decoded,meta=wmv_input.decode(model,source)
    formats=movie_types.predictions(model)
    outputs={}
    report=dict(types=movie_types.summary(formats),wmv=meta,decoded={},raw={})
    # Retain the measured center of each band, never an encoded video.
    report["centers"]=[]
    for i in range(decoded.count):
        raw=decoded.frame(i)
        def color(x,y):
            at=((decoded.height-y-1)*decoded.width+x)*3
            return raw[at:at+3][::-1].hex()
        report["centers"].append([color(x,y) for y in (8,87) for x in range(8,160,16)])
    for clip in (decoded,None):
        for name,(case,draws) in timed_movies.cases(clip).items():
            rows=timed_movies.predict(model,case,draws)
            if clip:
                require(rows==timed_movies.predict(model,case,draws,source),"WMV and mounted RGB24 differ")
                outputs[name]=rows
            report["decoded" if clip else "raw"][name]=timed_movies.summary(draws,rows)
    return report,decoded,outputs,formats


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
    with TemporaryDirectory(prefix="wmv-x86-") as folder:
        path=wmv_input.generate(args.fixture.resolve(),folder)
        report,decoded,outputs,formats=collect(args.model.resolve(),path)
        if args.also_model:
            require((report,decoded,outputs,formats)==collect(args.also_model.resolve(),path),
                    "different WMV results")
    profiles=[]
    pairs=((image,decoded,outputs,formats) for _,image,_ in select_games(args.folders,all_seven=args.write))
    with ProcessPoolExecutor(max_workers=args.jobs) as pool:
        for name,obs in pool.map(verify,pairs):
            profiles.append(name)
            require(report.setdefault("native",obs)==obs,"different EXE movie behavior")
            n=obs["per_image"]
            print(f"{name:10} {len(formats)} types, {n['samples']} samples, {n['overwritten']} overwritten, "
                  f"{n['presents']} presents, {n['pixels']:,} decoded pixels",flush=True)
    if args.write:
        report["verified_profiles"]=profiles
        (DB/"wmv.json").write_text(json_text(report),encoding="utf-8",newline="\n")
    else:
        old=read_json("wmv")
        require(all(old[k]==v for k,v in report.items()),"WMV decoder or EXE trace changed")
        require(set(profiles)<=set(old["verified_profiles"]),"unverified image")


if __name__=="__main__":
    main()
