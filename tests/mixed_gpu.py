"""Compare mixed-stage 4K HAL readbacks with independent, CPU-composited text."""
import argparse
from hashlib import sha256
from pathlib import Path
import json

from fixtures import ROOT, read_json, require
from support import DEFAULT_MODEL
from presenter_diff import pixels, replay, summary, UHD
import mixed_cases as mx


def compose(rows, scale):
    """Rebuild the two remaining text slots from their individual clipped writes."""
    buffers = {}
    publications = 0
    for row in rows:
        for event in row.get("graph_updates", []):
            if event["slot"] < 4096:
                continue
            slot = event["slot"]-4096
            w,h = event["size"]
            action = event["action"]
            if action == "release":
                del buffers[slot]
            elif action in ("text_alloc","text_clear"):
                buffers[slot] = (w,h,bytearray(w*h*4))
            else:
                require(action == "text_publish", "unknown text operation")
                publications += 1
                left,top,right,bottom = event["patch"]
                data = bytes.fromhex(event["argb"])
                length = 4*(right-left)
                require(len(data)==(bottom-top)*length and 0<=left<right<=w and
                        0<=top<bottom<=h, "invalid text patch")
                layer = buffers[slot][2]
                for j in range(top,bottom):
                    dest,src = 4*(w*j+left),length*(j-top)
                    layer[dest:dest+length] = data[src:src+length]
    require(set(buffers)=={1,4} and publications>0, "unexpected final text layers")
    # At this point the graph image and transition have both gone. Blend the
    # two active boxes over the opaque blue background in their script order.
    output = bytearray(bytes((62,27,6,255))*(UHD[0]*UHD[1]))
    nonzero = 0
    for slot,ox,oy in ((4,92,70),(1,93,126)):
        w,h,data = buffers[slot]
        for pos in range(0,len(data),4):
            alpha = data[pos]
            if not alpha:
                continue
            nonzero += 1
            y,x = divmod(pos//4,w)
            i = 4*((oy*scale+y)*UHD[0]+ox*scale+x)
            for channel in range(3):
                output[i+channel] = (data[pos+3-channel]*alpha+output[i+channel]*(255-alpha)+127)//255
    require(nonzero>0, "expected visible text")
    return output,nonzero


def verify(model, mode, save, family, timing):
    adapter = "align-2x" if mode==14 else None
    rows = mx.execute(model,mode,save,family,adapter=adapter,timing=timing)
    args = [adapter or "studio"]
    if family:
        args.append(f"font={family}")
    if save and timing:
        args.append(mx.load_option(timing))
    def render(shot=0):
        return replay(model,mx.scene(mode,save),mx.timeline(mode,save),args,
                      [("--bin","art",mx.assets(mode,save))],shot=shot)
    frames = render()
    require(len(frames)==sum(c[0]=="present" for r in rows for c in r["calls"]), "missing frame")
    require(all(f["scene"]==f["back"]==list(UHD) and f["different"]==0 for f in frames),
            "unexpected intermediate image or sampling")
    expected_edits = sum(e["slot"]>=4096 and e["action"]!="release"
                         for r in rows for e in r.get("graph_updates",[]))
    observed = sum(f["text"] for f in frames)
    require(observed==expected_edits and frames[-1]["textures"]==7,
            f"text uploads or final resources {observed}/{expected_edits}/{frames[-1]['textures']}")
    expected,count = compose(rows,2 if adapter else 1)
    actual = pixels(render(len(frames)),*UHD)
    if actual != expected:
        index = next(i for i,(a,b) in enumerate(zip(actual,expected,strict=True)) if a!=b)
        raise ValueError(f"pixel mismatch {divmod(index//4,UHD[0])} byte {index%4}: "
                         f"{actual[index]} vs {expected[index]}")
    return dict(**summary(frames), uploads=observed, marked=count,
                masks=sum(f["masks"] for f in frames), final_bgra_sha256=sha256(actual).hexdigest())


def run(model,system):
    cases = {}
    for mode,name in ((14,"aligned"),(17,"direct")):
        for save,timing,key in ((False,None,"mask"),(True,mx.FULL,"load"),(True,None,"instant")):
            family = mx.FAMILY if system else None
            result = verify(model,mode,save,family,timing)
            cases[name+"_"+key] = result
            print(f"{name} {key}: {result['frames']} frames, {result['uploads']} writes, "
                  f"{result['marked']} nonzero source texels, full capture OK",flush=True)
        require(cases[name+"_load"]["final_bgra_sha256"]==cases[name+"_instant"]["final_bgra_sha256"],
                "skipping the fade changed the loaded result")
    return dict(cases=cases,family=mx.FAMILY if system else None,
                frames=sum(v["frames"] for v in cases.values()),
                pixels_checked=len(cases)*UHD[0]*UHD[1])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model",type=Path,default=DEFAULT_MODEL)
    parser.add_argument("--also-model",type=Path)
    parser.add_argument("--system",action="store_true")
    parser.add_argument("--write",action="store_true")
    parser.add_argument("--strict",action="store_true")
    args = parser.parse_args()
    require(not args.write or (args.system and args.also_model), "both CPU builds with GDI")
    result = run(args.model.resolve(),args.system)
    if args.also_model:
        require(result==run(args.also_model.resolve(),args.system),"different hardware results")
    if args.strict:
        require(result==read_json("mixed_gpu"),"recorded results differ")
    if args.write:
        (ROOT/"db"/"mixed_gpu.json").write_text(json.dumps(result,indent=2)+"\n",
                                              encoding="utf-8",newline="\n")


if __name__ == "__main__":
    main()
