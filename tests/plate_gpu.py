"""Measure native-frequency test patterns after three D3D9 presentation paths."""
import argparse
from hashlib import sha256
from pathlib import Path
import json

from fixtures import ROOT, require, read_json
from support import DEFAULT_MODEL
from presenter_diff import replay, pixels, UHD
import plate_cases as plate

PATHS = {"scaled":[], "fit":["fit-2x"], "aligned":["align-2x"]}
CHARTS = {"radial": (*plate.ORIGIN,plate.SIDE,plate.SIDE), "strip":plate.STRIP}


def measure(screen, source, box):
    ox,oy,w,h = box
    expected = len(source)//3
    require(len(source)==w*h*3 and len(screen)==UHD[0]*UHD[1]*4, "surface dimensions")
    # Each bit is set when ANY of the three color components differs.
    changed = 0
    for j in range(h):
        begin = 4*((oy*2+j)*UHD[0]+ox*2)
        row = screen[begin:begin+w*4]
        ref = source[j*w*3:(j+1)*w*3]
        mask = 0
        for i in range(3):
            mask |= int.from_bytes(row[i::4],"little") ^ int.from_bytes(ref[i::3],"little")
        if mask:
            changed += w-mask.to_bytes(w,"little").count(0)
    return dict(region=[ox*2,oy*2,w,h],pixels=expected,changed=changed,exact=expected-changed)


def run(model,outputs=None):
    stats = {}
    sources = {"radial":plate.radial(),"strip":plate.grating()}
    mount = [("--bin","art",plate.assets())]
    for name,path in PATHS.items():
        params = [model,plate.scene(),plate.timeline(),[*path,"font="+plate.FAMILY],mount]
        row, = replay(*params)
        bmp = replay(*params,shot=1)
        screen = pixels(bmp,*UHD)
        scenesize = [1920,1080] if name=="scaled" else list(UHD)
        require(row["back"]==list(UHD) and row["scene"]==scenesize,"target size")
        tests = {k:measure(screen,sources[k],box) for k,box in CHARTS.items()}
        # The first 320x144 sample alternates dark and turquoise pixels.
        # Measure the green range in the middle, away from any outer borders.
        line = screen[4*(1312*UHD[0]+272)+1:4*(1312*UHD[0]+560)+1:4]
        require(len(line)==288, "line window")
        changed = sum(t["changed"] for t in tests.values())
        stats[name] = dict(scene=row["scene"],back=row["back"],scene_rgb32=row["scene_rgb32"],
                           back_rgb32=row["back_rgb32"],scene_difference=row["different"],
                           changed=changed,green_range=[min(line),max(line)],regions=tests,
                           sha256=sha256(bmp).hexdigest())
        if outputs is not None:
            outputs[name] = bmp
        print(f"{name}: {changed:,} differing pixels in the two patterns, "
              f"G={min(line)}..{max(line)}",flush=True)
    require(stats["fit"]["scene_rgb32"] == stats["aligned"]["scene_rgb32"] and
            stats["fit"]["scene_difference"]>0 and stats["aligned"]["scene_difference"]==0,
            "unexpected fitted scene")
    require(stats["scaled"]["changed"]>0 and stats["fit"]["changed"]>0 and
            stats["aligned"]["changed"]==0 and stats["aligned"]["green_range"]==[20,225],
            "unexpected pattern results")
    return dict(tested=sum(len(x)//3 for x in sources.values()),paths=stats,
                family=plate.FAMILY,canvas=[1920,1080])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model",type=Path,default=DEFAULT_MODEL)
    parser.add_argument("--also-model",type=Path)
    parser.add_argument("--write",action="store_true")
    parser.add_argument("--strict",action="store_true")
    parser.add_argument("--export",type=Path,help="new folder for three local diagnostic BMP files")
    args = parser.parse_args()
    require(not args.write or args.also_model,"record both builds")
    require(not args.export or not args.export.exists(),"choose an unused path for the captures")
    frames = {} if args.export else None
    report = run(args.model.resolve(),frames)
    if args.also_model:
        require(report==run(args.also_model.resolve()),"different plate results")
    if args.strict:
        require(report==read_json("plate"),"recorded results differ")
    if args.write:
        (ROOT/"db"/"plate.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8",newline="\n")
    if args.export:
        args.export.mkdir()
        (args.export/"measurements.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8",newline="\n")
        for name,data in frames.items():
            with (args.export/(name+".bmp")).open("xb") as f:
                f.write(data)


if __name__=="__main__":
    main()
