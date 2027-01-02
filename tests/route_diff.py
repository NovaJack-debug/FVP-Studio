"""Cross-check slot provenance, real startup and synthetic dispatch in seven builds."""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from route_cases import predictions,observed,model_routes
from hcb import analyse
from layout import DB,checked_file,json_text,read_json,require,select_games
from native_trace import native_trace
from route_oracle import Routes,direct_starts
from support import DEFAULT_MODEL,digest
from thread_pair import compare
from thread_pair_diff import VARIANTS
from thread_routes import explain,scan


def execute(image,examples):
    total=Counter()
    shared=[]
    evidence = direct_starts(image)
    require(evidence==[dict(at=0x37C57,kind="call"),dict(at=0x40F6C,kind="call")],
            "different direct thread starts")
    for name,case in examples.items():
        if not case["frames"]:
            continue
        ref=[]
        rows=list(native_trace(image,case["data"],schedule=True,frames=case["frames"],
                               reference=Routes,startup=ref.append))
        require(rows==case["rows"],name+" scheduler state")
        r,=ref
        require(r.initialized==list(range(32)),"unexpected additional construction")
        calls=[item for item in rows if item.get("native")=="ThreadStart"]
        wanted=[]
        for i,item in enumerate(rows):
            if item.get("native")!="ThreadStart":
                continue
            (tag,n),(kind,pc)=rows[i-1]["stack"][-2:]
            if tag==kind==2 and 0<=n<32:
                wanted.append([0x37C57,n,pc])
        require(r.launches[1:]==wanted,"incorrect slot or thread entry")
        if name=="shared":
            shared=[v for v in observed(rows).values() if len(v)>1]
        total.update(boots=1,initializations=len(r.initialized),starts=len(wanted),
                     requests=len(calls),frames=len(case["frames"]),steps=len(rows)-len(case["frames"]))
    return dict(direct=evidence,observed=shared,**total)


def static(name,data,models,source):
    info=analyse(data,graph=True)
    raw=scan(data,info)
    require(all(raw==model_routes(m,data) for m in models),"different thread graph "+name)
    original=raw
    if source:
        ref=checked_file(source,VARIANTS[name],64<<20)
        _,aligned=compare(data,ref)
        info=analyse(aligned,graph=True)
        raw=scan(aligned,info)
        require(all(raw==model_routes(m,data,ref) for m in models),"different aligned thread graph")
        data=aligned
    unseen=[s for s in raw["sites"] if not s["sources"]]
    anchors={s["owner"] for s in unseen if s["reason"]=="unreferenced_function"}
    classes=Counter(data[a+1] for a in anchors)
    cuts=[explain(data,s["at"],info,raw) for s in unseen if s["reason"]=="inside_reached_function"]
    shared=[dict(at=s["at"],slot=s["slot"],sources=s["sources"]) for s in raw["sites"]
            if len(s["sources"])>1]
    require(all(a["sources"]==b["sources"] for a,b in zip(original["sites"],raw["sites"],strict=True)),
            "entry alignment changed the possible caller slots")
    owners=Counter(s["owner"] for s in unseen if s["owner"] in anchors)
    routes=Counter((n,row["slot"]) for row in raw["sites"] for n in row["sources"]
                   if row["status"]=="entry")
    paths=explain(data,shared[0]["at"],info,raw) if shared else None
    return dict(summary=raw["summary"],sha256=digest(raw),raw_sha256=digest(original),
                unreferenced_args={str(n):k for n,k in sorted(classes.items())},
                groups=[dict(at=pc,sites=n,args=data[pc+1]) for pc,n in sorted(owners.items())],
                shared=shared,cuts=cuts,example=paths,
                routes=[dict(source=a,slot=b,sites=n) for (a,b),n in sorted(routes.items())])


def task(job):
    name,image,data,models,source,examples=job
    obs=execute(image,examples)
    sample=static(name,data,models,source)
    scores=sample["summary"]
    print(name, scores["sites"],scores["reasons"],"shared",scores["shared"],flush=True)
    return name,obs,sample


def totals(samples):
    agg,why = Counter(),Counter()
    for s in samples.values():
        agg.update({k:s["summary"][k] for k in ("sites","same_slot","shared","unreferenced_functions")})
        why.update(s["summary"]["reasons"])
    return dict(**agg,reasons=dict(sorted(why.items())))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("folders",nargs="+")
    p.add_argument("--model",type=Path,default=DEFAULT_MODEL)
    p.add_argument("--also-model",type=Path)
    p.add_argument("--references",nargs=2,type=Path,metavar=("MAIN","FINALE"))
    p.add_argument("--jobs",type=int,choices=range(1,8),default=1)
    p.add_argument("--write",action="store_true")
    args=p.parse_args()
    models=[m.resolve() for m in (args.model,args.also_model) if m]
    require(not args.write or (args.references and len(set(models))==2),"need both models and references")
    cases=predictions(models[0])
    for m in models[1:]:
        require(cases==predictions(m),"synthetic traces disagree")
    report=dict(cases={k:row["report"] for k,row in cases.items()})
    sources=dict(zip(VARIANTS,args.references or []))
    samples={}
    jobs=((p["id"],image,data,models,sources.get(p["id"]),cases)
          for p,image,data in select_games(args.folders,all_seven=args.write))
    with ProcessPoolExecutor(max_workers=args.jobs) as pool:
        for name,native,sample in pool.map(task,jobs):
            require(report.setdefault("native",native)==native,"different startup or scheduler")
            samples[name]=sample
    report.update(samples=samples,verified_profiles=list(samples),totals=totals(samples))
    if args.write:
        (DB/"thread_routes.json").write_text(json_text(report),encoding="utf-8",newline="\n")
    else:
        saved=read_json("thread_routes")
        require(saved["cases"]==report["cases"] and saved["native"]==report["native"],
                "different synthetic cases")
        for name,row in samples.items():
            expected=saved["samples"][name]
            if name in VARIANTS and name not in sources:
                require(row["sha256"]==expected["raw_sha256"],"different raw routes")
            else:
                require(row==expected,"different route evidence")
    print(report["totals"],report["native"])


if __name__=="__main__":
    main()
