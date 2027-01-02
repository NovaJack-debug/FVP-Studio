"""Read optional alternate scripts statically. Only synthetic files reach the x86 CPU."""
import argparse
from bisect import bisect_right
from collections import Counter
from hashlib import sha256
from struct import unpack_from
from pathlib import Path
from tempfile import TemporaryDirectory

from pair_cases import predictions, sample_pair
from hcb import analyse, header, NAMES, u32
from layout import DB, checked_file, json_text, read_json, require, select_games
from native_trace import native_trace
from oracle import ESI, THREAD, UC_HOOK_CODE
from script_oracle import ScriptReference
from support import DEFAULT_MODEL, run, digest
from thread_pair import compare, offsets

VARIANTS = {
    "astral": "f4885f81165176e7b7103876e7c3af70be2223f6b216377e68497312e336b5c0",
    "finale": "18786447b409a2f9ee623eab5ece036e4fe78868b4cca22938a831cdf589d46d",
}


def evidence(data, report):
    """Summarize the two corresponding helpers. Never export script operands or text."""
    h = header(data)
    x = offsets(data,h.end)
    row = report["fixes"][0]
    require(all(r["mapped"]==row["mapped"] for r in report["fixes"]), "unexpected extra helper")
    def mark(addr):
        start = x[bisect_right(x,addr)-1]
        return dict(op=NAMES[data[start]],delta=addr-start)
    markers = {key:mark(row[key]) for key in ("old","reference","mapped")}
    pending = [row["mapped"]]
    nodes = []
    for dest in pending:
        i = bisect_right(x,dest)-1
        require(x[i]==dest and data[dest]==1 and len(pending)<=3,"unexpected helper graph")
        links, names = Counter(), Counter()
        j = i
        while j < len(x)-1 and (j==i or data[x[j]]!=1):
            at = x[j]
            if data[at]==2:
                target = u32(data,at+1)
                if target not in pending:
                    pending.append(target)
                links[str(pending.index(target))] += 1
            elif data[at]==3:
                names[h.calls[unpack_from("<H",data,at+1)[0]]["name"]] += 1
            j += 1
        nodes.append(dict(at=dest,args=data[dest+1],locals=data[dest+2],instructions=j-i,
                          calls=dict(links),api=dict(names)))
    require(len(nodes)==3 and nodes[1]["api"]==dict(MotionMoveR=1,MotionMoveRTest=1)
            and nodes[2]["api"]==dict(ThreadNext=1), "unexpected rotation dependency")
    return dict(markers=markers,nodes=nodes)


def static_check(profile, data, source, models):
    # This function never receives an emulator. No script text is exported.
    name = profile["id"]
    ref = checked_file(source,VARIANTS[name],64<<20)
    result, corrected = compare(data,ref)
    after = analyse(corrected,threads=True)["thread_graph"]
    other = analyse(ref,threads=True)["thread_graph"]
    require(after["summary"]==other["summary"] and
            after["summary"]["status"]=={"entry":result["starts"]}, "different graph totals")
    with TemporaryDirectory(prefix="thread-compare-") as tmp:
        target = Path(tmp)/"input.hcb"
        target.write_bytes(data)
        for model in models:
            view, = run(model,["thread-map",target,source])
            mapped, = run(model,["threads",target,"--thread-reference",source])
            require(result==view and mapped==after, "independent thread maps disagree")
        require(target.read_bytes()==data, "modified input")
    original = read_json("threads")["static"]["samples"][name]
    require(result["before"]==original["summary"]["with_threads"] and
            [(f["at"],f["old"]) for f in result["fixes"]]==[(s["at"],s["target"]) for s in original["other"]],
            "unexpected source offsets")
    delta = sum(a!=b for a,b in zip(data,corrected,strict=True))
    return dict(sha256=sha256(ref).hexdigest(),size=len(ref),pair=result,changed_bytes=delta,
                summary=after["summary"],graph_sha256=digest(after),evidence=evidence(data,result))


def simulate(image,data,frames):
    starts = []
    def attach(r):
        def entered(cpu, pc, size, _):
            task = cpu.reg_read(ESI)
            slot, rem = divmod(task-THREAD,0xB28)
            require(not rem and 0 <= slot < 32, "unexpected thread start")
            starts.append([slot,*r.read(task+0x81C,"<II")])
        r.cpu.hook_add(UC_HOOK_CODE,entered,begin=0x445438,end=0x445438)
    rows = list(native_trace(image,data,frames=frames,schedule=True,reference=ScriptReference,startup=attach))
    return starts, rows


