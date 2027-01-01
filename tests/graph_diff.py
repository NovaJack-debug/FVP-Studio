"""Compare GraphLoad, RGB, Parts, texture references and draws in the same x86 run."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import graph_cases as g
from graph_render_oracle import GraphRender, STRIDE, expected_tile
from layout import DB, json_text, read_json, require, select_games
from render_diff import compare, RenderReference
from support import DEFAULT_MODEL


def operations(updates):
    for edit in updates:
        w, h = edit["size"]
        tw,th = edit.get("surface", (256,256))
        cols = (w+tw-1)//tw
        action = edit["action"]
        stages = {"bgr": ("clear","bgr"), "bgra": ("clear","bgra"),
                  "thumbnail": ("clear","thumbnail"), "blank": ("clear",)}.get(action, (action,))
        for stage in stages:
            for i in range(cols*((h+th-1)//th)):
                if "patch" in edit:
                    left,top,right,bottom = edit["patch"]
                    x, y = i%cols*tw, i//cols*th
                    if x+tw <= left or y+th <= top or x >= right or y >= bottom:
                        continue
                yield (stage, edit["before"], edit["slot"], edit["first"]+i), edit, i


def compare_updates(events, row, frame, entries):
    for event, (identity, edit, i) in zip(events, operations(row.get("graph_updates", [])), strict=True):
        require(event[:4] == identity, f"frame {frame} tile order {event[:4]} vs {identity}")
        if event[-1] is not None:
            expected = expected_tile(edit, i, identity[0])
            if event[-1] != expected:
                j = next(n for n,(a,b) in enumerate(zip(event[-1], expected)) if a != b)
                raise ValueError(f"frame {frame}, {identity}, byte {j} {event[-1][j]} vs {expected[j]}")
        entries[identity[0]] += 1
    events.clear()


def compare_scene(image, mode, rows):
    r = GraphRender(image, [("--bin", "art", g.pack())])
    records = r.sequence(g.stage(mode), g.CANVAS[mode], g.client(mode), [],
                         g.timeline(mode), mode=int(mode != 17))
    entries = Counter()
    frames = []
    for frame, (record, row) in enumerate(zip(records, rows, strict=True), 1):
        require(compare(record,row,"graph") == 0, "different vertices")
        compare_updates(r.graph.events, row, frame, entries)
        calls = Counter(c[0] for c in record["calls"])
        frames.append(dict(frame=frame, live=len(r.graph.live), draws=calls["draw"],
                           records=len(record["calls"]), edits=len(row.get("graph_updates", []))))
    reads = r.finish()
    require(all(kind == 1 and count == 1 for kind, *_, count in reads), "unexpected member source")
    require(sorted(r.files.heap.values()) == [24,48], "index cache size")
    return dict(frames=frames, counts=dict(sorted(entries.items())), peak=r.graph.peak, reused=r.graph.reused,
                members=len(reads), bytes=(sum(entries.values())-entries["release"])*STRIDE)


def ramp_compare(image, row):
    scene = g.CANVAS[0]
    r = GraphRender(image, [("--loose","art/ramp",g.ramp_asset())])
    ref, = r.sequence(g.ramp(), scene, scene, [], [g.sample(1,client=scene)], mode=0)
    require(compare(ref,row,"alpha") == 0, "different ramp draws")
    for event, (identity, edit, i) in zip(r.graph.events, operations(row["graph_updates"]), strict=True):
        require(event[:4] == identity and event[-1] == expected_tile(edit,i,identity[0]), "ramp tile")
    require(len(r.graph.events) == 2 and len(r.graph.live) == 1 and not r.files.handles,
            "ramp resource state")
    return dict(records=len(ref["calls"]), draws=sum(v[0] == "draw" for v in ref["calls"]),
                bytes=len(r.graph.events)*STRIDE)


def compare_colors(image, base, mode, rows):
    r = RenderReference(image)
    frames = [g.sample(16) for _ in g.DYNAMIC]
    records = r.sequence(g.colors(base,mode), g.CANVAS[mode], g.client(mode), [], frames, mode=int(mode!=17))
    for original, model in zip(records, rows, strict=True):
        require(compare(original, model, "colors") == 0, "dynamic tile vertex")
    return g.color_summary(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, default=DEFAULT_MODEL)
    parser.add_argument("--also-model", type=Path)
    parser.add_argument("--gpu", type=Path, nargs=2, metavar=("X86", "X64"))
    parser.add_argument("--alpha", type=Path, nargs=2, metavar=("X86", "X64"))
    parser.add_argument("--jobs", type=int, choices=range(1,8), default=1)
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--strict", action="store_true")
    parser.add_argument("folders", nargs="+")
    args = parser.parse_args()
    require(not args.write or (args.gpu and args.alpha and args.also_model), "need both GPU/CPU builds")
    modes = {"small":0, "hd":14, "uhd":17}
    rows = {k:g.sequence(args.model.resolve(),mode) for k,mode in modes.items()}
    ramp = g.ramp_prediction(args.model.resolve())
    colors = {(base,mode):g.color_rows(args.model.resolve(),base,mode) for base,mode in ((11,14),(37,17))}
    if args.also_model:
        for k,mode in modes.items():
            require(rows[k] == g.sequence(args.also_model.resolve(),mode), "different CPU models")
        require(ramp == g.ramp_prediction(args.also_model.resolve()), "different CPU ramp")
        for (base,mode), data in colors.items():
            require(g.color_rows(args.also_model.resolve(),base,mode) == data, "different system colors")

    def verify(pair):
        profile,image = pair
        cases = {key:compare_scene(image,mode,rows[key]) for key,mode in modes.items()}
        ref = ramp_compare(image, ramp)
        dynamic = {str(base): compare_colors(image,base,mode,rows) for (base,mode),rows in colors.items()}
        counts = Counter()
        for case in cases.values():
            counts.update(case["counts"])
        timeline = [row for case in cases.values() for row in case["frames"]]
        totals = dict(frames=len(timeline)+1, records=sum(r["records"] for r in timeline)+ref["records"],
                      draws=sum(r["draws"] for r in timeline)+ref["draws"],
                      bytes=sum(r["bytes"] for r in cases.values())+ref["bytes"])
        for key in ("frames","records","draws"):
            totals[key] += sum(row[key] for row in dynamic.values())
        print(f"{profile:10} {totals['frames']} frames, {totals['records']} records, "
              f"{totals['bytes']} bytes including pitch and tile padding",flush=True)
        return profile,dict(cases=cases, ramp=ref, colors=dynamic, per_image=totals, tile_actions=dict(counts))

    profiles, result = [], {}
    pairs = ((p["id"],image) for p,image,_ in select_games(args.folders,all_seven=args.write))
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        for profile, data in pool.map(verify, pairs):
            require(not result or data == result, "different native graph behavior")
            profiles.append(profile)
            result = data
    if args.gpu:
        result["gpu"] = g.hardware(args.gpu, result["cases"])
    if args.alpha:
        result["alpha"] = g.alpha_hardware(args.alpha)
    if args.strict:
        saved = read_json("graph_render")
        require(set(profiles) <= set(saved["verified_profiles"]) and
                all(saved[k] == v for k,v in result.items()), "recorded test results differ")
    if args.write:
        result["verified_profiles"] = profiles
        (DB/"graph_render.json").write_text(json_text(result),encoding="utf-8",newline="\n")


if __name__ == "__main__":
    main()
