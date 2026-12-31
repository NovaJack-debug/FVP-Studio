"""Compare independently written snapshots, then resume from the model bytes."""
import argparse
from pathlib import Path
from fixtures import save_resume
from layout import DB, json_text, read_json, require, select_games
from native_trace import native_trace
from slot_cases import CASES, MARKER, predictions
from support import DEFAULT_MODEL, options, trace


def verify(image, model, payloads, details, variant):
    transfers = 0
    reads = {}
    opened = {}
    for case, (_, points) in CASES.items():
        name = case.__name__
        seen = set()

        def replace(frame, saves):
            nonlocal transfers
            opened[name] = list(saves.operations)
            if saves.reloads:
                reads[f"{name}:{frame}"] = saves.reloads
            for at, n in points:
                if at != frame:
                    continue
                key = f"{name}:{at}:{n}"
                original, generated = saves.disk[n], payloads[key]
                require(saves.layouts[n] == details[key]["positions"], f"slot boundaries {key}")
                if original != generated:
                    mismatch = next((i for i, (x,y) in enumerate(zip(original, generated)) if x != y),
                                    min(len(original), len(generated)))
                    section = [k for k, pos in saves.layouts[n].items() if pos <= mismatch][-1]
                    raise ValueError(f"snapshot {key} {section} at byte {mismatch} differs")
                # Only independently generated, byte-verified synthetic buffers
                # enter the original read path. No host files or player saves.
                saves.disk[n] = generated
                seen.add((at, n))
                transfers += 1

        data = case()
        observed = list(native_trace(image, data, slot_check=replace, **options(name)))
        require(seen == set(points), f"missing sample {name}")
        require(observed == trace(model, data, **options(name)), f"resumed trace {name}")

    require(opened["save_overwrite"] == [[1,60,1], [1,60,0], [5,60,1], [3,60,1]],
            "slot creation / truncate / read sequence")
    require(len(payloads["save_overwrite:1:60"]) - len(payloads["save_overwrite:2:60"]) == 4,
            "shorter replacement size")

    # Swap one normal integer with a model-generated alternate save. Both
    # scripts have the same instruction boundaries and the same thread PCs.
    def swap(frame, saves):
        if frame == 1:
            saves.disk[7] = variant

    opts = options("save_resume")
    actual = list(native_trace(image, save_resume(), slot_check=swap, **opts))
    alternate = trace(model, save_resume(MARKER), **opts)
    rows = [r for r in actual if r["frame"] >= 3]
    require(rows == [r for r in alternate if r["frame"] >= 3], "replacement snapshot not restored")
    first = next(r for r in rows if "globals" in r)
    require(first["frame"] == 4 and first["globals"][0] == [2, MARKER], "alternate global not loaded")
    return dict(files=transfers, marker=MARKER, first_instruction_frame=first["frame"],
                file_operations=opened, reloads=reads)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folders", nargs="+")
    parser.add_argument("--model", type=Path, default=DEFAULT_MODEL)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    model = args.model.resolve()
    payloads, details, variant = predictions(model)
    records = dict(tests=details, bytes_per_image=sum(map(len, payloads.values())))
    profiles = []
    for profile, image, _ in select_games(args.folders, all_seven=args.write):
        check = verify(image, model, payloads, details, variant)
        require(records.setdefault("checks", check) == check, "different slot check")
        profiles.append(profile["id"])
        print(f"{profile['id']:10} {len(payloads)} slots, {records['bytes_per_image']:,} bytes,"
              f" resumed with {check['marker']}", flush=True)
    if args.write:
        records["verified_profiles"] = profiles
        (DB / "slots.json").write_text(json_text(records), encoding="utf-8", newline="\n")
    else:
        saved = read_json("slots")
        require(all(saved[k] == v for k, v in records.items()), "stale slot report")
        require(set(profiles) <= set(saved["verified_profiles"]), "unlisted image")


if __name__ == "__main__":
    main()
