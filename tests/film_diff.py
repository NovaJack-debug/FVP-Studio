"""Compare RGB24 callbacks, window draws, movie state and reloads on pinned images."""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from film_cases import cases, predictions, summary
from film_oracle import FilmReference
from idle_diff import compare
from layout import DB, json_text, read_json, require, select_games
from support import DEFAULT_MODEL


def verify(pair):
    image,outputs = pair
    hits = Counter()
    checks = Counter()
    def make(image,case):
        nonlocal ref
        ref = FilmReference(image,case)
        return ref
    for name,case in cases().items():
        ref = None
        result = compare(image,name,case,outputs[name],make)
        hits.update(ref.hits)
        checks.update(resumed=result["resumes"],pixels=ref.checked)
        del ref
    return image.profile["id"],dict(**checks,sites={f"0x{k:08X}":v for k,v in sorted(hits.items())})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model",type=Path,default=DEFAULT_MODEL)
    parser.add_argument("--also-model",type=Path)
    parser.add_argument("--write",action="store_true")
    parser.add_argument("--jobs",type=int,choices=range(1,8),default=1)
    parser.add_argument("folders",nargs="+")
    args = parser.parse_args()
    require(not args.write or args.also_model,"verify both architectures before writing")
    outputs = predictions(args.model.resolve())
    if args.also_model:
        require(outputs == predictions(args.also_model.resolve()), "different model traces")
    report = summary(outputs)
    profiles = []
    pairs = ((image,outputs) for _,image,_ in select_games(args.folders,all_seven=args.write))
    with ProcessPoolExecutor(max_workers=args.jobs) as pool:
        for profile,checks in pool.map(verify,pairs):
            require(report.setdefault("checks",checks) == checks, "different image observations")
            profiles.append(profile)
            n = report["per_image"]
            sites = checks["sites"]
            require(checks["pixels"]==n["pixels"] and checks["resumed"]==n["loads"] and
                    sites["0x00421C90"]==n["samples"] and sites["0x00421F50"]==n["textures"] and
                    sites["0x004222B7"]==n["seeks"] and sites["0x004222D7"]==n["completed"],
                    "movie callback totals")
            print(f"{profile:10} {n['steps']} steps, {n['presents']} presents, {n['samples']} samples, "
                  f"{n['pixels']:,} RGB pixels incl. {n['uhd']} UHD uploads",flush=True)
    if args.write:
        report["verified_profiles"] = profiles
        (DB/"films.json").write_text(json_text(report),encoding="utf-8",newline="\n")
    else:
        old = read_json("films")
        require(all(old[k] == v for k,v in report.items()), "film trace changed")
        require(set(profiles) <= set(old["verified_profiles"]), "unverified image")


if __name__ == "__main__":
    main()
