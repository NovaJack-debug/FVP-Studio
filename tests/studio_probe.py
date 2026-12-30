"""Optional Windows live checks using a local FVP Studio 1.00 development build.

The only scene is tests/pattern.fvas. Fresh directories only. Keep ALL output
private: the disposable players include files from the user's local installation.
"""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from layout import require


def build(studio, zig, dest, repair=False, align=False, adapter_only=False):
    """Build the D3D adapter in a new directory. Optionally omit pixel diagnostics."""
    require(not adapter_only or repair or align, "choose a repair for --adapter-only")
    require((studio / "VERSION").read_text(encoding="utf-8-sig").strip() == "1.00",
            "expected Studio 1.00 sources")
    dest.mkdir(parents=True, exist_ok=False)
    work = dest / "build"
    work.mkdir()
    native = studio / "native"
    header = zig.parent / "lib/libc/include/any-windows-any/d3d9.h"
    subprocess.run(["node", native / "generate.cjs", header], check=True, cwd=dest)
    source = (work / "forward.c").read_text(encoding="utf-8")
    edits = [] if adapter_only else [
        ('#include "draw.h"', '#include "draw.h"\n#include "pixel_observer.h"'),
        ("present(real);", "pixel_before(real);\npresent(real);"),
        ("dst_window_override,dirty_region);",
         "dst_window_override,dirty_region);\npixel_after(result);"),
        ("RECT sr,dr;src_rect=", "pixel_history(real,src_surface,src_rect,dst_rect);\n"
                                 "RECT sr,dr;src_rect="),
        ("readback(real,pRenderTarget,pDestSurface);", "readback(real,pRenderTarget,pDestSurface);\n"
         'pixel_transfer("read",pRenderTarget,pDestSurface,result);'),
        ("UpdateSurface(real,src_surface,src_rect,dst_surface,dst_point);",
         "UpdateSurface(real,src_surface,src_rect,dst_surface,dst_point);\n"
         'pixel_transfer("upload",src_surface,dst_surface,result);'),
    ]
    if repair:
        p = "&((dev_wrap*)self)->mask"
        include = '#include "draw.h"' if adapter_only else '#include "pixel_observer.h"'
        before_present = "present(real);" if adapter_only else "pixel_before(real);"
        edits.extend([
            (include, include + '\n#include "studio_mask.h"'),
            ("*real;} dev_wrap;", "*real;MaskPair mask;} dev_wrap;"),
            (before_present, f"mask_drop({p});\n" + before_present),
            ("HRESULT result=real->lpVtbl->Reset(", f"mask_drop({p});\nHRESULT result=real->lpVtbl->Reset("),
            ("ULONG result=real->lpVtbl->Release(real);",
             f"mask_drop({p});\nULONG result=real->lpVtbl->Release(real);"),
            ("HRESULT result=readback(real,pRenderTarget,pDestSurface);",
             "HRESULT result=readback(real,pRenderTarget,pDestSurface);\n"
             f"mask_capture({p},real,pRenderTarget,pDestSurface,result);"),
            ("real->lpVtbl->UpdateSurface(real,", f"mask_upload({p},real,"),
        ])
    if align:
        edits.extend([
            ('#include "draw.h"', '#include "draw.h"\n#define FVP_STUDIO_ADAPTER\n#include "studio_present.h"'),
            ("DWORD prev=0;BOOL clamp=", "if((data==orig||data==temp)&&"
             "studio_output(real,data,stride,primitive_type,primitive_count,temp))data=temp;\n"
             "DWORD prev=0;BOOL clamp="),
        ])
    for before, after in edits:
        if before == "ULONG result=real->lpVtbl->Release(real);":
            # Both the adapter and the device contain this statement.
            require(source.count(before) == 2 and source.index("devRelease(") < source.index(before)
                    < source.index("apiRelease("), "unrecognized device release")
            source = source.replace(before, after, 1)
            continue
        require(source.count(before) == 1, "unrecognized Studio renderer source")
        source = source.replace(before, after)
    path = work / "diagnostic.c"
    path.write_text(source, encoding="utf-8", newline="\n")
    subprocess.run([zig, "cc", "-target", "x86-windows-gnu", "-O2", "-s", "-shared",
                    "-I", native, "-I", ROOT / "tests", "-I", ROOT / "engine", path, native / "exports.def",
                    "-luser32", "-lgdi32", "-lbcrypt", "-o", work / "FvHD.dll"],
                   check=True, cwd=dest)
    (dest / "native").mkdir()
    shutil.copyfile(native / "exports.def", dest / "native/exports.def")
    subprocess.run(["node", native / "verify-exports.cjs"], check=True, cwd=dest)
    digest = sha256((work / "FvHD.dll").read_bytes()).hexdigest()
    metadata = dict(repair=repair, align=align, adapter_only=adapter_only, sha256=digest)
    (work / "observer.json").write_text(json.dumps(metadata), "ascii")
    print("Built test renderer", digest)


