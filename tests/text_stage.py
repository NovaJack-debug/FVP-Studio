"""Standalone 1080p and UHD checks. This file works without GDI or an EXE sample."""
import json
from collections import Counter
from functools import lru_cache
from fixtures import FONT_TICKS, font_stage, sample, require
from support import digest, trace

FAMILY = "MS PGothic"
OPTS = dict(frames=[sample(t) for t in FONT_TICKS], schedule=True)
W, H = 241, 87
UHD = 3840*2160


def predictions(model, family=FAMILY):
    full = trace(model, font_stage(), font=family, text_pixels=True, hd_text=True, **OPTS)
    standard = trace(model, font_stage(), font=family, text_pixels=True, **OPTS)
    require(len(full) == len(standard) == 96, "incomplete text schedule")
    for a, b in zip(full, standard):
        if "text" in a:
            a = dict(a, text={k: v for k, v in a["text"].items() if k != "layers"})
        require(a == b, "HD sampling affected script state or logical pixels")
    return full


def snapshots(rows):
    return [r for r in rows if "text" in r]


def frames(rows):
    return [r for r in snapshots(rows) if "ticks" in r]


@lru_cache(maxsize=8192)
def over_black(p):
    return tuple(((p >> s & 255)*(p >> 24)+127)//255 for s in (0, 8, 16))


def sparse(pixels, scale=1, repeat=1):
    # Absolute screen positions for non-black pixels. The layer touches
    # the bottom and right boundaries of the canvas.
    out = {}
    for i, p in enumerate(pixels):
        if p and any(rgb := over_black(p)):
            y, x = divmod(i, W*scale)
            at = ((993*scale+y)*1920*scale*repeat+1679*scale+x)*repeat
            for v in range(repeat):
                for u in range(repeat):
                    out[at+v*1920*scale*repeat+u] = rgb
    return out


@lru_cache(maxsize=1024)
def skip_black(n):
    return pow(16777619, 3*n, 2**32)


def rgb32(image, count):
    # Same byte order as card.h. Skip blank spans in one operation.
    acc, pos = 2166136261, 0
    for i, bgr in sorted(image.items()):
        require(pos <= i < count, "pixel outside target")
        acc = acc * skip_black(i-pos) & 0xffffffff
        for channel in bgr:
            acc = (acc ^ channel)*16777619 & 0xffffffff
        pos = i+1
    return acc * skip_black(count-pos) & 0xffffffff


def compare_rgb(a, b):
    return sum(a.get(k) != b.get(k) for k in a.keys() | b.keys())


def summarize(rows):
    out, uploads = [], []
    for r in snapshots(rows):
        s = r["text"]
        plane, = s["layers"]
        low, high = plane["base"], plane["sharp"]
        require(plane["slot"] == 1 and plane["size"] == [2*W, 2*H] and
                len(low) == W*H and len(high) == 4*W*H, "invalid text plane")
        uploads.extend(rect[1:] for rect in s["uploads"])
        if "ticks" not in r:
            continue
        base, dup, sharp = sparse(low), sparse(low, repeat=2), sparse(high, scale=2)
        out.append(dict(frame=r["frame"], ticks=r["ticks"], uploads=uploads, visible=plane["visible"],
                        detail=plane["detail"], different=plane["different"],
                        base_rgb32=rgb32(base, UHD//4), duplicate_rgb32=rgb32(dup, UHD),
                        sharp_rgb32=rgb32(sharp, UHD), duplicate_delta=compare_rgb(dup, sharp)))
        uploads = []
    require([p["ticks"] for p in out] == list(FONT_TICKS) and not uploads, "wrong schedule")
    return dict(digest=digest(rows), timeline=out)


def check_history(rows, calls):
    require(len(snapshots(rows)) == len(calls) == 11, "text snapshots")
    require(calls[0] == [["texture",256,128,21,1],["clear",128,131072],["clear",128,131072]],
            "allocation and initialization")
    flattened = []
    for r, batch in zip(snapshots(rows), calls):
        uploads = r["text"]["uploads"]
        requested = [c[1:] for c in batch if c[0] == "request"]
        require([[1, *c] for c in requested] == uploads, "wrong update requests")
        for j, c in enumerate(batch):
            if c[0] == "request":
                _, x, y, w, h = c
                n = max(0, min(W, x+w)-max(0, x))
                m = max(0, min(H, y+h)-max(0, y))
                require(n*m and batch[j+1] == ["copy", m, n*m*4], "unexpected row copy")
        flattened.extend(batch)
    counts = Counter(c[0] for c in flattened)
    require(counts["copy"] == counts["request"] == 7 and counts["clear"] == 4, "update count")
    return dict(steps=len(rows)-len(frames(rows)), frames=len(frames(rows)), snapshots=len(calls),
                surface_pixels=W*H*len(calls), copies=counts["copy"], clears=counts["clear"],
                copied_bytes=sum(c[2] for c in flattened if c[0] == "copy"))


def verify_plans(model, rows, family=None):
    """Exercise the CLI with the same script, including actual HD layer geometry."""
    from tempfile import TemporaryDirectory
    from pathlib import Path
    from fixtures import frame_text
    from support import run
    with TemporaryDirectory(prefix="fvp-text-") as tmp:
        path = Path(tmp)/"stage.hcb"
        path.write_bytes(font_stage())
        args = ["sequence",path,"3840x2160"]
        selected = ["font="+family] if family else []
        stream = frame_text(OPTS["frames"]).encode("ascii")
        raw = run(model, [*args, "fit-2x", *selected], stdin=stream)
        aligned = run(model, [*args, "align-2x", *selected], stdin=stream)
    require(len(raw) == len(aligned) == len(FONT_TICKS), "2x frame count")
    for i, (before, after, row) in enumerate(zip(raw, aligned, frames(rows))):
        plane, = row["text"]["layers"]
        require(after["views"][:2] == [[3840,2160]]*2 and after["output"] == [3840,2160,0,0],
                "unexpected 2x dimensions")
        require(after["hd_layers"] == [[1,9,482,174,plane["visible"],plane["detail"],plane["different"]]],
                "command and text layer mismatch")
        if i == 0:
            alloc = {c[1]:c[2:] for c in before["calls"] if c[0] == "alloc"}
            require(alloc[1] == [4096,4096,0,2] and alloc[9] == [512,256,0,1] and
                    all(alloc[q] == [4096,4096,1,0] for q in (6,7,8)), "wrong 2x texture backing")
        draws = [op for op in before["calls"] if op[0] == "draw"]
        layer, last = draws
        require(layer[1][:2] == [3357.5,1985.5] and layer[4][:2] == [3839.5,2159.5] and
                layer[4][-2:] == [241/256,87/128] and last[4][-2:] == [3840/4096,2160/4096],
                "incorrect HD geometry")
        require(last[1][:2] == [-.5,-.5] and last[4][:2] == [3840,2160], "legacy output quad")
        # Only the outer edges of the last pass may change.
        for j, vertex in enumerate(last[1:]):
            if j & 1:
                vertex[0] -= .5
            if j & 2:
                vertex[1] -= .5
        require(before == after, "alignment affected other commands")
    return dict(records=sum(len(p["calls"]) for p in aligned), aligned_digest=digest(aligned))


def check_gpu(timeline, logs):
    """Validate each readback and both 4K presentation paths against CPU data."""
    cases = ("linear", "duplicate", "sharp", "legacy", "aligned")
    require(len(logs) == len(timeline)*len(cases) == 40, "expected 40 GPU frames")
    measured = [{} for _ in timeline]
    for k, row in enumerate(logs):
        key, i = cases[k//8], k%8
        frame = timeline[i]
        linear = key == "linear"
        size = [1920,1080] if linear else [3840,2160]
        passes = 1 if key in ("sharp", "duplicate") else 2
        require((row["case"], row["frame"]) == (key, i+1) and row["scene"] == size and
                row["back"] == [3840,2160] and row["layer"] == ([W,H] if linear else [2*W,2*H]) and
                row["draws"] == passes, "GPU binding or order")
        require(all(row[q] == frame[q] for q in ("visible","detail")), "wrong layer")
        plane = "base" if linear else "duplicate" if key == "duplicate" else "sharp"
        expected = frame[plane+"_rgb32"]
        require(row["scene_exact"] == size[0]*size[1] and row["scene_rgb32"] == expected, "GPU scene")
        delta = UHD-row["sharp_exact"]
        if key in ("linear","legacy"):
            require(row["back_exact"] == row["sharp_exact"] and 0 <= delta < UHD and
                    bool(delta) == bool(frame["detail"]), key+" comparison")
            require((row["back_rgb32"] != frame["sharp_rgb32"]) == bool(delta), key+" control")
            measured[i][key+"_rgb32"] = row["back_rgb32"]
            measured[i][key+"_delta"] = delta
        else:
            require(row["back_exact"] == UHD and row["back_rgb32"] == expected and
                    delta == (frame["duplicate_delta"] if key == "duplicate" else 0),
                    "4K CPU/GPU comparison")
            measured[i][key+"_exact"] = row["back_exact"]
    require(measured[3] == measured[4] and measured[6] == measured[7], "unexpected repaint/hold change")
    return measured


def hardware(timeline, paths):
    captures = [[json.loads(s) for s in path.read_text(encoding="utf-8-sig").splitlines()] for path in paths]
    require(len(captures) == 2 and captures[0] == captures[1], "need matching x86 and x64 captures")
    return check_gpu(timeline, captures[0])


PATCH = (3394, 2002, 48, 20)


def expected_patch(layer, high):
    rgb = sparse(layer["sharp"], scale=2) if high else sparse(layer["base"], repeat=2)
    x, y, w, h = PATCH
    return "".join(bytes(rgb.get((y+j)*3840+x+i, (0,0,0))[::-1]).hex() for j in range(h) for i in range(w))


def verify_patch(layer, data):
    require(data["rect"] == list(PATCH) and data["frame"] == 4, "unexpected patch dimensions")
    for k in ("duplicate","sharp","aligned","linear","legacy"):
        buf = data[k]
        require(len(buf) == PATCH[2]*PATCH[3]*6 and bytes.fromhex(buf).hex() == buf, "invalid RGB patch")
    require(data["sharp"] == data["aligned"] == expected_patch(layer, True) and
            data["duplicate"] == expected_patch(layer, False), "GPU patch differs from CPU")
    require(len({data[k] for k in ("duplicate","sharp","linear","legacy")}) == 4,
            "unconvincing negative control")


def capture_patch(paths, rows):
    logs = [json.loads(s) for s in paths[0].read_text(encoding="utf-8-sig").splitlines()]
    require(all(("patch" in r) == (r["frame"] == 4) for r in logs), "unexpected patch sample")
    data = dict(rect=list(PATCH), frame=4, **{r["case"]: r["patch"] for r in logs if r["frame"] == 4})
    verify_patch(frames(rows)[3]["text"]["layers"][0], data)
    # The aligned readback is identical. Store its verification result, not a second copy.
    data["aligned_same"] = data.pop("aligned") == data["sharp"]
    return data
