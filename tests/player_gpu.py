"""Compare real hidden HWND delivery and HAL presentations with the pump model."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from fixtures import ROOT, require, read_json
from support import DEFAULT_MODEL, digest, run, screen_args
from presenter_diff import pixels, UHD
from plate_gpu import CHARTS, measure
from window_cases import messages
import idle_cases
import plate_cases as plate
import slider_cases as slider


def prepare(path, case):
    source = path / "sample.hcb"
    source.write_bytes(case.script)
    mounts = []
    for i,(kind,alias,raw) in enumerate(case.mounts):
        name = path / f"fixture{i}.bin"
        name.write_bytes(raw)
        mounts.extend((kind,alias,name))
    return source,mounts


def validate(observations,expected,case,name,initial_resets=0):
    frames,steps = [],[]
    resets = initial_resets
    for row in observations[:-1]:
        if row["backend"] == "d3d9":
            require(row["frame"] == len(frames)+1, "presentation order")
            frames.append(row)
            continue
        m = expected[len(steps)]
        records = m["calls"]
        resets += sum(r[0]=="reset" for r in records)
        state = dict(backend="window",run=m["state"][4],delta=m["state"][5],
                     mode=m["modes"][2],request=m["modes"][1],raw=m["input"][0],
                     down=m["input"][2],wheel=m["input"][6],cursor=m["input"][8:10],
                     slot=m["checkpoint"],presented=len(frames),resets=resets,
                     client=m["output"][:2],variables=m["variables"])
        require(state==row,f"{name} step {len(steps)+1}: {state} vs {row}")
        steps.append(row)
    last = observations[-1]
    total = sum(cmd[0]=="present" for m in expected for cmd in m["calls"])
    routed = sum(s[0] in ("parent","child") for s in case.steps)
    require(last["backend"]=="win32" and last["hidden"]==last["replay"]==1
            and len(steps)==len(expected)==len(case.steps) and last["routed"]==routed
            and total==last["frames"]==len(frames) and last["resets"]==resets
            and last["sweeps"]==sum(m["state"][4] for m in expected)
            and last["paints"]+last["sweeps"]==total and last["end"]==expected[-1]["state"][-1],
            f"{name} window totals")
    require(all(f["different"] in (0,None) and (f["different"]==0)==(f["scene"]==f["back"])
                for f in frames),f"{name} direct copies")
    result = dict(frames=total,resets=resets,sweeps=last["sweeps"],paints=last["paints"],
                  messages=routed,steps=len(steps),last=last["end"],states=digest(steps),
                  hardware=digest(frames),peak_bytes=max(r["peak_bytes"] for r in frames))
    return result,frames,steps


def replay(model, case, name, hd=False):
    stream = messages(case.steps)
    with TemporaryDirectory() as temp:
        source,mounts = prepare(Path(temp),case)
        args = ["pump",source,*screen_args((case.canvas,case.monitor)),"--graph-updates",*mounts]
        expected = run(model,args,stdin=stream)
        command = ["play",source,"--replay=%dx%d"%case.monitor,*mounts]
        if hd:
            command += ["align-2x","font="+plate.FAMILY]
        observations = run(model,command,stdin=stream)
        result,frames,steps = validate(observations,expected,case,name)
        if hd:
            result.update(chart(model,command,stream,frames,steps))
        print(f"{name:10} {result['frames']} presentations, {result['messages']} messages, {result['resets']} resets",flush=True)
        return result


def chart(model,command,stream,frames,steps):
    require(all(f["scene"]==f["back"]==list(UHD) and not f["different"] for f in frames),
            "missing UHD output")
    require(frames[10]["previews"]==1 and frames[16]["back_rgb32"]==frames[12]["back_rgb32"]
            and frames[17]["back_rgb32"]==frames[10]["back_rgb32"] and frames[17]["text"]>0,
            "unexpected frame of slot restore")
    positions = {r["presented"]:r["variables"][0][1] for r in steps}
    require([positions[i] for i in (1,2,4,9,13,18,21)] == [1408,96,1824,256,288,256,1687],
            "slider did not follow VM code")
    shots = {}
    def capture(index):
        result = subprocess.run([model,*command,f"--bmp={index}"],input=stream,
                                capture_output=True,timeout=120)
        require(not result.returncode,f"player capture failed: {result.stderr[:160]!r}")
        shots[str(index)] = sha256(result.stdout).hexdigest()
        return pixels(result.stdout,*UHD)
    low,high = capture(2),capture(4)
    sources = {"radial":plate.radial(),"strip":plate.grating()}
    changes = {}
    for key,box in CHARTS.items():
        require(not measure(high,sources[key],box)["changed"],key+" native detail")
        changes[key] = measure(low,sources[key],box)["changed"]
        require(changes[key]>0,key+" low reference")
    checked = 0
    line = bytes((*plate.COLORS[5][::-1],255))*2
    for index in (1,9,18,21):
        bitmap = capture(index)
        split = 2*positions[index]
        for x,y,w,h in CHARTS.values():
            left,right = x*2,x*2+w
            for j in range(2*y,2*y+h):
                start = 4*(j*UHD[0]+left)
                stop = start+4*w
                cut = 4*(j*UHD[0]+split)
                if left <= split < right:
                    row = high[start:cut]+line+low[cut+8:stop]
                else:
                    row = (high if split >= right else low)[start:stop]
                require(bitmap[start:stop]==row,f"slider split {index}, row {j}")
                checked += w
    require(shots["9"]==shots["18"],"saved and restored presentations differ")
    return dict(captures=shots,compared=checked,coarse_difference=changes,scene=list(UHD),
                layers=[f["text"] for f in frames],rgb=[f["back_rgb32"] for f in frames])


def realtime(model):
    with TemporaryDirectory() as temp:
        src,mounts = prepare(Path(temp),idle_cases.cases()["graphic"])
        rows = run(model,["play",src,"--hidden=24",*mounts])
        last = rows[-1]
        require(last["hidden"] and not last["replay"] and last["frames"]==last["sweeps"]==24
                and all(r["different"]==0 for r in rows[:-1]) and 0 < last["delta"] <= 300000
                and sum(r["previews"] for r in rows[:-1])==1, "hidden realtime run")
        src = Path(temp)/"plate.hcb"
        src.write_bytes(plate.scene())
        src.with_suffix(".bin").write_bytes(plate.assets())
        output = run(model,["play",src,"--hidden=4","align-2x","font="+plate.FAMILY,
                            "--bin","art",src.with_suffix(".bin")])
        a,b,last = output
        require(a["scene"]==b["scene"]==a["back"]==b["back"]==list(UHD) and
                a["back_rgb32"]==b["back_rgb32"] and not a["different"] and not b["different"]
                and b["resets"]==1,"real display fit")
        w,h = last["display"]
        client = [w,w*9//16] if w*9 <= h*16 else [h*16//9,h]
        require(last["client"]==client and last["hidden"] and not last["replay"], "fit client")
        return dict(display=last["display"],client=client,canvas=last["canvas"],
                    scene=a["scene"],back=b["back"],rgb=b["back_rgb32"],frames=26)


def verify(model):
    tests = {name:replay(model,c,name) for name,c in idle_cases.cases().items()}
    tests["slider"] = replay(model,slider.trial(),"slider",True)
    clocks = realtime(model)
    total = {key:sum(row[key] for row in tests.values())
             for key in ("messages","steps","sweeps","paints","frames","resets")}
    return dict(tests=tests,total=total,clock=clocks)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model",type=Path,default=DEFAULT_MODEL)
    parser.add_argument("--also-model",type=Path)
    parser.add_argument("--write",action="store_true")
    parser.add_argument("--strict",action="store_true")
    args = parser.parse_args()
    require(not args.write or args.also_model, "verify both architectures before writing")
    report = verify(args.model.resolve())
    if args.also_model:
        require(report == verify(args.also_model.resolve()), "different player results")
    if args.strict:
        require(read_json("player")==report,"player or local hardware changed")
    if args.write:
        (ROOT/"db"/"player.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8",newline="\n")


if __name__ == "__main__":
    main()
