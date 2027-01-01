"""Match simultaneous FVP voices in one shared guest to the independent engine."""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from contextlib import nullcontext
from itertools import repeat, zip_longest
from pathlib import Path
from tempfile import TemporaryDirectory

from voice_cases import cases, predictions, summary, CHUNK
from support import DEFAULT_MODEL
from layout import BASE, DB, json_text, read_json, require, select_games
from native_trace import native_trace


def compare(image, directory, expected):
    profile = image.profile["id"]
    hits, counts = Counter(), Counter()
    for key, (script, opts, sources) in cases().items():
        refs = []
        actual = native_trace(image, script, startup=refs.append, voices=sources, **opts)
        for i, (x, y) in enumerate(zip_longest(actual, expected[key]), 1):
            if x != y:
                fields = [k for k in set(x or {}) | set(y or {}) if (x or {}).get(k) != (y or {}).get(k)]
                raise ValueError(f"{profile} {key} row {i} differs: {fields}")
        r = refs[0]
        bank = r.sound
        require(not bank.live and not bank.buffers and not r.mounted.handles and
                all(p.parked is None and not p.stopping for p in bank.ports.values()), "unreleased voice")
        expected_pcm = (directory/key).read_bytes()
        require(len(expected_pcm) == len(bank.pcm), f"{profile} {key} capture length")
        if bank.pcm != expected_pcm:
            byte = next(i for i, (a, b) in enumerate(zip(bank.pcm, expected_pcm)) if a != b)
            lock, offset = divmod(byte, CHUNK+8)
            raise ValueError(f"{profile} {key} lock {lock}, byte {offset} differs")
        hits.update(bank.counts)
        for port in bank.ports.values():
            counts.update(evt[0] for evt in port.events)
        print(f"{profile:10} {key:11} {len(bank.pcm)//(CHUNK+8)} blocks", flush=True)
    require(counts["worker"] == counts["join"] == counts["signal"] == counts["close"], "worker lifecycle")
    return profile, dict(calls_rva={str(k-BASE): hits[k] for k in sorted(hits)}, events=dict(sorted(counts.items())))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, default=DEFAULT_MODEL)
    parser.add_argument("--also-model", type=Path)
    parser.add_argument("--jobs", type=int, default=1, choices=range(1, 8))
    parser.add_argument("--write", action="store_true")
    parser.add_argument("folders", nargs="+")
    args = parser.parse_args()
    images = [e for _, e, _ in select_games(args.folders, all_seven=args.write)]
    results = predictions(args.model.resolve())
    if args.also_model:
        require(results == predictions(args.also_model.resolve()), "model builds disagree")
    report = summary(results)
    profiles = []
    with TemporaryDirectory(prefix="fvp-voice-test-") as tmp:
        directory = Path(tmp)
        for key, (_, pcm) in results.items():
            (directory/key).write_bytes(pcm)
        rows = {key: trace for key, (trace, _) in results.items()}
        with ProcessPoolExecutor(args.jobs) if args.jobs > 1 else nullcontext() as pool:
            apply = pool.map if pool else map
            for profile, native in apply(compare, images, repeat(directory), repeat(rows)):
                profiles.append(profile)
                require(native["events"]["unlock"] == report["per_image"]["transfers"], "missed transfer")
                require(report.setdefault("native", native) == native, "native counts differ")
    if args.write:
        report["verified_profiles"] = profiles
        (DB/"voices.json").write_text(json_text(report), encoding="utf-8", newline="\n")
    else:
        stored = read_json("voices")
        require(all(stored[k] == v for k, v in report.items()), "voice results differ")
        require(set(profiles) <= set(stored["verified_profiles"]), "unverified voice image")


if __name__ == "__main__":
    main()
