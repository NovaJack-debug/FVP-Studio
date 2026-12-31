"""Compare synthetic save/save.bin files and cold/warm startups on all pinned builds."""
import argparse
from pathlib import Path
from support import DEFAULT_MODEL
from layout import DB, require, json_text, select_games, read_json
from native_trace import native_trace
from settings_cases import MODE, predictions, summary
from settings_oracle import SettingsProbe

def compare(image, name, trial):
    probes = []

    def startup(r):
        settings = r.settings = SettingsProbe(r)
        probes.append(settings)
        initial = settings.boot(trial.previous or None, trial.origin)
        require(initial == trial.boot, f"{name} startup {initial} != {trial.boot}")
        require(settings.checks == [bool(trial.previous)], "settings presence")
        if trial.previous:
            require(settings.metrics == [7,8,4], "window metrics")
        if name == "from_save":
            require(settings.loaded_options == [0,0,3] and settings.options() == [1,1,1],
                    "saved options vs. new window defaults")

    rows = list(native_trace(image, trial.code, [MODE], frames=trial.frames, schedule=True,
                             startup=startup))
    require(len(rows) == len(trial.trace), f"{name} trace length")
    for i, (native, model) in enumerate(zip(rows, trial.trace)):
        require(native == model, f"{name} scheduler step {i+1}")
    probe, = probes
    if trial.saved:
        require(probe.writes == 1 and probe.disk["settings"] == trial.saved, f"{name} slot flush")
    else:
        require(not probe.writes, f"{name} unexpected write")
    require(probe.close() == trial.closed, f"{name} exit file")
    expected = ([3] if trial.previous else []) + ([1] if trial.saved else []) + (
        [1,5] if trial.previous or trial.saved else [1])
    require([op[0] for op in probe.operations] == expected, f"{name} virtual file operations")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, default=DEFAULT_MODEL)
    parser.add_argument("--write", action="store_true")
    parser.add_argument("folders", nargs="+")
    args = parser.parse_args()
    model = args.model.resolve()
    trials = predictions(model)
    report = summary(model, trials)
    profiles = []
    for p, image, _ in select_games(args.folders, all_seven=args.write):
        for name, trial in trials.items():
            compare(image, name, trial)
        profiles.append(p["id"])
        print(f"{p['id']:10} {len(trials)} startups, {report['files_per_image']} files, "
              f"{report['bytes_per_image']:,} bytes, {report['instructions_per_image']} steps",
              flush=True)
    if args.write:
        report["verified_profiles"] = profiles
        (DB / "settings.json").write_text(json_text(report), encoding="utf-8", newline="\n")
    else:
        stored = read_json("settings")
        require(all(stored[k] == v for k, v in report.items()), "different settings results")
        require(set(profiles) <= set(stored["verified_profiles"]), "unverified image")


if __name__ == "__main__":
    main()
