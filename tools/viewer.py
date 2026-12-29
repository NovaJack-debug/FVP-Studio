"""Build the self-contained local research notebook. No web server or external URLs."""
import argparse
import json
from pathlib import Path
import sys

from layout import ROOT, read_json, require
from read import lift, pseudocode

sys.path.insert(0, str(ROOT / "tests"))
from fixtures import demo  # noqa: E402
from support import DEFAULT_MODEL, trace, digest  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, default=DEFAULT_MODEL)
    args = parser.parse_args()
    ui = ROOT / "viewer"
    db = {k: read_json(k) for k in ("profiles", "samples", "verification", "syscalls",
          "opcodes", "core", "functions", "structures", "globals", "semantics", "modes", "trace")}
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
                                                  for file in ("coverage.js", "app.js"))),
                           ("/*DATA*/", payload)):
        require(html.count(token) == 1, "bad viewer template marker")
        html = html.replace(token, content)
    target = ROOT / "build" / "FVP-Engine-Research.html"
    target.parent.mkdir(exist_ok=True)
    target.write_text(html, encoding="utf-8", newline="\n")
    print("build/FVP-Engine-Research.html ready")


if __name__ == "__main__":
    main()
