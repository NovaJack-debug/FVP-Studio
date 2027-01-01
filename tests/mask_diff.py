"""Run actual image code against synthetic BIN masks and verify every call."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import mask_cases as m
from layout import DB, json_text, read_json, require, select_games
from render_diff import RenderReference, compare
from mask_oracle import MountedMask
from support import DEFAULT_MODEL

# The last case starts downstream of the original mode table.
CASES = {"small": (0, False), "same_frame": (0, True), "thumbnail": (0, True),
         "hd": (14, False), "uhd": (17, False)}


def fixture(name, mode, both):
    return m.mixed() if name == "thumbnail" else m.stage(mode, both)


def predictions(model, name, mode, both):
    canvas = m.CANVAS[mode]
    script = fixture(name, mode, both)
    frames = m.timeline(canvas)
    if both:
        frames = frames[:4]
    rows = m.sequence(model, mode, script=script, frames=frames)
    require(len(rows) == len(frames), "mask frame count")
    captures = [row["mask_planes"] for row in rows if "mask_planes" in row]
    stats = [m.stats(canvas, key) for key in m.NAMES]
    require(captures == ([stats] if both else [[p] for p in stats]), "mask summary")
    return rows


def planes(model, canvas):
    result = []
    for name in m.NAMES:
        data = m.plane(canvas, name)
        got = m.surface(model, m.compressed(m.header(canvas)+data), canvas, canvas)
        require(got == m.expected(data, canvas, canvas), "wrong mask surface")
        result.append((data, got))
    return result


def compare_image(image, name, mode, both, refs, rows):
    canvas = m.CANVAS[mode]
    w, h = canvas
    output = m.background(canvas)
    pitch = 4*w+20
    r = RenderReference(image)
    mounted = MountedMask(r, canvas, [("--bin", "art", m.pack(canvas))], m.seeded(pitch,h),
                          refs, pitch)
    slots = [] if name == 'thumbnail' else [(21, output)]
    records = r.sequence(fixture(name, mode, both), canvas, output, slots,
                         m.timeline(canvas)[:len(rows)], mode=int(mode != 17))
    for actual, expected in zip(records, rows, strict=True):
        require(compare(actual, expected, "mask") == 0, "different vertices")
    reads = mounted.finish()
    # Only the three member entries and their names persist in the BIN cache.
    require(sorted(mounted.files.heap.values()) == [16, 36] and
            [item[0] for item in reads] == [1, 1] and
            [item[3:] for item in reads] == [[w*h+32,1]]*2, "mask cache lifetime")
    calls = [call for row in rows for call in row["calls"]]
    return dict(canvas=list(canvas), post_table=mode == 17, frames=len(rows), records=len(calls),
                draws=sum(c[0] == "draw" for c in calls), captures=len(reads),
                allocations=mounted.allocations, pixels=w*h*len(reads), bytes=pitch*(h+1)*len(reads))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, default=DEFAULT_MODEL)
    parser.add_argument("--also-model", type=Path)
    parser.add_argument("--gpu", type=Path, nargs=2, metavar=("X86", "X64"))
    parser.add_argument("--jobs", type=int, choices=range(1, 8), default=1)
    parser.add_argument("--strict", action="store_true")
    parser.add_argument("--write", action="store_true")
    parser.add_argument("folders", nargs="+")
    args = parser.parse_args()
    if args.write:
        require(args.also_model and args.gpu, "need both CPU/GPU builds")
    model = args.model.resolve()
    inputs, refs, cases, profiles = {}, {}, {}, []
    for name, (mode, both) in CASES.items():
        inputs[name] = predictions(model, name, mode, both)
        if args.also_model:
            require(inputs[name] == predictions(args.also_model.resolve(), name, mode, both), "different plans")
        if mode not in refs:
            canvas = m.CANVAS[mode]
            refs[mode] = planes(model, canvas)
            if args.also_model:
                require(refs[mode] == planes(args.also_model.resolve(), canvas), "different mask surfaces")
    def verify(pair):
        profile, image = pair
        result = {}
        for name, (mode, both) in CASES.items():
            row = compare_image(image, name, mode, both, refs[mode], inputs[name])
            result[name] = row
            print(f"{profile:10} {name:12} {row['frames']} frames, {row['records']} calls, "
                  f"{row['pixels']} alpha, {row['bytes']} surface bytes", flush=True)
        return profile, result

    # Immutable expectations are shared. Each profile gets a separate CPU,
    # file cache, graph, test seed and surface. Never share Unicorn state.
    pairs = ((p["id"], image) for p, image, _ in select_games(args.folders, all_seven=args.write))
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        for profile, data in pool.map(verify, pairs):
            require(not cases or cases == data, "different mask behavior")
            cases = data
            profiles.append(profile)
    result = dict(cases=cases, per_image={
        k: sum(row[k] for row in cases.values())
        for k in ("frames", "records", "draws", "captures", "allocations", "pixels", "bytes")})
    if args.gpu:
        result["gpu"] = m.hardware(*args.gpu)
    if args.strict:
        saved = read_json("masks")
        require(set(profiles) <= set(saved["verified_profiles"]) and
                all(saved[k] == v for k,v in result.items()), "mask results differ")
    if args.write:
        result.update(verified_profiles=profiles)
        (DB/"masks.json").write_text(json_text(result), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
