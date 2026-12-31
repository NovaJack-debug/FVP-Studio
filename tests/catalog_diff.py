"""Exercise original enumeration, name lookup, release and HCB font selection on local images."""
import argparse
from itertools import zip_longest
from pathlib import Path

from catalog_cases import lists, predictions, scripts, summary, tables, totals, restarts, restart_summary
from support import DEFAULT_MODEL, run
from layout import DB, json_text, read_json, require, select_games
from catalog_oracle import FontTable, install_catalog
from native_trace import native_trace


def compare(image, programs, results, names, gdi):
    workspace, probe = {}, None
    for name, expected in results.items():
        def boot(r):
            nonlocal probe
            install_catalog(r, names[name], gdi)
            probe = r.text.source.workspace
        native = native_trace(image, programs[name], startup=boot)
        for step, (a, b) in enumerate(zip_longest(native, expected), 1):
            if a != b:
                field = next((k for k in (a or {}) if a[k] != (b or {}).get(k)), "length")
                raise ValueError(f"catalog {name} step {step} {field} differs, GDI {gdi}")
        record = probe.close()
        if gdi:
            record.pop("growth")  # bitmap sizes depend on the installed faces
        require(not workspace or record == workspace, "raster workspace drift")
        workspace = record
    return workspace


def compare_restarts(image, trials):
    from settings_cases import MODE
    from settings_oracle import SettingsProbe
    from catalog_cases import font
    settings = None
    for case, (names, t) in trials.items():
        result = FontTable(image).collect(list(map(font, names)))
        require(len(result["accepted"]) == len(names), "restart font list")

        def startup(r):
            nonlocal settings
            install_catalog(r, names, True)
            settings = r.settings = SettingsProbe(r)
            require(settings.boot(t.previous or None) == t.boot, f"{case} different startup")

        rows = native_trace(image, t.code, [MODE], frames=t.frames, schedule=True, startup=startup)
        for step, (a, b) in enumerate(zip_longest(rows, t.trace), 1):
            require(a == b, f"{case} font restart at step {step}")
        require(settings.close() == t.closed, f"{case} font setting changed")
        settings.r.text.source.workspace.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, default=DEFAULT_MODEL)
    parser.add_argument("--also-model", type=Path)
    parser.add_argument("--system", action="store_true", help="also compare local Windows callbacks")
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--strict", action="store_true")
    parser.add_argument("folders", nargs="+")
    args = parser.parse_args()
    models = [args.model.resolve()]
    if args.also_model:
        models.append(args.also_model.resolve())
    fixtures, programs = tables(), scripts()
    raw, gdi = predictions(models[0]), predictions(models[0], True)
    boots = restarts(models[0], True)
    recorded = {cs: lists(models[0], cs) for cs in (128, 134)}
    for model in models[1:]:
        require(raw == predictions(model) and gdi == predictions(model, True) and
                boots == restarts(model, True) and
                all(recorded[cs] == lists(model, cs) for cs in recorded), "catalog builds disagree")
    live = {}
    if args.system:
        from win_source import enumerate_fonts
        for cs in recorded:
            records = enumerate_fonts(cs)
            results = [run(model, ["font-list", cs, "--system"])[0] for model in models]
            require(all(r == results[0] for r in results), "system lists differ across builds")
            live[cs] = records, results[0]
            print(f"Local only, charset {cs}, {len(records)} callbacks, "
                  f"{len(results[0]['accepted'])} accepted")
    report = dict(cases={}, profiles={}, synthetic=summary(raw), gdi=totals(gdi),
                  restarts=restart_summary(boots))
    for p, image, _ in select_games(args.folders, all_seven=args.write):
        cs = image.font_charset()
        report["profiles"][p["id"]] = cs
        if args.system:
            rec, system = live[cs]
            result = FontTable(image).collect(rec)
            result.pop("calls")
            require(result == system, "real callback replay differs")
        names = {}
        for name, records in fixtures.items():
            result = FontTable(image).collect(records)
            calls = result.pop("calls")
            require(result == recorded[cs][name], f"font table {name} differs")
            names[name] = [records[i][0] for i in result["accepted"]]
            result.pop("charset")
            accepted = result.pop("accepted")
            result["included"] = len(accepted)
            result["skipped"] = [i for i in range(len(records)) if i not in accepted]
            result["calls"] = calls
            require(report["cases"].setdefault(name, result) == result, "profile callback drift")
        workspace = compare(image, programs, raw, names, False)
        actual = compare(image, programs, gdi, names, True)
        require(actual == {k: v for k, v in workspace.items() if k != "growth"} and
                report.setdefault("workspace", workspace) == workspace, "DIB setup differs")
        compare_restarts(image, boots)
        m, n = report["synthetic"]["totals"], report["gdi"]
        print(f"{p['id']:10} {cs}, {sum(map(len, fixtures.values()))} callbacks, "
              f"{m['steps']+n['steps']} steps, {m['selections']+n['selections']} selections, "
              f"{m['pixels']+n['pixels']} text pixels, {len(boots)} restarts", flush=True)
    if args.strict:
        stored = read_json("catalog")
        require(report["profiles"].items() <= stored["profiles"].items() and
                all(stored[k] == v for k, v in report.items() if k != "profiles"),
                "different recorded font catalog")
    if args.write:
        (DB/"catalog.json").write_text(json_text(report), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
