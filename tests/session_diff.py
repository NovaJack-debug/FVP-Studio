"""Check startup, device reset, every message and shutdown in the same x86 instance."""
import argparse
from pathlib import Path
from session_cases import trials, report
from layout import DB, read_json, require, select_games, json_text
from render_diff import compare_calls
from session_oracle import SessionReference
from support import DEFAULT_MODEL


def same(data, model, label):
    if data == model:
        return
    first = next((i for i,(a,b) in enumerate(zip(data,model)) if a!=b),min(len(data),len(model)))
    raise ValueError(f"{label} system file differs at {first} ({len(data)} vs {len(model)})")


def compare(image, name, obs):
    ref = SessionReference(image,obs.case)
    initial = ref.begin(obs.previous)
    require(initial==obs.initial, f"{name} startup {initial} vs {obs.initial}")
    for i,(step,model) in enumerate(zip(obs.case.steps,obs.rows,strict=True),1):
        label = f"{name} step {i}"
        row = ref.step(step)
        require(set(row)|{"graph_updates"} == set(model) and not model["graph_updates"],label+" keys")
        for key,value in row.items():
            if key=="calls":
                compare_calls(value,model[key],label)
            else:
                require(value==model[key],f"{label} {key}: {value} vs {model[key]}")
    if obs.saved:
        require(ref.saves.writes==ref.saves.loads==ref.resumes==1,name+" slot replay")
        same(ref.settings.disk["settings"],obs.saved,name+" after save")
    else:
        require(not ref.saves.writes and not ref.saves.loads,name+" unexpected save")
    same(ref.finish(),obs.closed,name+" after exit")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folders",nargs="+")
    parser.add_argument("--model",type=Path,default=DEFAULT_MODEL)
    parser.add_argument("--also-model",type=Path)
    parser.add_argument("--write",action="store_true")
    args = parser.parse_args()
    runs = trials(args.model.resolve())
    if args.also_model:
        require(runs==trials(args.also_model.resolve()),"window startup models disagree")
    results = report(runs)
    counts = results["per_image"]
    profiles = []
    for p,image,_ in select_games(args.folders,all_seven=args.write):
        for name,obs in runs.items():
            compare(image,name,obs)
        profiles.append(p["id"])
        print(f"{p['id']:10} {counts['boots']} starts, {counts['steps']} iterations, "
              f"{counts['frames']} presents, {counts['bytes']:,} system bytes",flush=True)
    if args.write:
        results["verified_profiles"] = profiles
        (DB/"sessions.json").write_text(json_text(results),encoding="utf-8",newline="\n")
    else:
        saved = read_json("sessions")
        require(all(saved[k]==v for k,v in results.items()),"window startup results changed")
        require(set(profiles)<=set(saved["verified_profiles"]),"unverified window startup profile")


if __name__ == "__main__":
    main()
