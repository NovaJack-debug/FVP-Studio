"""Compare the pinned x86 Vorbis and worker code with one or two model builds."""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from itertools import repeat, zip_longest
from pathlib import Path
from contextlib import nullcontext

from stream_cases import cases, predictions, programs, summary
from support import DEFAULT_MODEL
from layout import BASE, DB, json_text, read_json, require, select_games
from native_trace import native_trace
from stream_oracle import OBSERVE, SilentStream


def compare(image, expected):
    profiles = image.profile["id"]
    output, scripts = expected
    hits = Counter()
    for name, (cfg, steps) in cases().items():
        ref = SilentStream(image, *cfg)
        for j, (step, model) in enumerate(zip(steps, output[name]), 1):
            actual = ref.step(step)
            require(set(actual) == set(model), "stream keys")
            for k, value in actual.items():
                if value != model[k]:
                    raise ValueError(f"{profiles} {name} #{j} {k}: x86 {value} vs model {model[k]}")
        ref.release()
        hits.update(ref.counts)
    for name, (script, kw, cfg) in programs().items():
        refs = []
        native = native_trace(image, script, stream=cfg, startup=refs.append, **kw)
        for j, (x, y) in enumerate(zip_longest(native, scripts[name]), 1):
            require(x == y, f"{profiles} HCB {name} #{j} differs")
        sound = refs[0].sound
        require(not sound.live and not sound.buffers and sound.parked is None
                and not refs[0].mounted.handles, "retained script voice")
        hits.update(sound.counts)
    require(set(hits) == set(OBSERVE), f"missing native stream probes {set(OBSERVE)-set(hits)}")
    return profiles, {str(pc-BASE): hits[pc] for pc in sorted(hits)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, default=DEFAULT_MODEL)
    parser.add_argument("--also-model", type=Path)
    parser.add_argument("--jobs", type=int, default=1, choices=range(1, 8))
    parser.add_argument("--write", action="store_true")
    parser.add_argument("folders", nargs="+")
    args = parser.parse_args()
    outputs = predictions(args.model.resolve())
    if args.also_model:
        require(outputs == predictions(args.also_model.resolve()), "model builds disagree")
    report = summary(*outputs)
    images = [e for _, e, _ in select_games(args.folders, all_seven=args.write)]
    profiles = []
    with ProcessPoolExecutor(args.jobs) if args.jobs > 1 else nullcontext() as pool:
        apply = pool.map if pool else map
        for name, hits in apply(compare, images, repeat(outputs)):
            profiles.append(name)
            require(report.setdefault("native_calls_rva", hits) == hits, "different native call counts")
            n = report["per_image"]
            print(f"{name:10} {n['steps']} steps, {n['records']} records, "
                  f"{n['filled']} bytes, {sum(hits.values())} native calls, {len(outputs[1])} scripts",
                  flush=True)
    if args.write:
        report["verified_profiles"] = profiles
        (DB / "streams.json").write_text(json_text(report), encoding="utf-8", newline="\n")
    else:
        stored = read_json("streams")
        require(all(stored[k] == v for k, v in report.items()), "different stream results")
        require(set(profiles) <= set(stored["verified_profiles"]), "unverified stream image")


if __name__ == "__main__":
    main()
