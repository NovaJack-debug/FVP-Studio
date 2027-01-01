"""Compare hidden Win32 sessions, shutdown bytes and complete 4K back buffers."""
import argparse
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from session_cases import BACK, BOX, MINT, ORANGE, UHD, prepare, trials
from layout import DB, json_text, read_json, require
from player_gpu import validate
from presenter_diff import pixels
from slot_cases import binary
from support import DEFAULT_MODEL, run
from window_cases import messages


def check_image(screen, x, y, color):
    # Derive every row from the rectangle, independent of draw commands and UVs.
    width,height = UHD
    left,top,w,h = (2*x,2*y,2*BOX[2],2*BOX[3])
    bg = bytes((*reversed(BACK),255))
    tile = bytes((*reversed(color[:3]),255))
    outside = bg*width
    inside = bg*left+tile*w+bg*(width-left-w)
    for j in range(height):
        expected = inside if top<=j<top+h else outside
        require(screen[4*j*width:4*(j+1)*width]==expected,f"4K color mismatch in row {j}")
    return sha256(screen).hexdigest()


def verify(model):
    cases = {}
    fixed, shifted = BOX[:2], (24,40)
    captures = {
        "reload": [(1,fixed,MINT),(2,shifted,ORANGE),(3,shifted,ORANGE),
                   (4,fixed,ORANGE),(5,fixed,ORANGE),(6,fixed,ORANGE)],
        "native": [(1,fixed,MINT),(2,fixed,ORANGE)],
        "focus_typed": [(1,fixed,(0,0,0,255))],
        "focus_allow": [(1,fixed,MINT)],
        "next": [(1,fixed,ORANGE)]
    }
    for name, obs in trials(model).items():
        case = obs.case
        with TemporaryDirectory(prefix="window-session-") as folder:
            script,options = prepare(Path(folder),case,obs.previous)
            stream = messages(case.steps)
            command = ["play",script,"--replay=%dx%d"%case.monitor,
                       "studio" if case.canvas==UHD else "align-2x", *options]
            data = run(model,command,stdin=stream)
            resets = sum(r[0]=="reset" for r in obs.initial["calls"])
            stats,frames,_ = validate(data,obs.rows,case,name,resets)
            require(all(f["scene"]==f["back"]==list(UHD) and f["different"]==0 for f in frames),
                    name+" native scene size")
            exported = binary(model,[*command,"--settings-export"],stream)
            require(exported==obs.closed,name+" shutdown differs from window model")
            stats["bytes"] = len(exported)
            if obs.saved:
                raw = binary(model,[*command,"--settings-export","--last-save"],stream)
                require(raw==obs.saved and raw!=obs.closed,name+" save-time system copy")
                stats["bytes"] += len(raw)
                # A fresh scene texture is cleared by this host before its first use.
                require(frames[0]["previews"]==1 and frames[0]["preview_rgb32"]==
                        (2166136261*pow(16777619,96*72*3,1<<32))&0xffffffff,
                        name+" initial blank preview")
            stats["pixels"] = {}
            for frame,xy,rgba in captures.get(name,[]):
                bmp = binary(model,[*command,"--bmp="+str(frame)],stream)
                stats["pixels"][str(frame)] = check_image(pixels(bmp,*UHD),*xy,rgba)
            cases[name] = stats
        print(f"{name:14} {stats['frames']} frames, {stats['resets']} resets, "
              f"{len(stats['pixels'])} 4K captures",flush=True)
    read = lambda name: cases[name]["pixels"]
    require(read("reload")["1"]==read("native")["1"]==read("focus_allow")["1"] and
            read("reload")["4"]==read("native")["2"]==read("next")["1"],
            "native and 2x scenes differ")
    total = {k:sum(row[k] for row in cases.values()) for k in
             ("messages","steps","sweeps","paints","frames","resets","bytes")}
    total["captures"] = sum(len(row["pixels"]) for row in cases.values())
    total["pixels"] = total["captures"]*UHD[0]*UHD[1]
    return dict(cases=cases,total=total)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model",type=Path,default=DEFAULT_MODEL)
    parser.add_argument("--also-model",type=Path)
    parser.add_argument("--strict",action="store_true")
    parser.add_argument("--write",action="store_true")
    args = parser.parse_args()
    require(not args.write or args.also_model,"verify both architectures before writing")
    report = verify(args.model.resolve())
    if args.also_model:
        require(report==verify(args.also_model.resolve()),"different startup results")
    if args.strict:
        require(report==read_json("session_gpu"),"session GPU or local hardware changed")
    if args.write:
        (DB/"session_gpu.json").write_text(json_text(report),encoding="utf-8",newline="\n")
    print(report["total"])


if __name__ == "__main__":
    main()
