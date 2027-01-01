"""Verify the HCB name table at the actual loader, insertion and release sites."""
import argparse
from pathlib import Path
from declaration_cases import cases, fixture, observations, summary
from declaration_oracle import DeclarationReference
from layout import DB, json_text, read_json, require, select_games
from native_trace import native_trace
from support import DEFAULT_MODEL


def exercise(image,outputs):
    observations = {}
    for key,entries in cases().items():
        targets = []
        body = list(native_trace(image,fixture(entries),reference=DeclarationReference,
                                 startup=targets.append))
        ref, = targets
        actual = ref.finish()
        require(outputs[key]["info"] == actual,key+" declarations")
        require(outputs[key]["trace"] == body,key+" execution")
        observations[key] = dict(capacities=ref.capacity,shifted=ref.moves,copied=ref.copies,
                                 released=len(ref.released))
    return observations


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model",type=Path,default=DEFAULT_MODEL)
    parser.add_argument("--also-model",type=Path)
    parser.add_argument("--write",action="store_true")
    parser.add_argument("folders",nargs="+")
    args = parser.parse_args()
    outputs = observations(args.model.resolve())
    if args.also_model:
        require(outputs==observations(args.also_model.resolve()),"different table metadata")
    stats = summary(outputs)
    report = dict(cases=stats,per_image={k:sum(t[k] for t in stats.values())
                                        for k in ("declared","unique","steps")})
    profiles = []
    for profile,image,raw in select_games(args.folders,all_seven=args.write):
        from hcb import header
        require(not header(raw).declarations["records"],"unexpected nonempty commercial table")
        checks = exercise(image,outputs)
        require(report.setdefault("checks",checks)==checks,"different reader behavior")
        profiles.append(profile["id"])
        print(f"{profile['id']:10} {len(checks)} tables, {report['per_image']['declared']} records, "
              f"{report['per_image']['steps']} VM steps",flush=True)
    if args.write:
        report["verified_profiles"] = profiles
        (DB/"declarations.json").write_text(json_text(report),encoding="utf-8",newline="\n")
    else:
        old = read_json("declarations")
        require(all(old[k]==value for k,value in report.items()),"changed declarations")
        require(set(profiles)<=set(old["verified_profiles"]),"unverified table reader")


if __name__=="__main__":
    main()
