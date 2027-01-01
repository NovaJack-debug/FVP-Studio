"""Verify the interactive comparison script in the pinned x86 outer loop."""
import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from slider_cases import trial, messages
from idle_oracle import ChartReference
from idle_diff import compare
from support import DEFAULT_MODEL, digest, run, screen_args
from layout import DB, json_text, read_json, require, select_games


def predictions(model,case):
    with TemporaryDirectory() as temp:
        source = Path(temp)/"chart.hcb"
        asset = Path(temp)/"chart.bin"
        source.write_bytes(case.script)
        asset.write_bytes(case.mounts[0][2])
        args = ["pump",source,*screen_args((case.canvas,case.monitor)),
                "--bin","art",asset,"--graph-pixels"]
        return run(model,args,stdin=messages(case.steps))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model",type=Path,default=DEFAULT_MODEL)
    parser.add_argument("--also-model",type=Path)
    parser.add_argument("--write",action="store_true")
    parser.add_argument("folders",nargs="+")
    args = parser.parse_args()
    case = trial()
    outputs = predictions(args.model.resolve(),case)
    if args.also_model:
        require(outputs == predictions(args.also_model.resolve(),case), "different slider traces")
    timeline = [dict(index=i+1,step=list(step),position=row["variables"][0][1],
                     state=row["state"],slot=row["checkpoint"],view=row["output"],mode=row["modes"][2],
                     presents=sum(c[0]=="present" for c in row["calls"]),records=len(row["calls"]))
                for i,(step,row) in enumerate(zip(case.steps,outputs,strict=True))]
    report = dict(timeline=timeline,steps=len(outputs),digest=digest(outputs),
                  records=sum(t["records"] for t in timeline),
                  frames=sum(t["presents"] for t in timeline))
    profiles = []
    for p,image,_ in select_games(args.folders,all_seven=args.write):
        checks = compare(image,"slider",case,outputs,ChartReference)
        require(report.setdefault("checks",checks)==checks, "different slider results")
        profiles.append(p["id"])
        print(f"{p['id']:10} {len(outputs)} steps, {report['records']} calls, "
              f"{checks['tile_bytes']} tile bytes, {checks['text_bytes']} text bytes",flush=True)
    if args.write:
        report["verified_profiles"] = profiles
        (DB/"slider.json").write_text(json_text(report),encoding="utf-8",newline="\n")
    else:
        stored = read_json("slider")
        require(all(stored[k]==v for k,v in report.items()), "slider trace changed")
        require(set(profiles)<=set(stored["verified_profiles"]), "unverified image")


if __name__ == "__main__":
    main()
