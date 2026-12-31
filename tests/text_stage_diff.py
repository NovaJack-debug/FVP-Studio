"""Check unmodified x86 text uploads, the separate HD filter and optional GPU logs."""
import argparse
from itertools import zip_longest
from pathlib import Path
from struct import pack

from text_stage import (FAMILY, OPTS, predictions, summarize, check_history, hardware, font_stage, verify_plans, capture_patch)
from support import DEFAULT_MODEL
from layout import DB, json_text, read_json, require, select_games
from win_source import WinSource
from native_trace import native_trace
from text_texture_oracle import TextTexture


def clips(tex):
    r, w, h = tex.r, tex.w, tex.h
    g = tex.t+4
    source = r.word(tex.t+0x520)
    values = [0xFF000000 | i+1 for i in range(w*h)]
    raw = pack(f"<{len(values)}I", *values)
    r.cpu.mem_write(source, raw)
    require(not tex.calls and not tex.locked, "unfinished text frame")
    results = []
    for x, y, dx, dy in ((-3,-2,5,4), (240,86,5,5), (240,-1,0,3), (241,0,1,1),
                         (0,87,7,7), (0,0,241,87), (-10,1,10,4), (0,0,6,-1),
                         (14,26,27,33), (-10,-9,280,103), (2,-33,4,35), (12,80,2,8)):
        r.controls.invoke(0x424090, g)
        require(tex.calls == [["clear",tex.rows,tex.rows*tex.cols*4]] and not any(tex.pixels()),
                "entire allocation must be cleared")
        tex.calls.clear()
        r.controls.invoke(0x4243D0, g, x & 0xffffffff, y & 0xffffffff, source, dx & 0xffffffff, dy & 0xffffffff)
        wanted = [v if x <= i%w < x+dx and y <= i//w < y+dy else 0 for i,v in enumerate(values)]
        count = sum(bool(v) for v in wanted)
        copies = [["copy", min(y+dy,h)-max(0,y), count*4]] if count else []
        require(tex.calls == [["request",x,y,dx,dy], *copies] and tex.pixels() == wanted,
                f"clipping mismatch at {x},{y},{dx},{dy}")
        results.append(dict(rect=[x,y,dx,dy], pixels=count, lines=copies[0][1] if copies else 0))
        tex.calls.clear()
    require(bytes(r.cpu.mem_read(source,len(raw))) == raw, "source was changed by upload")
    return results


def compare(image, rows, family):
    holder = []

    def startup(r):
        if family:
            r.text.source.provider = WinSource(family)
        r.text.detail = True
        r.text.texture = TextTexture(r)
        holder.append(r.text.texture)

    native = native_trace(image, font_stage(), startup=startup, **OPTS)
    for k, (a, b) in enumerate(zip_longest(native, rows), 1):
        if a != b:
            keys = [key for key in set(a or {}) | set(b or {}) if (a or {}).get(key) != (b or {}).get(key)]
            raise ValueError(f"{family} record {k} differs in {keys}")
    tex, = holder
    checks = check_history(rows, tex.history)
    checks.update(glyphs=tex.glyphs, ruby=tex.ruby)
    return dict(per_image=checks, calls=tex.history, clip_cases=clips(tex))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, default=DEFAULT_MODEL)
    parser.add_argument("--also-model", type=Path)
    parser.add_argument("--gpu", type=Path, nargs=2, metavar=("X86", "X64"))
    parser.add_argument("--fixture-gpu", type=Path, nargs=2, metavar=("X86", "X64"))
    parser.add_argument("--strict", action="store_true")
    parser.add_argument("--write", action="store_true")
    parser.add_argument("folders", nargs="+")
    args = parser.parse_args()
    if args.write:
        require(args.also_model and args.gpu and args.fixture_gpu, "need both models and both GPU pairs")
    profiles = []
    cases = [("gdi", FAMILY, args.gpu), ("fixture", None, args.fixture_gpu)]
    results, inputs = {}, {}
    for name, family, logs in cases:
        rows = inputs[name] = predictions(args.model.resolve(), family)
        if args.also_model:
            require(rows == predictions(args.also_model.resolve(), family), "different CPU builds")
        data = results[name] = dict(family=family, **summarize(rows))
        data["plans"] = verify_plans(args.model.resolve(), rows, family)
        if args.also_model:
            require(data["plans"] == verify_plans(args.also_model.resolve(), rows, family), "different HD commands")
        if logs:
            data["gpu"] = hardware(data["timeline"], logs)
            if not family:
                data["patch"] = capture_patch(logs, rows)
    for p, image, _ in select_games(args.folders, all_seven=args.write):
        for name, family, _ in cases:
            data = compare(image, inputs[name], family)
            if profiles:
                require(all(results[name][k] == v for k,v in data.items()), "different native behavior")
            else:
                results[name].update(data)
            n = data["per_image"]
            print(f"{p['id']:10} {name:7} {n['steps']} steps, {n['frames']} frames, {n['snapshots']} snapshots, "
                  f"{n['copies']} copies, {n['copied_bytes']} bytes, {len(data['clip_cases'])} clips", flush=True)
        profiles.append(p["id"])
    if args.strict:
        db = read_json("textures")
        require(set(profiles) <= set(db["verified_profiles"]) and
                all(db[name][k] == v for name, case in results.items() for k,v in case.items()),
                "captured results differ")
    if args.write:
        results.update(verified_profiles=profiles)
        (DB/"textures.json").write_text(json_text(results), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
