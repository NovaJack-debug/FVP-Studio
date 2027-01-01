"""Read thread edges statically. Only the generated test scripts run on x86."""
import argparse
from collections import Counter
from pathlib import Path
from thread_cases import estimates, records
from entrypoints import first_yield
from hcb import analyse, header
from layout import DB, json_text, read_json, require, select_games
from native_trace import native_trace
from oracle import THREAD, ECX, ESI, ESP, UC_HOOK_CODE
from pool_oracle import PoolReference
from support import DEFAULT_MODEL, digest


def compare(image, outputs):
    for key, c in outputs.items():
        if not c["frames"]:
            continue
        starts = []

        def attach(r):
            def check(cpu, pc, size, _):
                if pc == 0x437C57:
                    task = cpu.reg_read(ECX)
                    index, rem = divmod(task-THREAD, 0xB28)
                    require(not rem and 0 <= index < 32, "unexpected thread pointer")
                    starts.append([index, r.word(cpu.reg_read(ESP))])
                else:
                    task = cpu.reg_read(ESI)
                    index, addr = starts[-1]
                    require(task == THREAD+index*0xB28 and r.word(task+0x81C) == addr,
                            "different thread destination")
                    starts[-1].append(r.word(task+0x820))
            for address in (0x437C57,0x445438):
                r.cpu.hook_add(UC_HOOK_CODE,check,begin=address,end=address)

        rows = list(native_trace(image,c["data"],schedule=True,frames=c["frames"],
                                 reference=PoolReference,startup=attach))
        require(starts == c["report"]["starts"], key+" slot, target or initial SP")
        require(rows == c["rows"], key+" scheduler state")


def scan(profile, data, models):
    stats = analyse(data,threads=True)
    graph = stats["thread_graph"]
    for model in models:
        require(graph == records(model,data), profile["id"]+" independent static readers")
    s = graph["summary"]
    require(stats["syscall_sites"]["ThreadStart"] == s["sites"], "missing thread sites")
    h = header(data)
    other = []
    for site in graph["sites"]:
        if site["status"] != "entry":
            other.append(dict(site, next_yield=first_yield(data,h,graph,site["at"])))
    return dict(summary=s, graph_sha256=digest(graph), functions=stats["functions"],
                instructions=stats["instructions"], other=other)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folders",nargs="+")
    parser.add_argument("--model",type=Path,default=DEFAULT_MODEL)
    parser.add_argument("--also-model",type=Path)
    parser.add_argument("--write",action="store_true")
    args = parser.parse_args()
    models = [args.model.resolve()]
    if args.also_model:
        models.append(args.also_model.resolve())
    predictions = estimates(models[0])
    for model in models[1:]:
        require(predictions == estimates(model), "different results between models")
    cases = {k:c["report"] for k,c in predictions.items()}
    checks = dict(cases=cases, per_image=dict(steps=sum(c["steps"] for c in cases.values()),
                                             sweeps=sum(c["frames"] for c in cases.values()),
                                             starts=sum(len(c["starts"]) for c in cases.values())))
    samples = {}
    totals = Counter()
    for p,image,data in select_games(args.folders,all_seven=args.write):
        sample = scan(p,data,models)
        compare(image,predictions)
        samples[p["id"]] = sample
        s = sample["summary"]
        totals.update(dict(sites=s["sites"],entries=s["status"].get("entry",0),
                           other=len(sample["other"]),targets=s["unique_targets"],
                           reachable=sum(v for k,v in s["reach"].items() if k!="unreached"),
                           functions=sample["functions"],instructions=sample["instructions"]))
        for kind in ("direct","with_threads"):
            totals.update({kind+"_"+k:v for k,v in s[kind].items()})
        print(f"{p['id']:10} {s['sites']} sites, {s['status']}, {s['unique_targets']} entries, "
              f"{checks['per_image']['starts']} synthetic starts",flush=True)
    report = dict(static=dict(samples=samples,totals=dict(totals)),synthetic=checks)
    if args.write:
        (DB/"threads.json").write_text(json_text(report),encoding="utf-8",newline="\n")
    else:
        saved = read_json("threads")
        require(checks == saved["synthetic"],"changed scheduler results")
        require(all(v == saved["static"]["samples"][k] for k,v in samples.items()),
                "changed thread sites")
        if set(samples) == set(saved["static"]["samples"]):
            require(report == saved,"changed reachability totals")


if __name__ == "__main__":
    main()