def native_check(image,examples):
    data = examples["valid"]["data"]
    discovery = [
        ScriptReference(image).read_directory([(b"only.chb",b"unused")]),
        ScriptReference(image).read_directory([(b"b.chb",b"unused"),(b"z.HCB",data),
                                                (b"a.hcb",b"unused")],data,header(data)),
        ScriptReference(image).read_directory([(b"a.hcb",data),(b"z.HCB",b"unused")],data,header(data))]
    active, cancelled = {}, {}
    for name,item in examples.items():
        starts, rows = simulate(image,item["data"],item["frames"])
        require(rows==item["rows"],"different x86 trace: "+name)
        active[name] = starts
    for name in ("nil","inside"):
        source,_,_,at,frames = sample_pair(name,cancel=True)
        # The script cancels the request on the parent thread immediately.
        # Check the arguments handed to Thread::Start. Never run the markers.
        starts, rows = simulate(image,source,frames)
        requests = [entry for entry in starts if entry[0]==9]
        dest = at["nil"] if name=="nil" else at["literal"]+29
        require(requests==[[9,dest,source[dest+1]]]*(1 if name=="nil" else 2) and
                all(r.get("thread")!=9 for r in rows),"uncancelled synthetic marker")
        cancelled[name]=dict(starts=requests,steps=len(rows)-len(frames),frames=len(frames))
    return dict(discovery=discovery, starts=active,cancelled=cancelled)


def totals(samples):
    old = read_json("threads")["static"]["totals"]
    pairs = [x["pair"] for x in samples.values()]
    fixed = sum(len(p["fixes"]) for p in pairs)
    def diff(field):
        return sum(p["after"][field]-p["before"][field] for p in pairs)
    return dict(fixed=fixed,entries=old["entries"]+fixed,
                functions=old["with_threads_functions"]+diff("functions"),
                instructions=old["with_threads_instructions"]+diff("instructions"),
                paired=sum(p["instructions"] for p in pairs),
                controls=sum(sum(p["controls"][k] for k in ("call","jmp","jz")) for p in pairs))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folders",nargs="+")
    parser.add_argument("--model",type=Path,default=DEFAULT_MODEL)
    parser.add_argument("--also-model",type=Path)
    parser.add_argument("--references",nargs=2,type=Path,metavar=("MAIN","FINALE"))
    parser.add_argument("--write",action="store_true")
    args=parser.parse_args()
    require(not args.write or (args.references and args.also_model), "need both models and alternate files")
    models = [p.resolve() for p in (args.model,args.also_model) if p]
    examples = predictions(models[0])
    if len(models)>1:
        require(examples==predictions(models[1]), "different synthetic results")
    report = dict(cases={k:v["report"] for k,v in examples.items()})
    sources = dict(zip(VARIANTS,args.references or []))
    samples, profiles = {}, []
    for profile,image,data in select_games(args.folders,all_seven=args.write):
        name = profile["id"]
        profiles.append(name)
        observed = native_check(image,examples)
        require(observed==report.setdefault("native",observed),"different original file selection or threads")
        print(f"{name:10} file lookup, 3 synthetic traces and 3 cancelled script targets",flush=True)
        if name in sources:
            samples[name] = static_check(profile,data,sources[name],models)
            s = samples[name]["pair"]
            print(f"  verified {s['instructions']:,} instructions and {len(s['fixes'])} mapped targets",flush=True)
    if args.write:
        report.update(verified_profiles=profiles,samples=samples,totals=totals(samples))
        (DB/"thread_pairs.json").write_text(json_text(report),encoding="utf-8",newline="\n")
    else:
        old = read_json("thread_pairs")
        require(report["native"]==old["native"] and report["cases"]==old["cases"] and
                set(profiles)<=set(old["verified_profiles"]), "unexpected original observations")
        require(all(old["samples"][k]==v for k,v in samples.items()),"unexpected mapping")
        if len(samples)==2:
            require(totals(samples)==old["totals"], "changed corrected reachability")


if __name__=="__main__":
    main()
