"""Repeated native resets with one persistent image and one changing slot."""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cycle_cases as cases
from graph_diff import GraphRender, STRIDE, compare, compare_updates
from layout import DB, json_text, read_json, require, select_games
from support import DEFAULT_MODEL


def verify(pair):
    image, model = pair
    r = GraphRender(image,[("--bin","art",cases.assets())])
    rows = cases.predictions(model)
    frames = r.sequence(cases.stage(),cases.CANVAS,cases.MONITOR,[],cases.timeline(),mode=0)
    counts = Counter()
    for i,(frame,row) in enumerate(zip(frames,rows,strict=True),1):
        require(compare(frame,row,"cycle") == 0, "changed vertices")
        compare_updates(r.graph.events,row,i,counts)
    reads = r.finish()
    require(len(reads) == 1+cases.ROUNDS*cases.REPEATS*4 and
            counts["clear"] == counts["release"] and sorted(r.files.heap.values()) == [15,36],
            "unexpected allocation lifetime or BIN cache")
    name = image.profile["id"]
    data = cases.summary(rows)
    require(r.count == data["allocations"] and r.graph.peak == data["peak"], "peak texture count")
    data.update(reads=len(reads), reused=r.graph.reused, events=dict(sorted(counts.items())),
                bytes=(sum(counts.values())-counts["release"])*STRIDE)
    print(f"{name:10} {data['frames']} frames, {data['resets']} resets, "
          f"{data['records']} records, {data['bytes']} bytes",flush=True)
    return name, data


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model",type=Path,default=DEFAULT_MODEL)
    p.add_argument("--also-model",type=Path)
    p.add_argument("--jobs",type=int,choices=range(1,8),default=1)
    p.add_argument("--write",action="store_true")
    p.add_argument("folders",nargs="+")
    args = p.parse_args()
    require(not args.write or args.also_model, "need both models")
    model = args.model.resolve()
    if args.also_model:
        require(cases.predictions(model) == cases.predictions(args.also_model.resolve()),
                "different cycle output")
    pairs = [(image,model) for _,image,_ in select_games(args.folders,all_seven=args.write)]
    names, result = [], {}
    with ProcessPoolExecutor(max_workers=args.jobs) as pool:
        for name, data in pool.map(verify,pairs):
            require(not result or result == data,"different cycle behavior")
            names.append(name)
            result = data
    if args.write:
        doc = dict(verified_profiles=names,per_image=result)
        (DB/"cycles.json").write_text(json_text(doc),encoding="utf-8",newline="\n")
    else:
        doc = read_json("cycles")
        require(set(names) <= set(doc["verified_profiles"]) and result == doc["per_image"],
                "cycle test results changed")


if __name__ == "__main__":
    main()