def pair_games(folders):
    from layout import select_games
    used = set()
    for folder in folders:
        pairs = list(select_games([folder]))
        require(len(pairs) == 1, "expected one supported pair in the directory")
        p, _, _ = pairs[0]
        require(p["id"] not in used, "duplicate build")
        used.add(p["id"])
        yield p, folder


def prepare(cli, observer, dest, folders, height, alpha=False, fit=False, compose=False,
            overlay=False, history=False, mask=False, target=2160, source_4k=False, source_qhd=False, depth=False):
    """Generate an independent working copy. Never change the input game or Studio."""
    require(os.name == "nt", "the live test needs Windows")
    require(not compose or height == 1080, "composition control needs the 1080 card")
    require(compose or target == 2160, "--target requires --compose")
    info = json.loads(observer.with_name("observer.json").read_text("ascii"))
    require(not info.get("adapter_only"), "pixel measurements need a diagnostic build")
    require(sha256(observer.read_bytes()).hexdigest() == info["sha256"], "observer build differs")
    for folder in folders:
        require(not dest.is_relative_to(folder), "keep output outside game folders")
    dest.mkdir(parents=True, exist_ok=False)
    author = dest / "project"
    commands = [sys.executable, "-S", ROOT / "tests/pattern.py", author, "--height", str(height)]
    if alpha:
        commands.append("--alpha")
    if source_4k:
        commands.append("--source-4k")
    if source_qhd:
        commands.append("--source-qhd")
    if depth:
        commands.append("--depth")
    if overlay:
        commands.append("--overlay")
    if history:
        commands.append("--history")
    if mask:
        commands.append("--mask")
    subprocess.run(commands, check=True)
    script = author / "pattern.hcb"
    subprocess.run([cli, "asm", author / "pattern.fvas", script], check=True)
    for p, game in pair_games(folders):
        home = dest / "prepared" / p["id"]
        command = [cli, "prepare", game, "--project", "--home", home, "--script", script,
                   "--size", str(target if compose else height), "--trace"]
        if not fit:
            command.append("--window")
        subprocess.run(command, check=True, stdout=subprocess.DEVNULL)
        candidates = list(home.rglob("FvpPlay.exe"))
        require(len(candidates) == 1, "expected one fresh player")
        prepared = candidates[0].parent
        # Independent, flat copy. Keep the stock control and every source file intact.
        player = dest / "live" / p["id"]
        (player / "art").mkdir(parents=True)
        (player / "save").mkdir()
        for name in ("FvpPlay.exe", "FvHD.ini", "Studio.hcb", "art/check",
                     "cursor1.ani", "cursor2.ani", "cursor3.ani"):
            if name.endswith(".ani") and not (prepared / name).exists():
                continue
            shutil.copyfile(prepared / name, player / name)
        shutil.copyfile(observer, player / "FvHD.dll")
        if overlay:
            shutil.copyfile(prepared / "art/cut", player / "art/cut")
            with (player / "FvHD.ini").open("ab") as stream:
                stream.write("TestOverlay=1\r\n".encode("utf-16-le"))
        if mask:
            shutil.copyfile(prepared / "art/wipe", player / "art/wipe")
            with (player / "FvHD.ini").open("ab") as stream:
                stream.write("TestMask=1\r\n".encode("utf-16-le"))
        src = (game / p["exe"]).read_bytes()
        test = (player / "FvpPlay.exe").read_bytes()
        # These PE32 images store the .text RVA 0x1000 at file offset 0x400.
        # Include Graph, Video, transition dispatch, main layers, drawing APIs
        # and window controller. Exclude the Studio mode extension in LoadHcb.
        for low, high in ((0x424090, 0x438DEC), (0x439080, 0x442700)):
            region = slice(low - 0x400C00, high - 0x400C00)
            require(len(test[region]) == high - low and test[region] == src[region],
                    "renderer machine code changed")
        files = {f.relative_to(player).as_posix(): sha256(f.read_bytes()).hexdigest()
                 for f in sorted(player.rglob("*")) if f.is_file()}
        data = dict(profile=p["id"], height=height, alpha=alpha, fit=fit, overlay=overlay,
                    compose=compose, history=history, mask=mask, files=files,
                    target=target if compose else height, repair=info["repair"], source_4k=source_4k,
                    source_qhd=source_qhd, align=info.get("align", False), depth=depth)
        (player / "test.json").write_text(json.dumps(data, indent=2), encoding="ascii")
        print("Prepared", p["id"], height, "fit" if fit else "window", flush=True)


