"""Compare byte boundaries, external names, suspended characters and replayed text."""
from fixtures import MOUNTS, require
from font_cases import base
from support import run, trace, digest

PAGES = (932, 936, 949, 950, 1361, 1252, 65001)
PAIRS = bytes.fromhex("8140 9f41 a042 a143 d444 d845 df46 e047 fa48 fc49 fd4a fe4b")
KEY = bytes.fromhex("a141 fd42")


def script():
    f = base(176, 62).call("TextSize", 1, 12, 8)
    f.call("TextSuspendChr", 1, "X"*len(PAIRS))
    f.call("TextFunction", 1, 1, 2, 0).call("GaijiLoad", "KEY!", 12, "art/c")
    f.call("TextPrint", 1, "X"*len(PAIRS))
    f.call("TextRepaint").call("TextClear", 1)
    f.call("TextPrint", 1, "Y<KEY!>[KEY!|Z]").call("TextRepaint")
    return f.emit("ret").finish().replace(b"X"*len(PAIRS), PAIRS).replace(b"KEY!", KEY)


def predictions(model):
    data = script()
    return {page: (run(model, ["codepage", page])[0],
                   trace(model, data, mounts=MOUNTS["gaiji"], codepage=page, text_pixels=True))
            for page in PAGES}


def ranges(bits):
    found = []
    for n, bit in enumerate(bits):
        if bit:
            if not found or found[-1][-1] != n-1:
                found.append([n, n])
            else:
                found[-1][-1] = n
    return found


def summary(results):
    output = {}
    for cp, (data, rows) in results.items():
        texts = [r["text"] for r in rows if "text" in r]
        first, replay, second, second_replay = [t["packed"][0][1] for t in texts]
        require(first == replay and second == second_replay, "repaint changed the packed stream")
        require(all(any(t["surfaces"][0][3]) for t in texts), "empty surface")
        chars = [r["effect"] for r in rows if r.get("native") == "TextSuspendChr"]
        require(chars == [[len(first)-2, sum(i*c for i, c in enumerate(first[1:-1], 1))]],
                "suspended characters differ from text")
        output[str(cp)] = dict(effective=data["effective"], ranges=ranges(data["lead"]),
                               lead_count=sum(data["lead"]), steps=len(rows), snapshots=len(texts),
                               pixels=sum(len(t["surfaces"][0][3]) for t in texts),
                               words=first[1:-1], external=second[1:-1], sha256=digest(rows))
    return output
