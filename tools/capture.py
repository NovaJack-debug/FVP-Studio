"""Write one model presentation to a new BMP, keeping binary data out of the shell."""
import argparse
from pathlib import Path
import struct
import subprocess

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model",type=Path,default=ROOT/"build"/"fvp-model.exe")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--scene",action="store_true",help="use scene instead of a frame sequence")
    modes.add_argument("--replay",action="store_true",help="play the .steps file in a hidden window")
    parser.add_argument("--frames",type=Path,help="override the .frames or .steps next to the HCB")
    parser.add_argument("number",type=int,help="1-based presentation number, counting Load frames")
    parser.add_argument("output",type=Path)
    parser.add_argument("script",type=Path)
    parser.add_argument("monitor",help="requested size, e.g. 3840x2160")
    parser.add_argument("options",nargs=argparse.REMAINDER,help="model flags and resource mounts")
    args = parser.parse_args()
    if args.output.suffix.lower() != ".bmp" or args.output.exists():
        parser.error("choose a new .bmp file")
    if args.scene and args.frames:
        parser.error("--frames needs a sequence or replay")
    if not 1 <= args.number <= (4096 if args.replay else 100000):
        parser.error("presentation number out of range")
    stream = b""
    if not args.scene:
        source = args.frames or args.script.with_suffix(".steps" if args.replay else ".frames")
        with source.open("rb") as f:
            stream = f.read((16<<20)+1)
        if len(stream) > 16<<20:
            parser.error("input sample file too large")
    mode = "play" if args.replay else "scene" if args.scene else "sequence"
    target = ["--replay="+args.monitor] if args.replay else [args.monitor,"--d3d9"]
    command = [args.model.resolve(),mode,args.script,*target,f"--bmp={args.number}",*args.options]
    result = subprocess.run(command,input=stream,stdout=subprocess.PIPE)
    if result.returncode:
        raise SystemExit(result.returncode)
    data = result.stdout
    if len(data)<54 or data[:2] != b"BM":
        parser.error("model did not return a BMP")
    size,offset,header,w,h,planes,depth = struct.unpack_from("<I4xIIiiHH",data,2)
    if not (size==len(data)==54+w*(-h)*4 and w>0 and h<0 and
            (offset,header,planes,depth)==(54,40,1,32)):
        parser.error("invalid model BMP layout")
    with args.output.open("xb") as out:
        out.write(data)
    print(f"Saved presentation {args.number} ({w}x{-h})")


if __name__ == "__main__":
    main()
