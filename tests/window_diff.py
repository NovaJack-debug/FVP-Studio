"""Check outer-loop messages, script observations and D3D9 order in each image."""
import argparse
from pathlib import Path

from window_cases import cases, predictions, summary
from support import DEFAULT_MODEL
from layout import DB, json_text, read_json, require, select_games
from window_oracle import WindowReference
from render_diff import compare_calls


def compare(image, name, c, expected):
    ref = WindowReference(image, c.script, c.canvas, c.monitor, c.hold, c.mounts)
    for i, (step, model) in enumerate(zip(c.steps, expected), 1):
        label = f"{name} step {i} {step}"
        actual = ref.step(step)
        require(set(actual) == set(model), label + " keys")
        for k, value in actual.items():
            if k == "calls":
                compare_calls(value, model[k], label)
            else:
                require(value == model[k], f"{label} {k}: x86 {value} vs model {model[k]}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, default=DEFAULT_MODEL)
    parser.add_argument("--write", action="store_true")
    parser.add_argument("folders", nargs="+")
    args = parser.parse_args()
    outputs = predictions(args.model.resolve())
    report = summary(outputs)
    profiles = []
    for p, image, _ in select_games(args.folders, all_seven=args.write):
        for name, c in cases().items():
            compare(image, name, c, outputs[name])
        profiles.append(p["id"])
        n = report["per_image"]
        print(f"{p['id']:10} {len(outputs)} cases, {n['steps']} steps, {n['sweeps']} sweeps, "
              f"{n['presents']} presents, {n['resets']} resets, {n['records']} records", flush=True)
    if args.write:
        report["verified_profiles"] = profiles
        (DB / "window.json").write_text(json_text(report), encoding="utf-8", newline="\n")
    else:
        stored = read_json("window")
        require(all(stored[k] == v for k, v in report.items()), "different window results")
        require(set(profiles) <= set(stored["verified_profiles"]), "unverified image")


if __name__ == "__main__":
    main()
