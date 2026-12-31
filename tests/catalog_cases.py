"""Reproducible font callback inputs and short scripts without installed-font dependencies."""
from fixtures import require
from font_cases import base
from support import run, trace, digest

JP = "日本語".encode("cp932")
BUILTIN = [name.encode("cp932") for name in ("ＭＳ ゴシック", "ＭＳ 明朝", "ＭＳ Ｐゴシック", "ＭＳ Ｐ明朝")]


def font(name):
    return name, JP, 4, 128


def tables():
    filtered = [
        (b"NotTT", JP, 2, 128), (b"@Vertical", JP, 4, 128),
        (b"English", b"Japanese", 4, 128), (b"Suffix", JP+b" ", 4, 128),
        (b"Prefix", JP[:-1], 4, 128), (b"Empty", b"", 4, 128),
        (b"Localized", "日语".encode("gbk"), 4, 128), (b"Latin", b"Western", 4, 0),
    ]
    return {
        "empty": [],
        "filtered": filtered,
        "mixed": [*filtered[:4], font(b"MS Gothic"), *filtered[4:],
                  (b"MS PGothic", JP, 6, 134), font(b"MS Gothic"), font(b"ms gothic"),
                  (b"A@B", JP, 5, 1), font(b"X"*31)],
        "aliases": [font(b"Test"), font(BUILTIN[2]), font(BUILTIN[0]),
                    font(BUILTIN[3]), font(BUILTIN[0]), font(BUILTIN[1])],
        "wide": [font(f"S{i:03}".encode()) for i in range(257)],
        "limits": [font(b""), font(b"@"), (b"Test", JP, 0x1004, 255), font(b"t"*31)],
    }


def encoded(records):
    return "".join(f"{kind} {cs} {face.hex() or '-'} {script.hex() or '-'}\n"
                   for face, script, kind, cs in records).encode("ascii")


def start():
    f = base(132, 102).call("TextFunction", 1, 0, 2, 0)
    return f.call("TextFontCount").call("TextFontName", 0).call("TextFontGet")


def empty():
    f = start().call("TextFontSet", -3).call("TextFontGet")
    f.call("TextFont", 1, -1, -2).call("TextPrint", 1, "[j|T]")
    f.call("TextFontSet", -4).call("TextRepaint")
    f.call("TextClear", 1).call("TextFont", 1, -5, -3).call("TextPrint", 1, "[I|W]")
    f.call("TextFontSet", 0).call("TextFontName", 1).call("TextFont", 1, 0, 1)
    return f.call("TextRepaint").emit("ret").finish()


def mixed():
    f = start().call("TextFontSet", 0).call("TextFont", 1, -1, 1)
    f.call("TextPrint", 1, "[W|iii]gI").call("TextFontSet", 1).call("TextRepaint")
    f.call("TextFont", 1, 0, -1).call("TextPrint", 1, "[i|WWW]")
    f.call("TextFontSet", 2).call("TextFontGet").call("TextRepaint")
    f.call("TextFontSet", 3).call("TextFontGet").call("TextFontName", 5)
    f.call("TextBuff", 2, 140, 58).call("TextColor", 2, 1, 2, 3)
    f.call("TextFont", 2, 1, 0).call("TextFunction", 2, 0, 1, 0)
    f.call("TextPrint", 2, "[I|gj]W")
    return f.call("TextRepaint").emit("ret").finish()


def aliases():
    f = start().call("TextFont", 1, -1, -4)
    f.call("TextPrint", 1, "[ab|XY]")
    for n in (-5, -4, -3, -2, -1, 0, 1, 4, -6, 6):
        f.call("TextFontName", n).call("TextFontSet", n).call("TextFontGet").call("TextRepaint")
    return f.emit("ret").finish()


def wide():
    f = start().call("TextFontSet", 5)
    for n in (127, 128, 250, 251, 252, 253, 254, 255, 256, 257):
        f.call("TextClear", 1).call("TextFont", 1, n, n).call("TextPrint", 1, "[a|T]")
    return f.emit("ret").finish()


def scripts():
    return {fn.__name__: fn() for fn in (empty, mixed, aliases, wide)}


def predictions(model, gdi=False):
    records = tables()
    outputs = {}
    for name, data in scripts().items():
        if gdi and name == "wide":
            continue  # the 257 synthetic names test narrowing only
        outputs[name] = trace(model, data, catalog=encoded(records[name]), gdi=gdi, text_pixels=True)
    return outputs


def lists(model, cs):
    return {name: run(model, ["font-list", cs], stdin=encoded(records))[0]
            for name, records in tables().items()}


def totals(results):
    texts = [row["text"] for steps in results.values() for row in steps if "text" in row]
    pixels = [p for t in texts for *_, p in t["surfaces"]]
    require(all(any(surface) for surface in pixels), "blank text surface")
    return dict(scripts=len(results), steps=sum(map(len, results.values())), snapshots=len(texts),
                selections=sum(len(t["faces"]) for t in texts), surfaces=len(pixels),
                pixels=sum(map(len, pixels)))


def summary(results):
    return dict(totals=totals(results), cases={
        name: dict(sha256=digest(rows), steps=len(rows),
                   faces=[r["text"]["faces"] for r in rows if "text" in r])
        for name, rows in results.items()})


def restart_program(select=None):
    f = base(164, 58)
    if select is not None:
        f.call("TextFontSet", select)
    f.call("TextFontCount").call("TextFontGet").call("TextFunction", 1, 0, 2, 0)
    return f.call("TextFont", 1, -1, -2).call("TextPrint", 1, "[W|iii]g").emit("ret").finish()


def restarts(model, gdi=False):
    from settings_cases import experiment, sample
    source = b""
    trials = {}
    for case, names, pick in (
        ("select", [b"MS Gothic", b"MS PGothic"], 1),
        ("reorder", [b"MS PGothic", b"MS Gothic"], None),
        ("fallback", [b"Other", BUILTIN[0]], None),
        ("empty", [], None),
    ):
        trial = experiment(model, restart_program(pick), [sample(17)], previous=source,
                           catalog=encoded(list(map(font, names))), gdi=gdi)
        if pick is not None:
            source = trial.closed
        trials[case] = names, trial
    return trials


def restart_summary(trials):
    from hashlib import sha256
    output = {}
    first = None
    for case, (_, t) in trials.items():
        snapshot, = [r["text"] for r in t.trace if r.get("native") == "TextPrint"]
        body, ruby = snapshot["faces"]
        pixels = snapshot["surfaces"][0][3]
        if first is None:
            first = pixels
        require(any(pixels) and pixels == first, "global request changed at repaint")
        require(t.closed.endswith(b"MS PGothic\0"), "request was replaced")
        output[case] = dict(start=t.boot["font"], body=body[2], ruby=ruby[2],
                            bytes=len(t.closed), sha256=sha256(t.closed).hexdigest(),
                            steps=sum("op" in row for row in t.trace))
    return output
