"""Original text and packed CP932 words for font and layout comparisons."""
from fixtures import Fixture, frame_text, require
from support import run, trace, digest

FAMILIES = ("MS Gothic", "MS PGothic", "SimSun", "Microsoft YaHei", "Yu Gothic")
PROBES = (
    (ord("I"), 24, 0, 0), (ord("W"), 24, 0, 0), (ord("i"), 24, 0, 0),
    (ord("W"), 24, 2, 4), (ord("I"), 24, 2, 4), (ord("j"), 24, 2, 4),
    (ord(" "), 24, 0, 0), (0x8140, 24, 0, 0), (ord("g"), 13, 0, 3),
    (0x82A0, 24, 2, 4), (0x93FA, 40, 3, 4), (0x837D, 64, 4, 6),
    (0x8C8E, 12, 1, 0), (0x82A2, 8, 0, 0), (ord("y"), 17, 3, 2),
    (ord("Q"), 32, 0, 8), (ord("0"), 24, 5, 0), (0x89D4, 36, 6, 6),
)


def base(width, height):
    f = Fixture().label("main").emit("init", 0, 0)
    f.call("ColorSet", 1, 238, 244, 252, 255).call("ColorSet", 2, 40, 130, 203, 215)
    f.call("ColorSet", 3, 72, 59, 91, 98).call("TextBuff", 1, width, height)
    return f.call("TextColor", 1, 1, 2, 3).call("TextSize", 1, 24, 10)


def mixed():
    f = base(126, 144)
    f.call("TextFormat", 1, 1, 2, 4, 3, 1, 2).call("TextFunction", 1, 0, 2, 0)
    f.call("TextOutSize", 1, 2, 1).call("TextShadowDist", 1, 2)
    f.call("TextPrint", 1, "W Ii[ab|XY]@@G##").call("TextRepaint")
    return f.emit("ret").finish().replace(b"@@", "あ".encode("cp932")).replace(b"##", "日".encode("cp932"))


def wrapping():
    f = base(54, 160)
    f.call("TextFormat", 1, 0, 2, 3, 1, 1, 0).call("TextSuspendChr", 1, "!")
    f.call("TextPrint", 1, "IIIIIII!").call("TextClear", 1)
    f.call("TextPrint", 1, "WWWWiiii!").call("TextRepaint")
    return f.emit("ret").finish()


def clipped():
    f = base(124, 68)
    f.call("TextPos", 1, -3, 2).call("TextOutSize", 1, 3, 1)
    f.call("TextShadowDist", 1, 4).call("TextPrint", 1, "j,g.")
    f.call("TextSize", 1, 18, 10).call("TextPrint", 1, "##..")
    return f.emit("ret").finish().replace(b"##", "月".encode("cp932"))


def programs():
    return {f.__name__: f() for f in (mixed, wrapping, clipped)}


def predictions(model, family):
    rows = run(model, ["font", family, "--detail"], stdin=frame_text(PROBES).encode())
    require(len(rows) == len(PROBES), "incomplete GDI measurements")
    scripts = {name: trace(model, script, font=family, text_pixels=True)
               for name, script in programs().items()}
    return rows, scripts


def summary(family, rows, scripts):
    names = {(r["face"], r["charset"]) for r in rows}
    require(len(names) == 1, "font selection changed within a family")
    selected, charset = names.pop()
    samples = []
    for (_, size, edge, shadow), r in zip(PROBES, rows):
        require(len(r["pixels"]) == r["size"][0]*size and len(r["mask"]) == 384*272, "GDI geometry")
        samples.append(dict(word=r["word"], style=[size, edge, shadow], request=r["request"],
                            geometry=r["geometry"], width=r["size"][0], measure=r["measure"],
                            classes=r["classes"], digest=digest(r)))
    runs = []
    for key, trace_rows in scripts.items():
        surfaces = [r["text"] for r in trace_rows if "text" in r]
        states = [[*s["slots"][0][1:3], len(s["uploads"])] for s in surfaces]
        counts = [len(buf[-1]) for s in surfaces for buf in s["surfaces"]]
        runs.append(dict(case=key, steps=len(trace_rows), snapshots=len(surfaces),
                         pixels=sum(counts), states=states, digest=digest(trace_rows)))
    return dict(requested=family, actual=selected, charset=charset, samples=samples, scripts=runs)


def totals(families):
    samples = [r for f in families for r in f["samples"]]
    scripts = [r for f in families for r in f["scripts"]]
    return dict(glyphs=len(samples), mask_bytes=sum(sum(r["classes"]) for r in samples),
                glyph_pixels=sum(r["width"]*r["style"][0] for r in samples),
                scripts=len(scripts), steps=sum(r["steps"] for r in scripts),
                snapshots=sum(r["snapshots"] for r in scripts), surface_pixels=sum(r["pixels"] for r in scripts))