def metric(line):
    return {key: value for key, value in re.findall(r"([\w-]+)=([\w-]+)", line)}


def check_files(folder):
    config = json.loads((folder / "test.json").read_text("ascii"))
    for name, digest in config["files"].items():
        path = (folder / name).resolve()
        require(path.is_relative_to(folder) and sha256(path.read_bytes()).hexdigest() == digest,
                "changed live fixture")
    return config


def run_fresh(folder):
    """Called only on directories freshly produced by prepare in the same invocation."""
    config = check_files(folder)
    require({"FvpPlay.exe", "Studio.hcb", "FvHD.dll", "FvHD.ini", "art/check"} <= set(config["files"]),
            "incomplete player")
    require(not (folder / "render.log").exists(), "run output already exists")
    info = subprocess.STARTUPINFO()
    info.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    info.wShowWindow = subprocess.SW_HIDE
    subprocess.run([folder / "FvpPlay.exe"], cwd=folder, startupinfo=info, check=True, timeout=30)


def results(folder):
    config = check_files(folder)
    lines = (folder / "render.log").read_text(encoding="ascii", errors="replace").splitlines()
    header = metric(lines[0])
    height = config["height"]
    canvas = (height * 16 // 9, height)
    dims = lambda size: "%dx%d" % size
    target = config.get("target", 2160) if config["compose"] else height
    scene = (target * 16 // 9, target)
    image = (3840, 2160) if config.get("source_4k") else (2560, 1440) if config.get("source_qhd") else canvas
    align = config.get("align", False)
    mask, history = config.get("mask", False), config.get("history", False)
    repair = config.get("repair", False)
    composed_mask = mask and config["compose"]
    transfer = [metric(line) for line in lines if line.startswith("Transfer ")]
    if mask:
        require([r["op"] for r in transfer] == ["read", "upload"] and
                all(r["hr"] == "00000000" for r in transfer), "mask transfer")
        require(transfer[0]["dst"] == transfer[1]["src"] and
                transfer[0]["src"] == transfer[1]["dst"], "mask surface dimensions")
    fixes = [metric(line) for line in lines if line.startswith("MaskFix ")]
    require(len(fixes) == int(repair and composed_mask), "unexpected fix activation")
    if fixes:
        require(fixes[0]["hr"] == "00000000" and fixes[0]["area"] == dims(scene), "mask repair failed")
    references = [metric(line) for line in lines if line.startswith("MaskReference ")]
    if composed_mask:
        require(len(references) == 1 and int(references[0]["total"]) == scene[0] * scene[1],
                "missing full-colour reference")
        if repair:
            require(references[0]["exact"] == references[0]["total"], "repair lost pixels")
    require(header["logic"] == dims(canvas) and header["scene"] == dims(scene), "logic or scene")
    require(not any("error" in line or "unsupported" in line for line in lines), "renderer error")
    records = []
    for n in (2, 15):
        start = next(i for i, line in enumerate(lines) if line.startswith(f"Frame {n} "))
        prior = max(i for i, line in enumerate(lines[:start]) if line.startswith("Frame "))
        calls = lines[prior+1:start]
        frame = metric(lines[start])
        require(frame["display"] == metric(next(s for s in lines if s.startswith("Frame 2 ")))["display"],
                "display changed")
        width, h = map(int, frame["buffer"].split("x"))
        expected = canvas
        if config["fit"]:
            mw, mh = map(int, frame["display"].split("x"))
            expected = min(mw, mh * 16 // 9), min(mh, mw * 9 // 16)
        require((width, h) == expected and frame["client"] == dims(expected), "back buffer")
        observations = [metric(line) for line in lines if line.startswith(f"Pixels frame={n} ")]
        require(len(observations) == 2 and
                [m["phase"] for m in observations] == ["back", "history-source"], "missing readbacks")
        require(f"Presented frame={n} hr=00000000" in lines, "Present did not return S_OK")
        back, src = observations
        one_to_one = config["compose"] and expected == scene
        aligned = [metric(line) for line in lines if line.startswith(f"PixelAlign frame={n} ")]
        require(len(aligned) == int(align and one_to_one), "unexpected final-quad adjustment")
        if aligned:
            require(aligned[0]["area"] == dims(scene), "wrong final-quad size")
        require(back["surface"] == back["area"] == frame["buffer"] and src["area"] == dims(scene),
                "readback dimensions")
        for item, size in ((src, scene), (back, expected)):
            count = size[0] * size[1]
            uncorrected = one_to_one and not align and item is back
            if size == image and size == scene and not uncorrected and not (n == 15 and composed_mask):
                require(int(item["exact"]) == int(item["stripes"]) == count and
                        item["edges"] == item["seams"] == "0", "native pixel mismatch")
            elif not (n == 15 and mask):
                require(int(item["stripes"]) < count // 2, "scale control did not lose stripes")
        draws = int(frame["draws"])
        tiles = ((image[0] + 255) // 256) * ((image[1] + 255) // 256)
        if config.get("overlay"):
            tiles += 7
        if n == 15 and (mask or history):
            tiles = 1
            require(any(line.startswith("Draw RT=" + src["surface"] + " vp=" + dims(scene) + " ") and
                        "src=%.2fx%.2f" % scene in line for line in calls), "expected full scene quad")
        direct = expected == canvas
        require(draws == tiles + (0 if direct else 1), "unexpected draw count")
        if direct:
            require(f"Copy {dims(expected)} [0,0 {width},{h}]" in calls, "missing output copy")
            require(any(line.startswith("Copy ") and
                        line.endswith(f" [0,0 {scene[0]},{scene[1]}]") for line in calls),
                    "missing source rectangle")
        else:
            require(any(line.startswith("Draw RT=" + dims(expected) + " ") and
                        "src=%.2fx%.2f" % scene in line for line in calls), "missing final quad")
        records.append(dict(frame=n, draws=draws, output=[width, h], scene_exact=int(src["exact"]),
                            scene_rgb32=src.get("rgb32"), back_rgb32=back.get("rgb32"),
                            back_exact=int(back["exact"]), back_stripes=int(back["stripes"]),
                            edges=int(back["edges"]), seams=int(back["seams"])))
        if n == 15 and composed_mask:
            records[-1].update(reference_exact=int(references[0]["exact"]),
                               scene_quadrants=[int(src[f"q{k}"]) for k in range(4)],
                               back_quadrants=[int(back[f"q{k}"]) for k in range(4)])
    return dict(profile=config["profile"], canvas=list(canvas), scene=list(scene), image=list(image),
                alpha=config["alpha"], fit=config["fit"], overlay=config.get("overlay", False),
                history=history, mask=mask, repair=repair, align=align, depth=config.get("depth", False),
                display=list(map(int, frame["display"].split("x"))), texture=list(map(int, src["surface"].split("x"))),
                frames=records)


def absolute(s):
    return Path(s).resolve()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="task", required=True)
    make = sub.add_parser("build")
    for name in ("studio", "zig", "dest"):
        make.add_argument(name, type=absolute)
    make.add_argument("--repair-mask", action="store_true", help="experimental scaled mask adapter")
    make.add_argument("--align-present", action="store_true", help="align 1:1 output pixel centres")
    make.add_argument("--adapter-only", action="store_true", help="omit synthetic-card readback code")
    stage = sub.add_parser("prepare")
    for name in ("cli", "observer", "dest"):
        stage.add_argument(name, type=absolute)
    stage.add_argument("games", type=absolute, nargs="+")
    stage.add_argument("--height", type=int, choices=[1080, 1440, 2160], default=2160)
    stage.add_argument("--alpha", action="store_true")
    image = stage.add_mutually_exclusive_group()
    image.add_argument("--source-4k", action="store_true")
    image.add_argument("--source-qhd", action="store_true")
    stage.add_argument("--depth", action="store_true")
    group = stage.add_mutually_exclusive_group()
    for option in ("--overlay", "--history", "--mask"):
        group.add_argument(option, action="store_true")
    stage.add_argument("--fit", action="store_true", help="borderless WindowMode(1)")
    stage.add_argument("--run", action="store_true", help="run and verify these fresh test copies on Windows")
    stage.add_argument("--compose", action="store_true", help="use 1080p card with 4K composition")
    stage.add_argument("--target", type=int, choices=[1440, 2160], default=2160)
    verify = sub.add_parser("verify")
    verify.add_argument("dest", type=absolute)
    a = parser.parse_args()
    if a.task == "build":
        build(a.studio, a.zig, a.dest, a.repair_mask, a.align_present, a.adapter_only)
    elif a.task == "prepare":
        prepare(a.cli, a.observer, a.dest, a.games, a.height, a.alpha, a.fit, a.compose, a.overlay,
                a.history, a.mask, a.target, a.source_4k, a.source_qhd, a.depth)
        if not a.run:
            return
    if a.task in ("prepare", "verify"):
        players = sorted((a.dest / "live").glob("*/test.json"))
        require(players, "no live fixtures")
        for marker in players:
            if a.task == "prepare":
                run_fresh(marker.parent)
            print(json.dumps(results(marker.parent), separators=(",", ":")))


if __name__ == "__main__":
    main()
