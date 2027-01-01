"""Compare every locked PCM sample and each buffer transition on generated input."""
import argparse
from array import array
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from contextlib import nullcontext
from itertools import repeat
from pathlib import Path

from signal_cases import cases, predictions, summary
from layout import BASE, DB, json_text, read_json, require, select_games
from signal_oracle import PROBES, SIZES, SignalStream, windows
from support import DEFAULT_MODEL


def compare(image, outputs):
    profile = image.profile["id"]
    coefficients = windows(image)
    hits, blocks, rounding = Counter(), Counter(), {}
    for name, (cfg, params, steps) in cases().items():
        rows, pcm = outputs[name]
        ref = SignalStream(image, cfg, *params)
        if name == "mono_round":
            ref.observe_rounding()
        for j, (step, model) in enumerate(zip(steps, rows), 1):
            actual = ref.step(step)
            require(set(actual) == set(model), "changed stream keys")
            for k, value in actual.items():
                if value != model[k]:
                    raise ValueError(f"{profile} {name} #{j} {k}: x86 {value} vs model {model[k]}")
        ref.release()
        require(len(ref.pcm) == len(pcm), f"{profile} {name} PCM length")
        if ref.pcm != pcm:
            pairs = zip(array("h", ref.pcm), array("h", pcm))
            i, a, b = next((i, a, b) for i, (a, b) in enumerate(pairs) if a != b)
            raise ValueError(f"{profile} {name} PCM sample {i}: x86 {a} vs model {b}")
        if name == "mono_round":
            samples = array("h", ref.pcm[:cfg[0]*2])
            require(len(ref.scaled) == len(samples) and all(round(x) == y for x, y in zip(ref.scaled, samples)),
                    "unexpected mono rounding")
            rounding = dict(case=name, rva=0x8112, samples=len(samples), index=3236,
                            before=ref.scaled[3236], after=samples[3236])
        hits.update(ref.counts_pcm)
        blocks.update(ref.blocks)
    require(set(hits) == set(PROBES) and set(blocks) == set(SIZES), "unvisited Vorbis paths")
    require(sum(blocks.values()) == hits[0x413BF0] == hits[0x412460] == hits[0x413990], "transform count")
    return profile, dict(window_values=coefficients, rounding=rounding,
                         blocks={str(n): blocks[n] for n in SIZES},
                         native_calls_rva={str(pc-BASE): hits[pc] for pc in sorted(hits)})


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
        require(outputs == predictions(args.also_model.resolve()), "different PCM or state across models")
    report = summary(outputs)
    images = [e for _, e, _ in select_games(args.folders, all_seven=args.write)]
    profiles = []
    with ProcessPoolExecutor(args.jobs) if args.jobs > 1 else nullcontext() as pool:
        apply = pool.map if pool else map
        for name, facts in apply(compare, images, repeat(outputs)):
            profiles.append(name)
            require(report.setdefault("native", facts) == facts, "different native call counts")
            n = report["per_image"]
            print(f"{name:10} {len(outputs)} cases, {n['filled']} PCM bytes, {n['nonzero']} nonzero, "
                  f"{sum(facts['blocks'].values())} transforms, {n['split']} split writes", flush=True)
    if args.write:
        report["verified_profiles"] = profiles
        (DB/"signals.json").write_text(json_text(report), encoding="utf-8", newline="\n")
    else:
        stored = read_json("signals")
        require(all(stored[k] == v for k, v in report.items()), "different signal results")
        require(set(profiles) <= set(stored["verified_profiles"]), "unverified image")


if __name__ == "__main__":
    main()
