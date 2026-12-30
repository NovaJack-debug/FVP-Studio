"""Optional seven-build check, without running a game or requiring an installed driver."""
import argparse
from pathlib import Path
from itertools import zip_longest

from fixtures import header, require, read_json, FRAMES, CARDS, SCHEDULES
from support import (DEFAULT_MODEL, SCREENS, LIMITS, cases, digest, reference_stats, run, screen_args,
                     summary, trace)
from glyphs import glyph_cases, observe, predictions
from layout import BASE, DB, json_text, select_games
from native_trace import native_trace
from oracle import Reference


def check_reference(image, script, modes, screens):
    machine = Reference(image)
    require(machine.descriptors == image.registrations(), "static and x86 registrations differ")
    require(machine.handlers == tuple(x["handler_rva"] + BASE for x in image.dispatch()),
            "dispatch differs")
    for raw, w, h in modes:
        require(machine.mode(raw) == (w, h, w, h, 0, 0), f"mode {raw} differs")
    for (raw, available), predicted in zip(SCREENS, screens):
        require(machine.display(raw, available) == predicted, "display mode differs")
    for w, h in LIMITS:
        require(machine.buffer_allowed(w, h) == (max(w, h) <= 1024), "buffer guard differs")
    declarations = header(script).calls
    for calls in (declarations, declarations[::-1], [], [declarations[7]] * 2):
        require(machine.bind(calls) == [c["name"] for c in calls], "unexpected order")
    require(machine.bind([dict(name="DoesNotExist", arity=0)], "unknown") == [], "unknown name")
    require(machine.bind([dict(name="ColorSet", arity=2)], "arity") == [], "arity")
    return machine


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, default=DEFAULT_MODEL)
    parser.add_argument("--write", action="store_true", help="update verification.json after all seven pass")
    parser.add_argument("folders", nargs="+")
    args = parser.parse_args()
    model = args.model.resolve()
    games = list(select_games(args.folders, all_seven=args.write))
    modes = run(model, ["modes"])
    require([row[0] for row in modes] == list(range(256)), "mode coverage")
    screens = [run(model, ["display", n, *screen_args(available)])[0] for n, available in SCREENS]
    programs = list(cases())
    traces = {name: trace(model, data, available, frames=FRAMES.get(name), cards=CARDS.get(name),
                          schedule=name in SCHEDULES)
              for name, data, available in programs}
    report = summary(traces)
    glyphs = glyph_cases()
    output = predictions(model, glyphs)
    report.update(glyph_checks_per_image=len(glyphs), glyph_sha256=digest(output))
    reference_stats(model, args.folders)
    for profile, image, script in games:
        machine = check_reference(image, script, modes, screens)
        for i, (case, expected) in enumerate(zip(glyphs, output)):
            actual = observe(machine, case)
            require(actual == expected, f"{profile['id']} glyph {i} differs")
        for name, fixture, available in programs:
            expected = native_trace(image, fixture, available, frames=FRAMES.get(name),
                                    cards=CARDS.get(name), schedule=name in SCHEDULES)
            for i, (x86, cpp) in enumerate(zip_longest(expected, traces[name])):
                if x86 != cpp:
                    keys = sorted(k for k in set(x86 or {}) | set(cpp or {})
                                  if (x86 or {}).get(k) != (cpp or {}).get(k))
                    raise ValueError(f"{profile['id']} {name} step {i + 1} differs in {keys}")
        print(f"{profile['id']:10} {report['steps_per_image']:,} steps, "
              f"{len(modes)} modes, {len(screens)} display probes, {len(LIMITS)} buffer probes, "
              f"{len(glyphs)} glyph probes OK")
    report.update(modes_per_image=len(modes), displays_per_image=len(screens),
                  buffer_checks_per_image=len(LIMITS), binding_checks_per_image=6,
                  registrations_per_image=149, dispatch_entries_per_image=40)
    if args.write:
        report["verified_profiles"] = [p["id"] for p, _, _ in games]
        (DB / "verification.json").write_text(json_text(report), encoding="utf-8", newline="\n")
    else:
        stored = read_json("verification")
        require(all(stored[k] == v for k, v in report.items()), "verification.json is stale")
        require(all(p["id"] in stored["verified_profiles"] for p, _, _ in games), "unlisted image")
    print(f"{len(games) * report['steps_per_image']:,} matched steps across {len(games)} builds, "
          f"{len(report['opcode_steps'])} opcodes, {len(report['syscall_steps'])} API names")


if __name__ == "__main__":
    main()
