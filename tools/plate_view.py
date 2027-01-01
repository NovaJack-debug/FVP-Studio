"""Bundle three locally recorded D3D9 buffers as an offline, pixel-level comparison."""
import argparse
from base64 import b64encode
from hashlib import sha256
import json
from pathlib import Path
import zlib

from layout import ROOT, read_json, require


def build(folder,report):
    blocks = {}
    for key in ("scaled","fit","aligned"):
        stats = report["paths"][key]
        require(all(type(x) is int and 0 <= x <= 4096 for x in stats["scene"]+stats["green_range"]) and
                type(stats["changed"]) is int and type(report["tested"]) is int, "invalid measurements")
        expected = stats["sha256"]
        data = (folder/(key+".bmp")).read_bytes()
        require(len(data)==33177654 and sha256(data).hexdigest()==expected,
                f"{key} buffer differs from measurement")
        blocks[key] = b64encode(zlib.compress(data,6)).decode("ascii")
    payload = json.dumps(dict(report=report,frames=blocks),ensure_ascii=True,
                         separators=(",",":")).replace("<",r"\u003c")
    template = (ROOT/"viewer"/"plate.html").read_text(encoding="utf-8")
    require(template.count("/*READBACKS*/")==1, "plate template")
    return template.replace("/*READBACKS*/",payload)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder",type=Path)
    p.add_argument("--output",type=Path,default=ROOT/"build"/"FVP-4K.html")
    args = p.parse_args()
    local = args.folder/"measurements.json"
    report = json.loads(local.read_text(encoding="utf-8")) if local.is_file() else read_json("plate")
    doc = build(args.folder,report)
    args.output.write_text(doc,encoding="utf-8",newline="\n")
    print("Offline inspection ready:",args.output.name,len(doc.encode("utf-8")),"bytes")


if __name__=="__main__":
    main()
