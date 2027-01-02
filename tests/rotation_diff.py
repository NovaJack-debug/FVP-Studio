"""Match the dial, rotation track, thread stacks, slot and draws to each pinned EXE."""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
from pathlib import Path

import rotation_cases as rt
import preview_cases as preview
from graph_render_oracle import GraphRender
from graph_diff import compare, compare_updates, STRIDE
from layout import ROOT,DB,require,json_text,read_json,select_games
from matrix_diff import run as system_run
from rotation_oracle import RotationRender
from support import DEFAULT_MODEL,digest


def predict(model,mode):
    clean = rt.execute(model,mode)
    for style in rt.STYLES:
        require(rt.execute(model,mode,style)==clean,style+" address correction")
    return clean,rt.export_slot(model,mode),preview.plans(model,mode,original=True)


def check(image,mode,prediction):
    rows,slot,series = prediction
    r = RotationRender(image,[("--bin","art",rt.assets())],rt.LAYER)
    frames = r.sequence(rt.script(mode),rt.CANVAS[mode],rt.client(mode),[],rt.timeline(),mode=int(mode!=17))
    counts = Counter()
    total = restores = 0
    for i,(orig,row) in enumerate(zip(frames,rows,strict=True),1):
        require(len(r.draws)==i and r.draws[-1]==row["watch"],f"draw state at {i}")
        compare(orig,row,f"rotation frame {i}")
        total += len(orig["calls"])
        compare_updates(r.graph.events,row,i,counts)
        if "after_load" in row:
            restores += 1
            require(i==9 and r.observe()==row["after_load"]==r.draws[3],"reload state")
    require(restores==r.saves.loads==r.saves.writes==1, "save cadence")
    require(r.saves.disk=={rt.SLOT:slot}, "serialized slot bytes")
    require(len(r.finish())==3, "expected three mounted image reads")
    stats = dict(frames=len(rows),records=total,tiles=dict(sorted(counts.items())),
                 texture_bytes=(sum(counts.values())-counts["release"])*STRIDE,
                 slot_bytes=len(slot),slot_sha256=sha256(slot).hexdigest(),
                 draw_states_sha256=digest(r.draws),matrices_sha256=sha256(r.matrix_log.data).hexdigest())
    probe = GraphRender(image,[("--bin","art",rt.assets())])
    rendered = probe.sequence(preview.series(mode),rt.CANVAS[mode],rt.client(mode),[],
                              preview.frames(),mode=int(mode!=17))
    for i,(original,model) in enumerate(zip(rendered,series,strict=True),1):
        compare(original,model,f"thumbnail {i}")
        probe.graph.events.clear()
    require(len(probe.finish())==1 and probe.saves.writes==len(preview.SIZES),"thumbnail read count")
    stats["thumbnails"] = dict(frames=len(series),records=sum(len(q["calls"]) for q in series),
                               sizes=[list(r["views"][-1]) for r in series[1:]],
                               writes=probe.saves.writes,bytes=sum(map(len,probe.saves.disk.values())))
    return stats,r.matrix_log


def task(args):
    name,image,predictions = args
    result = {mode:check(image,mode,pred) for mode,pred in predictions.items()}
    print(name,sum(d[0]["frames"] for d in result.values()),"draws,",
          sum(d[0]["slot_bytes"] for d in result.values()),"serialized bytes",flush=True)
    return name,result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model",type=Path,default=DEFAULT_MODEL)
    p.add_argument("--also-model",type=Path)
    p.add_argument("--x86",type=Path,default=ROOT/"build/fvp-matrix-x86.exe")
    p.add_argument("--write",action="store_true")
    p.add_argument("--jobs",type=int,choices=range(1,8),default=1)
    p.add_argument("folders",nargs="+")
    args = p.parse_args()
    require(not args.write or args.also_model,"write requires both models")
    pred = {mode:predict(args.model.resolve(),mode) for mode in (14,17)}
    if args.also_model:
        for mode,data in pred.items():
            require(data==predict(args.also_model.resolve(),mode),"different architectures")
    base = {}
    profiles = []
    jobs = ((p["id"],image,pred) for p,image,_ in select_games(args.folders,all_seven=args.write))
    with ProcessPoolExecutor(max_workers=args.jobs) as pool:
        for name,result in pool.map(task,jobs):
            profiles.append(name)
            for mode,(stats,log) in result.items():
                same,calls = base.setdefault(mode,(stats,log))
                require(stats==same and log.data==calls.data and log.replies==calls.replies,
                        f"different calls {name} mode {mode}")
    report = dict(timeline=rt.timeline_data(pred[14][0]),cases={})
    for mode,(stats,log) in base.items():
        stats["system"] = log.verify(system_run(args.x86.resolve(),["--device"],log.data))
        report["cases"][str(mode)] = stats
    require(len(base)==2,"missing profiles")
    if args.write:
        report["verified_profiles"]=profiles
        (DB/"rotation.json").write_text(json_text(report),encoding="utf-8",newline="\n")
    else:
        saved = read_json("rotation")
        require(set(profiles)<=set(saved.pop("verified_profiles")) and saved==report,"rotation mismatch")
    print(len(profiles),"profiles. All 32-bit D3DX results agree.")


if __name__=="__main__":
    main()
