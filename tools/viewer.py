"""Build the self-contained local research notebook. No web server or external URLs."""
import argparse
import json
from hashlib import sha256
from pathlib import Path
import sys

from layout import ROOT, read_json, require
from progress import report
from read import lift, pseudocode

sys.path.insert(0, str(ROOT / "tests"))
from fixtures import (demo, motion_curves, thread_order, text_wait, sound_fades, lip_cycle,
                      movie_cycle, save_resume, FRAMES)  # noqa: E402
from support import DEFAULT_MODEL, trace, digest, options  # noqa: E402
import thread_cases  # noqa: E402
import film_cases  # noqa: E402
import timed_movies  # noqa: E402
import session_cases  # noqa: E402
import signal_cases  # noqa: E402
import voice_cases  # noqa: E402
import pool_cases  # noqa: E402
from render_cases import predictions, summary  # noqa: E402
from device_cases import CASES as DEVICE_CASES, device_results, device_summary  # noqa: E402


def compact_plan(frame):
    """Store selected geometry and operations, without duplicating the renderer in JS."""
    target = tex = scene = 0
    quads, events, textures = [], [], {}
    for i, (op, *args) in enumerate(frame["calls"]):
        if op in ("alloc", "movie_texture"):
            textures[args[0]] = args[1:3]
            if op == "movie_texture":
                events.append([i, op, *args])
        elif op == "target":
            target = args[0]
            if not scene:
                scene = target
        elif op == "texture":
            tex = args[0]
        elif op in ("draw", "solid"):
            a, b = args[0], args[-1]
            if target == scene:
                quads.append([i, tex if op == "draw" else 0, a[0] + .5, a[1] + .5,
                              b[0] - a[0], b[1] - a[1], *b[5:], *a[5:]])
            if events and events[-1][1:3] == [op, target]:
                events[-1][-1] += 1
            else:
                events.append([i, op, target, 1])
        elif op in ("window", "reset", "begin", "view", "read", "mask", "upload",
                    "end", "copy", "present"):
            events.append([i, op, *args])
    return dict(view=frame["views"][0], output=frame["output"], texture=textures[scene],
                quads=quads, events=events)


def voice_timeline(model, report):
    """Project the timed wakes and output positions without embedding raw PCM."""
    outputs = voice_cases.predictions(model)
    require(voice_cases.summary(outputs)["cases"] == report["cases"], "voice replay drift")
    key = "continuous"
    rows, pcm = outputs[key]
    steps = voice_cases.cases()[key][1]["frames"]
    transfers = {}
    for frame, slot, _ in voice_cases.blocks(pcm):
        transfers.setdefault(frame, []).append(slot)
    counts, timeline = {}, []
    for sample, row in zip(steps, (r for r in rows if "voices" in r)):
        if not row["voices"]:
            break
        positions = {sample[i+1]: sample[i+2] for i in range(10, len(sample), 5)}
        changed = transfers.get(row["frame"], [])
        tracks = []
        for voice in row["voices"]:
            slot = voice[0]
            counts[slot] = counts.get(slot, 0) + changed.count(slot)
            tracks.append([slot, positions.get(slot, 0), voice[3], voice[1], counts[slot], voice[9], voice[10]])
        timeline.append(dict(time=(row["frame"]-1)*500, changed=changed, tracks=tracks))
    require(timeline[-1]["time"] == report["cases"][key]["clock_ms"] and
            sum(counts.values()) == report["cases"][key]["transfers"], "voice clock or transfer drift")
    return timeline


