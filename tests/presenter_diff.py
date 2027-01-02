"""Run the actual model on a hidden D3D9 device. All inputs are generated here."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import struct
import subprocess
from tempfile import TemporaryDirectory

import cycle_cases as cycle
import graph_cases as g
import mask_cases as masks
import reload_cases as reloads
from fixtures import (ROOT, Fixture, FRAMES, card, frame_text, font_stage, movie_layer,
                      sample, save_stage, window_stage, read_json, require)
from support import DEFAULT_MODEL, digest
from text_stage import OPTS, FAMILY, rgb32

UHD = (3840,2160)
PANEL = (2560,1600)


def replay(model, script, samples=(), args=(), resources=(), monitor=UHD, shot=0, preview=0):
    with TemporaryDirectory() as tmp:
        source = Path(tmp)/"sample.hcb"
        source.write_bytes(script)
        cmd = [model,"sequence" if samples else "scene",source,
               "%dx%d"%monitor,"--d3d9",*args]
        for i,(opt,key,data) in enumerate(resources):
            path = Path(tmp)/f"asset{i}.bin"
            path.write_bytes(data)
            cmd.extend([opt,key,path])
        require(not (shot and preview),"choose one screenshot type")
        if shot:
            cmd.append(f"--bmp={shot}")
        if preview:
            cmd.append(f"--preview-bmp={preview}")
        result = subprocess.run(cmd, input=frame_text(samples).encode("ascii"),
                                timeout=180,capture_output=True)
        require(not result.returncode, f"presentation failed {result.stderr[:300]!r}")
        if shot or preview:
            return result.stdout
        rows = [json.loads(s) for s in result.stdout.splitlines()]
        require(rows and all(row["backend"] == "d3d9" and row["frame"] == i and
                (row["different"] is None) == (row["scene"] != row["back"])
                for i,row in enumerate(rows,1)), "invalid presentation telemetry")
        return rows


def pixels(bmp,w,h):
    require(len(bmp) == 54+4*w*h and bmp[:2] == b"BM", "BMP length")
    require(struct.unpack_from("<I4xIIiiHHII",bmp,2) ==
            (len(bmp),54,40,w,-h,1,32,0,w*h*4), "BMP header or orientation")
    require(bmp[57::4] == b"\xff"*(w*h), "unexpected unused channel")
    return bmp[54:]


def crop(data, stride, region):
    left,top,w,h = region
    return b"".join(data[(stride*y+x)*4+2:(stride*y+x)*4+3]+
                    data[(stride*y+x)*4+1:(stride*y+x)*4+2]+
                    data[(stride*y+x)*4:(stride*y+x)*4+1]
                    for y in range(top,top+h) for x in range(left,left+w))


def check_cycles(rows):
    require(len(rows)==cycle.STEPS,"missing stress frames")
    observed = {}
    for i,r in enumerate(rows):
        phase = i%4 if i < cycle.STEPS-1 else 4
        mode = i//cycle.HALF%2
        expected = cycle.expected(phase)
        require(r["scene"] == list(cycle.CANVAS) and r["resets"] == i//cycle.HALF and
                r["back"] == list(cycle.MONITOR if mode else cycle.CANVAS) and
                r["scene_rgb32"] == expected and
                (mode or (r["back_rgb32"] == expected and not r["different"])), "reset image")
        require(r["textures"] == (8 if phase<3 else 7 if phase==3 else 5) and
                r["texture_bytes"] == 8454144+(r["textures"]-5)*256*256*4, "residency growth")
        key = f"{mode}:{phase}"
        require(observed.setdefault(key,r["back_rgb32"]) == r["back_rgb32"], "repeat drift")
    return dict(frames=len(rows),resets=rows[-1]["resets"],peak_bytes=rows[-1]["peak_bytes"],
                final_bytes=rows[-1]["texture_bytes"],final_textures=rows[-1]["textures"],
                samples=observed,digest=digest(rows))


def summary(rows):
    return dict(frames=len(rows), quads=sum(r["quads"] for r in rows),
                resets=rows[-1]["resets"], peak_bytes=rows[-1]["peak_bytes"],
                final_bytes=rows[-1]["texture_bytes"], final_textures=rows[-1]["textures"],
                scene=[r["scene_rgb32"] for r in rows],back=[r["back_rgb32"] for r in rows],
                differing=[r["different"] for r in rows], digest=digest(rows))


def match(rows,reference):
    require(len(rows)==len(reference) and
            all(r["scene"] == r["back"] == list(UHD) and r["different"] == 0 and
                r["scene_rgb32"] == r["back_rgb32"] == target
                for r,target in zip(rows,reference,strict=True)), "4K readback mismatch")


def cases(model, system=False):
    tests = {}
    graph = read_json("graph_render")
    matte = read_json("masks")["gpu"]
    nts = read_json("textures")
    saved = read_json("reload")["cases"]
    def run(name, *args, **kwargs):
        rows = replay(model,*args,**kwargs)
        print(f"{name:16} {len(rows):4} frames, {rows[-1]['resets']:2} resets",flush=True)
        tests[name] = summary(rows)
        return rows

    for mode, name, opts in ((14,"aligned",["align-2x"]),(17,"direct",["studio"])):
        rows = run(f"tiles_{name}", g.stage(mode),g.timeline(mode),opts,[("--bin","art",g.pack())])
        match(rows,[r["rgb32"] for r in graph["gpu"]["timeline"]])
        require(rows[-1]["textures"] == 5, "unreleased test tiles")
        dims = g.CANVAS[mode]
        rows = run(f"mask_{name}", masks.stage(mode),masks.timeline(dims),opts,
                   [("--bin","art",masks.pack(dims))])
        match(rows,[r["rgb32"] for r in matte["timeline"]])
        require(sum(r["masks"] for r in rows)==2, "missed transition")

    for family, tag in [(None,"fixture")]+([(FAMILY,"gdi")] if system else []):
        args = ["font="+family] if family else []
        for opt in ("align-2x","fit-2x"):
            rows = run(f"{tag}_{opt}",font_stage(),OPTS["frames"],[opt,*args])
            targets = [r["sharp_rgb32"] for r in nts[tag]["timeline"]]
            if opt == "align-2x":
                match(rows,targets)
            else:
                require([r["scene_rgb32"] for r in rows] == targets and
                        all(r["different"] == t["legacy_delta"] and r["back_rgb32"] == t["legacy_rgb32"]
                            for r,t in zip(rows,nts[tag]["gpu"],strict=True)), "text control")
            # Two initial clears, four staggered strips, one repaint with
            # a full upload, an explicit clear, then a new line and an idle frame.
            require([r["text"] for r in rows] == [3,1,1,1,3,1,1,0],
                    "unexpected text texture writes")

    for key, mode, phases, discard in reloads.CASES:
        args = ["studio" if mode == 17 else "align-2x"]
        if phases:
            args.append(reloads.load_option(phases))
        rows = run(f"reload_{key}",reloads.restore_stage(mode,discard),reloads.timeline(),
                   args,[("--bin","art",reloads.assets())])
        info = saved[key]
        require(len(rows) == info["presents"] and all(r["different"]==0 for r in rows) and
                [r["load"] for r in rows if "load" in r] == [t[2:5] for t in info["load"]] and
                sum(r["previews"] for r in rows)==3 and rows[-1]["textures"]==5,"slot sequence")
        previews = [r["preview_rgb32"] for r in rows if r["previews"]]
        require(len(set(previews))==3,"stale preview")
        tests[f"reload_{key}"]["previews"] = previews

    rows = run("saved",save_stage(),FRAMES["save_stage"],["studio"])
    require([r["sweep"] for r in rows if r["previews"]] == [2] and
            all(r["different"]==0 for r in rows), "save preview timing")
    rows = run("window",window_stage(),FRAMES["window_stage"],["studio"],
               [("--loose","art/tiles",card(399,150))],PANEL)
    require([r["back"] for r in rows] == [list(s[6:8]) for s in FRAMES["window_stage"]] and
            rows[-1]["resets"]==4 and rows[-1]["scene_rgb32"]==rows[-2]["scene_rgb32"] and
            all(r["textures"]==7 for r in rows),"residency across 4K switches")

    rows = replay(model,cycle.stage(),cycle.timeline(),[],[("--bin","art",cycle.assets())],cycle.MONITOR)
    tests["cycle"] = check_cycles(rows)
    print(f"cycle            {len(rows):4} frames, {rows[-1]['resets']:2} resets",flush=True)

    # Capture a full 4K frame through the binary pipe, including the part
    # update across four source tiles. Compare its RGB crop to the probe.
    data = pixels(replay(model,g.stage(),g.timeline(14),["align-2x"],[("--bin","art",g.pack())],
                         shot=6),*UHD)
    gpu = graph["gpu"]
    patch = gpu["rgb24"][gpu["timeline"][5]["patch"]]
    require(crop(data,UHD[0],gpu["region"]) == bytes.fromhex(patch), "wrong 4K part crop")
    shots = dict(tiles_sha256=sha256(data).hexdigest())
    # The grayscale square came through the ordinary interpreter and draw path.
    data = pixels(replay(model,g.ramp(),resources=[("--loose","art/ramp",g.ramp_asset())],
                         monitor=(640,480),shot=1),640,480)
    gray = crop(data,640,(0,0,256,256))
    require(gray[::3] == gray[1::3] == gray[2::3] and
            g.alpha_summary(gray[::3]) == graph["alpha"], "opacity capture mismatch")
    shots["alpha_sha256"] = sha256(data).hexdigest()
    # Exercise DirectShow-style four-byte RGB24 pitch with the model's
    # deterministic sample. The sign of V gives bottom-up source orientation.
    w,h = 13,7
    stride = (w*3+3)&~3
    movie = movie_layer(mode=0)
    data = pixels(replay(model,movie,args=["movie=13x7","movie-sample","caps=2"],
                         monitor=(640,480),shot=1),640,480)
    for y in range(h):
        for x in range(w):
            start = (h-1-y)*stride+x*3
            target = 4*(640*y+x)
            require(data[target:target+3] == bytes(((start+i)*37+11)&255 for i in range(3)),
                    "movie row or color order")
    shots["movie_sha256"] = sha256(data).hexdigest()
    # Read back the saved thumbnail as a real sprite before and after a
    # Load, isolated from the other layers in this script.
    normal = tests["reload_normal"]["previews"]
    for frame, expected in ((3,normal[0]),(13,rgb32({},96*72)),(17,normal[2])):
        data = pixels(replay(model,reloads.restore_stage(),reloads.timeline(),
                             ["align-2x",reloads.load_option(reloads.FULL)],
                             [("--bin","art",reloads.assets())],shot=frame),*UHD)
        patch = crop(data,UHD[0],(3330,1960,96,72))
        value = rgb32({i:patch[i*3:i*3+3][::-1] for i in range(96*72)},96*72)
        require(value == expected, "actual thumbnail sprite differs from captured preview")
        shots[f"thumbnail_{frame}_sha256"] = sha256(data).hexdigest()

    # A previous-frame sprite should reproduce the preceding solid even
    # after its source layer is hidden. Check an independent screen hash.
    f = Fixture(mode=0).label("main").emit("init",0,0)
    f.call("ColorSet",12,110,90,45,255).call("PrimSetTile",3,12,607,459,33,21)
    f.call("PrimGroupIn",3,0).call("ThreadNext").call("PrimSetDraw",3,0)
    f.call("PrimSetSprt",4,-1,0,0).call("PrimGroupIn",4,0).call("ThreadNext")
    f.call("PrimSetDraw",4,0).call("ThreadNext")
    rows = run("history",f.emit("ret").finish(),[sample(16,client=(640,480))]*3,monitor=(640,480))
    prior = rgb32({640*y+x:(45,90,110) for y in range(459,480) for x in range(607,640)},640*480)
    require([r["back_rgb32"] for r in rows] == [prior,prior,rgb32({},640*480)],"history image")
    total = sum(t["frames"] for t in tests.values())
    large = sum(t["frames"] for k,t in tests.items() if k not in ("cycle","history","window"))
    large += sum(tuple(s[6:8])==UHD for s in FRAMES["window_stage"])
    return dict(tests=tests, screenshots=shots, frames=total, uhd_backs=large)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model",type=Path,default=DEFAULT_MODEL)
    p.add_argument("--also-model",type=Path)
    p.add_argument("--system",action="store_true",help="also check the tested system GDI font")
    p.add_argument("--strict",action="store_true",help="also match this host's recorded readbacks")
    p.add_argument("--write",action="store_true")
    opts = p.parse_args()
    require(not opts.write or (opts.also_model and opts.system), "both builds and GDI required")
    result = cases(opts.model.resolve(),opts.system)
    if opts.also_model:
        require(result==cases(opts.also_model.resolve(),opts.system), "different presenter results")
    if opts.strict:
        saved = read_json("presenter")
        require(all(t==saved["tests"][name] for name,t in result["tests"].items()) and
                result["screenshots"]==saved["screenshots"],"different recorded GPU output")
    if opts.write:
        (ROOT/"db"/"presenter.json").write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",
                                               encoding="utf-8", newline="\n")
    print(f"per architecture: {result['frames']} measured frames, "
          f"{result['uhd_backs']} UHD, {len(result['screenshots'])} binary captures")


if __name__ == "__main__":
    main()
