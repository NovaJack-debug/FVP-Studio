"""Compare every managed-object step, frame boundary and synthetic slot to pinned EXEs."""
import argparse
from pathlib import Path
from pool_cases import cases, prediction
from layout import DB, json_text, select_games, read_json, require
from native_trace import native_trace
from pool_oracle import PoolReference
from support import DEFAULT_MODEL


def verify(image, name, case, expected):
    prediction_rows, files, _ = expected
    seen = set()

    def checkpoint(frame, saves):
        for (at, n), data in files.items():
            if frame != at:
                continue
            observed = saves.disk[n]
            if data != observed:
                index = next((i for i, (x,y) in enumerate(zip(data, observed)) if x != y),
                             min(len(data), len(observed)))
                field, pos = [(k,v) for k,v in saves.layouts[n].items() if v <= index][-1]
                raise ValueError(f"{name} slot {n} mismatch in {field} at +{index-pos}")
            # A byte-identical model snapshot can now be read by the original.
            saves.disk[n] = data
            seen.add((at, n))

    rows = list(native_trace(image, case.data, frames=case.frames, schedule=True,
                             reference=PoolReference, slot_check=checkpoint))
    require(set(files) == seen, f"{name} incomplete object snapshots")
    require(len(rows) == len(prediction_rows), f"{name} trace length")
    for i, (actual, model) in enumerate(zip(rows, prediction_rows)):
        if actual != model:
            keys = [k for k in actual.keys() | model.keys() if actual.get(k) != model.get(k)]
            raise ValueError(f"{name} row {i} mismatch in {sorted(keys)}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folders", nargs="+")
    parser.add_argument("--model", type=Path, default=DEFAULT_MODEL)
    parser.add_argument("--also-model", type=Path)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    scripts = cases()
    predicted = {k: prediction(args.model.resolve(), c) for k, c in scripts.items()}
    if args.also_model:
        for k,c in scripts.items():
            require(predicted[k] == prediction(args.also_model.resolve(), c), f"model mismatch {k}")
    stats = {k:v[2] for k,v in predicted.items()}
    totals = dict(steps=sum(v["steps"] for v in stats.values()),
                  sweeps=sum(v["frames"] for v in stats.values()),
                  files=sum(len(v["slots"]) for v in stats.values()),
                  bytes=sum(x["bytes"] for v in stats.values() for x in v["slots"]))
    report = dict(cases=stats, per_image=totals)
    profiles = []
    for p, image, _ in select_games(args.folders, all_seven=args.write):
        for k,c in scripts.items():
            verify(image, k, c, predicted[k])
        profiles.append(p["id"])
        print(f"{p['id']:10} {len(stats)} scripts, {totals['steps']} instructions, "
              f"{totals['sweeps']} sweeps, {totals['files']} slots, {totals['bytes']:,} bytes",
              flush=True)
    if args.write:
        report["verified_profiles"] = profiles
        (DB / "pools.json").write_text(json_text(report), encoding="utf-8", newline="\n")
    else:
        saved = read_json("pools")
        require(all(saved[k] == v for k,v in report.items()), "changed pool report")
        require(set(profiles) <= set(saved["verified_profiles"]), "unverified pool build")


if __name__ == "__main__":
    main()
