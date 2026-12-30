"""Independent sequences of device responses. No changes to host display modes."""
from support import run, digest
from layout import require

UHD = (3840, 2160)
PANEL = (2560, 1600)
CASES = {
    "lost": (UHD, PANEL, [
        ("ok", "keep", "ok", 3), ("lost", "fit", "ok", 3), ("lost", "fit", "ok", 3),
        ("recover", "keep", "ok", 3), ("ok", "keep", "ok", 0)]),
    "retry": (UHD, PANEL, [
        ("ok", "fit", "invalid", 4), ("lost", "keep", "ok", 4),
        ("recover", "keep", "lost", 4), ("recover", "keep", "ok", 4),
        ("ok", "exclusive", "ok", 5), ("ok", "window", "ok", 5)]),
    "exclusive": (UHD, UHD, [
        ("ok", "exclusive", "ok", 5), ("ok", "exclusive", "ok", 5),
        ("recover", "keep", "ok", 1), ("ok", "fit", "ok", 2), ("ok", "window", "ok", 3)]),
    "forced": ((1920, 1080), PANEL, [
        ("recover", "fit", "ok", 4), ("recover", "keep", "invalid", 2),
        ("recover", "window", "ok", 2), ("invalid", "keep", "ok", 2)]),
    "driver_test": (UHD, PANEL, [("driver", "keep", "ok", 3)]),
    "driver_reset": (UHD, PANEL, [("recover", "keep", "driver", 4)]),
    "allocation": (UHD, PANEL, [("ok", "fit", "memory", 5)]),
}


def device_results(model):
    report = {}
    for name, (canvas, monitor, steps) in CASES.items():
        text = "".join("%s %s %s %d\n" % step for step in steps)
        rows = run(model, ["device", "%dx%d" % canvas, "%dx%d" % monitor], stdin=text.encode("ascii"))
        require(len(rows) == len(steps), "device response count")
        report[name] = rows
    return report


def device_summary(results):
    return {name: dict(samples=len(rows), events=sum(len(r["calls"]) for r in rows),
                       signature=digest(rows)) for name, rows in results.items()}
