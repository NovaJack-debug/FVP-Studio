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
from render_cases import predictions, summary  # noqa: E402


def compact_plan(frame):
    """Store selected geometry and operations, without duplicating the renderer in JS."""
    target = tex = scene = 0
    quads, events, textures = [], [], {}
    for i, (op, *args) in enumerate(frame["calls"]):
        if op == "alloc":
            textures[args[0]] = args[1:3]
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
                              b[0] - a[0], b[1] - a[1], *b[5:]])
            if events and events[-1][1:3] == [op, target]:
                events[-1][-1] += 1
            else:
                events.append([i, op, target, 1])
        elif op in ("window", "reset", "begin", "view", "read", "mask", "upload",
                    "end", "copy", "present"):
            events.append([i, op, *args])
    return dict(view=frame["views"][0], output=frame["output"], texture=textures[scene],
                quads=quads, events=events)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, default=DEFAULT_MODEL)
    args = parser.parse_args()
    ui = ROOT / "viewer"
    db = {k: read_json(k) for k in ("profiles", "samples", "verification", "syscalls",
          "opcodes", "core", "functions", "structures", "globals", "semantics", "modes", "trace",
          "renderer", "hardware", "images", "cg_path")}
    frames = predictions(args.model.resolve())
    require(summary(frames)["tests"] == db["renderer"]["tests"], "different renderer results")
    db["plans"] = {name: compact_plan(frames[name]) for name in (
        "hcb_card", "hcb_overlay", "panel_tiles", "up", "uhd_preview", "history", "mask_test")}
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
                                                  for file in ("coverage.js", "render.js", "app.js"))),
                           ("/*DATA*/", payload)):
        require(html.count(token) == 1, "bad viewer template marker")
        html = html.replace(token, content)
    target = ROOT / "build" / "FVP-Engine-Research.html"
    target.parent.mkdir(exist_ok=True)
    target.write_text(html, encoding="utf-8", newline="\n")
    print("build/FVP-Engine-Research.html ready")


if __name__ == "__main__":
    main()