def signal_plots(model, report):
    """Keep only a 193-frame neighborhood for each annotation. No player or encoded stream."""
    outputs = signal_cases.predictions(model)
    require(signal_cases.summary(outputs)["cases"] == report["cases"], "PCM replay drift")
    warm = signal_cases.array("h", outputs["gain1"][1])
    clip = next(i for i in range(96, len(warm)//2-96)
                if warm[2*i] == 32767 and warm[2*i-2] < 32767)
    plots = []
    cfg = signal_cases.cases()
    for key, case, center in [("jump", "cross", 35342), ("split", "cross", 1400),
                              ("end", "once", 110250), ("clip", "gain1", clip),
                              ("round", "mono_round", 3236)]:
        channels = cfg[case][0][2]
        data = signal_cases.array("h", outputs[case][1])[(center-96)*channels:(center+97)*channels]
        plots.append(dict(key=key, case=case, center=center, tracks=[list(data[c::channels])
                                                                 for c in range(channels)]))
    return plots


def movie_timeline(model, films, hardware):
    outputs = film_cases.predictions(model)
    require(film_cases.summary(outputs)["cases"]==films["cases"],"different movie output")
    shots = hardware["cases"]
    w,h = film_cases.UHD
    clip = film_cases.cases()["align"].clips["clip"]
    def image(index):
        # Reconstruct the top-down image from the test triplets, compare to
        # the stored HAL hash, then retain only a preview and the 1:1 crop.
        raw = clip.frame(index) if index is not None else None
        background = b"\0\0\0\xff"*w
        canvas = bytearray(w*4)
        canvas[3::4] = b"\xff"*w
        check = sha256()
        points = bytearray()
        corner = bytearray()
        for j in range(h):
            if raw is not None:
                src = raw[3*w*(h-1-j):3*w*(h-j)]
                for k in range(3):
                    canvas[k::4] = src[k::3]
            check.update(canvas if raw is not None else background)
            if j<12:
                for i in range(24):
                    corner.extend(canvas[4*i:4*i+3][::-1])
            if j%24==12:
                for i in range(12,w,24):
                    points.extend(canvas[4*i:4*i+3][::-1])
        require(len(corner)==24*12*3 and len(points)==160*90*3,"film thumbnail")
        return dict(hash=check.hexdigest(),preview=points.hex(),corner=corner.hex())
    images = list(map(image,(None,0,1)))
    frames = []
    current = 0
    for i,row in enumerate(outputs["align"]):
        samples = [e for e in row["calls"] if e[0]=="movie_pixels"]
        if not any(c[0]=="present" for c in row["calls"]):
            require(not samples,"sample outside presentation")
            continue
        if samples:
            current = row["film"][-1]
        visible = current if ["texture",6] in row["calls"] else 0
        n = str(len(frames)+1)
        for key in ("align","native"):
            receipt = shots[key]["captures"].get(n)
            require(receipt==images[visible]["hash"] if receipt else
                    shots[key]["back"][int(n)-1]!=list(film_cases.UHD),"movie receipt")
        frames.append(dict(tick=row["state"][4],step=i+1,upload=current if samples else 0,
                           visible=visible,film=row["film"],cursor=row["variables"][0][0]))
    require(len(frames)==shots["align"]["frames"]==shots["native"]["frames"],"movie replay length")
    return dict(images=images,frames=frames)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, default=DEFAULT_MODEL)
    args = parser.parse_args()
    ui = ROOT / "viewer"
    db = {k: read_json(k) for k in ("profiles", "samples", "verification", "syscalls",
          "opcodes", "core", "functions", "structures", "globals", "semantics", "modes", "trace",
          "renderer", "hardware", "images", "cg_path", "progress", "save_layout", "slots", "settings", "system_cells", "sessions", "session_gpu",
          "window", "streams", "signals", "voices", "films", "film_gpu", "wmv", "wmv_gpu", "wmv_uhd", "wmv_stream_gpu", "threads", "thread_pairs", "thread_routes", "rotation", "rotation_gpu", "preview_gpu", "matrices", "fonts", "textures", "catalog", "codepages", "masks", "graph_render", "presenter")}
    require(db["progress"] == report(), "regenerate progress.json first")
    db["filmReplay"] = movie_timeline(args.model.resolve(), db["films"], db["film_gpu"])
    db["wmvReplay"] = {}
    for key,(case,draws) in timed_movies.cases().items():
        results=timed_movies.predict(args.model.resolve(),case,draws)
        require(timed_movies.summary(draws,results)==db["wmv"]["raw"][key],"WMV timing changed")
        rows=timed_movies.validate(case,draws,results)
        db["wmvReplay"][key]=[dict(ms=d.ms,arrive=list(d.indices),shown=d.visible,done=d.end,
                                    tick=row["state"][4],playing=row["film"][1],seek=row["film"][8])
                              for d,row in zip(draws,rows,strict=True)]
    db["voiceReplay"] = voice_timeline(args.model.resolve(), db["voices"])
    db["signalReplay"] = signal_plots(args.model.resolve(), db["signals"])
    samples = session_cases.trials(args.model.resolve())
    require(session_cases.report(samples)["cases"] == db["sessions"]["cases"],"window session replay drift")
    db["sessionReplay"] = []
    for row in samples["reload"].rows:
        if not any(op[0]=="present" for op in row["calls"]):
            continue
        _,a,_,_,d = [op for op in row["calls"] if op[0]=="solid"][-1]
        db["sessionReplay"].append(dict(x=int(a[0]+.5),y=int(a[1]+.5),w=int(d[0]-a[0]),h=int(d[1]-a[1]),
                                       rgb=f"#{a[-1]&0xffffff:06x}",client=row["output"][:2],
                                       tick=row["state"][4],pending=row["checkpoint"][2],
                                       counter=row["variables"][0][1]))
    require(len(db["sessionReplay"])==len(db["session_gpu"]["cases"]["reload"]["pixels"])==6,
            "window session replay length")
    db["threadReplay"] = {}
    for key, (data,n) in thread_cases.cases().items():
        if not n:
            continue
        rows = trace(args.model.resolve(), data, frames=[thread_cases.sample(8)]*n,
                     schedule=True, references=True)
        require(digest(rows) == db["threads"]["synthetic"]["cases"][key]["trace_sha256"],
                "thread replay drift")
        frames = [[] for _ in range(n)]
        for row in rows:
            if "op" in row:
                frames[row["frame"]-1].append([row["thread"],row["at"],
                                                row.get("native",db["opcodes"][row["op"]]["name"])])
        db["threadReplay"][key] = frames
    pool = pool_cases.chain(3, True)
    rows = trace(args.model.resolve(), pool.data, frames=pool.frames, schedule=True, references=True)
    require(digest(rows)==read_json("pools")["cases"]["chain"]["trace_sha256"], "pool replay drift")
    db["poolReplay"] = [r["references"] for r in rows if "op" not in r][:3]
    for case in (motion_curves, thread_order):
        name = case.__name__
        rows = trace(args.model.resolve(), case(), frames=FRAMES[name], schedule=case == thread_order)
        require(digest(rows) == db["verification"]["tests"][name]["trace_sha256"], name + " drift")
        if case == motion_curves:
            rows = [r["effect"] for r in rows if r.get("native") == "MotionAlphaTest"]
            clock, db["curves"] = 0, []
            for i, sample in enumerate(FRAMES[name]):
                clock += sample[0]
                db["curves"].append(dict(t=clock, layers=rows[5*i:5*i+5]))
        else:
            db["sweeps"] = []
            for row in (r for r in rows if "threads" in r):
                steps = [r for r in rows if r["frame"] == row["frame"] and "op" in r]
                row["calls"] = [[r["thread"], r["native"], r["index"]] for r in steps if "native" in r]
                row["order"] = list(dict.fromkeys(r["thread"] for r in steps))
                db["sweeps"].append(row)
    rows = trace(args.model.resolve(), text_wait(), frames=FRAMES["text_wait"], schedule=True)
    require(digest(rows) == db["verification"]["tests"]["text_wait"]["trace_sha256"], "text drift")
    first = next(row for row in rows if row.get("native") == "TextPrint")
    db["printing"] = {"regions": first["text"]["slots"][0][-1], "frames": []}
    for row in (r for r in rows if "threads" in r):
        slot = row["text"]["slots"][0]
        db["printing"]["frames"].append(dict(frame=row["frame"], ticks=row["ticks"], wait=slot[8],
            remaining=slot[9], cursor=slot[12], regions=len(slot[-1]), uploads=row["text"]["uploads"],
            thread=row["threads"][0][1] if row["threads"] else 0,
            keys=FRAMES["text_wait"][row["frame"]-1][1]))
    db["media"] = {}
    for case, marker in [(sound_fades, "AudioState"), (lip_cycle, "LipSync"), (movie_cycle, "MovieState")]:
        name = case.__name__
        rows = trace(args.model.resolve(), case(), **options(name))
        require(digest(rows) == db["verification"]["tests"][name]["trace_sha256"], "media drift")
        # Select the last observation after the script has made this frame's changes.
        snapshots = {r["frame"]: r["effect"] for r in rows if r.get("native") == marker}
        db["media"][marker] = [snapshots[i] for i in range(1, len(FRAMES[name])+1)]
    rows = trace(args.model.resolve(), save_resume(), **options("save_resume"))
    require(digest(rows) == db["verification"]["tests"]["save_resume"]["trace_sha256"], "save drift")
    db["restore"] = []
    for row in (r for r in rows if "save" in r):
        steps = [r for r in rows if r["frame"] == row["frame"] and "op" in r]
        db["restore"].append(dict(frame=row["frame"], calls=[r["native"] for r in steps if "native" in r],
            slots=row["threads"], status=row["save"], steps=len(steps),
            values=[steps[-1]["globals"][i][1] for i in (0, 5)] if steps else []))
    frames = predictions(args.model.resolve())
    require(summary(frames)["tests"] == db["renderer"]["tests"], "different renderer results")
    db["slotStage"] = []
    for i, rgb in enumerate(db["hardware"]["probe"]["uhd-slot"]["frames"], 1):
        frame = frames[f"save_uhd_{i}"]
        calls = frame["calls"]
        preview = calls[:calls.index(["begin"])]
        tiles = [[int(a[0]+.5), int(a[1]+.5), int(b[0]-a[0]), int(b[1]-a[1]), a[4] & 0xffffff]
                 for a,b in ((op[1],op[4]) for op in calls if op[0] == "solid")]
        db["slotStage"].append(dict(tiles=tiles, rgb=f"{rgb:08x}",
            reads=[op[1:] for op in preview if op[0] == "read"],
            views=[op[1:] for op in preview if op[0] == "view"],
            ticks=FRAMES["save_stage"][i-1][0], records=len(calls)))
    cycles = device_results(args.model.resolve())
    batch = frames["load_uhd_3"]
    db["loadFrames"] = []
    fades = db["hardware"]["probe"]["uhd-load"]["fades"]
    ends = [item[0] for item in batch["load"][1:]] + [len(batch["calls"])]
    require(len(ends) == len(fades) == 8, "load frame count")
    for meta, end, rgb in zip(batch["load"], ends, fades):
        start, delta, state, elapsed, alpha, mixer = meta
        calls = batch["calls"][start:end]
        tiles = [[int(a[0]+.5), int(a[1]+.5), int(b[0]-a[0]), int(b[1]-a[1]), a[4] & 0xffffff]
                 for a,b in ((op[1],op[4]) for op in calls if op[0] == "solid") if a[4] & 0xffffff]
        require(tiles == db["slotStage"][2 if state in (1,3) else 1]["tiles"], "load scene drift")
        db["loadFrames"].append(dict(tiles=tiles, rgb=f"{rgb:08x}", ticks=delta, state=state,
            elapsed=elapsed, alpha=alpha, mixer=mixer, records=len(calls)))
    require(device_summary(cycles) == db["renderer"]["device_checks"], "different recovery results")
    db["cycles"] = {key: [dict(row, inputs=list(step)) for row, step in zip(rows, DEVICE_CASES[key][2])]
                    for key, rows in cycles.items()}
    db["switching"] = []
    for i, measured in enumerate(db["hardware"]["probe"]["uhd-reset"]["frames"], 1):
        plan = frames[f"window_{i}"]
        require(plan["output"][:2] == measured[:2], "different switching dimensions")
        target = next(c[1] for c in plan["calls"] if c[0] == "target")
        db["switching"].append(dict(frame=i, mode=plan["mode"], output=plan["output"], target=target,
                                  reset=any(c[0] == "reset" for c in plan["calls"]), measured=measured))
    db["stage"] = []
    elapsed = 0
    for i, data in enumerate(FRAMES["stage"], 1):
        elapsed += data[0]
        plan = frames[f"stage_{i}"]
        # Show only the scene quads, before the fit-to-window presentation.
        quads = []
        for call in plan["calls"]:
            if call[:2] == ["target", 0]:
                break
            if call[0] in ("solid", "draw"):
                a, b = call[1], call[4]
                quads.append([call[0], a[0]+.5, a[1]+.5, b[0]-a[0], b[1]-a[1], a[4] >> 24])
        db["stage"].append(dict(frame=i, t=elapsed, quads=quads, point=data[4:6],
                                records=len(plan["calls"]), output=plan["output"],
                                allocations=sum(c[0] == "alloc" for c in plan["calls"])))
    db["plans"] = {name: compact_plan(frames[name]) for name in (
        "hcb_card", "hcb_overlay", "panel_tiles", "up", "uhd_preview", "history", "mask_test",
        "movie_native", "movie_rounded")}
    data = demo()
    db["demo"] = trace(args.model.resolve(), data)
    require(digest(db["demo"]) == db["verification"]["tests"]["demo"]["trace_sha256"],
            "unexpected demo trace")
    main_ir = lift(data)
    db["pseudocode"] = pseudocode(main_ir) + "\n\n" + pseudocode(lift(data, main_ir["end"]))
    db["assembly"] = (ROOT / "tests/demo.fvas").read_text(encoding="utf-8-sig")
    # Bundle only authored/derived data. No game files, personal paths or CDNs.
    payload = json.dumps(db, ensure_ascii=False, separators=(",", ":")).replace("<", r"\u003c")
    html = (ui / "index.html").read_text(encoding="utf-8")
    for token, content in (("/*STYLE*/", (ui / "app.css").read_text(encoding="utf-8")),
                           ("/*CODE*/", "\n".join((ui / file).read_text(encoding="utf-8")
                                                  for file in ("coverage.js", "render.js", "runtime.js", "threads.js", "rotation.js", "sessions.js", "films.js", "signals.js", "app.js"))),
                           ("/*DATA*/", payload)):
        require(html.count(token) == 1, "bad viewer template marker")
        html = html.replace(token, content)
    target = ROOT / "build" / "FVP-Engine-Research.html"
    target.parent.mkdir(exist_ok=True)
    target.write_text(html, encoding="utf-8", newline="\n")
    print("build/FVP-Engine-Research.html ready")


if __name__ == "__main__":
    main()
