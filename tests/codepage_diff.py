"""Measure the original CRT and compare its consumers with portable byte-packing tests."""
import argparse
from itertools import zip_longest
from pathlib import Path

from codepage_cases import MOUNTS, PAGES, predictions, script, summary
from support import DEFAULT_MODEL
from layout import DB, json_text, read_json, require, select_games
from locale_oracle import CodePage
from native_trace import native_trace


def host(results):
    from ctypes import WinDLL, c_int, c_uint, c_ubyte
    lead = WinDLL("kernel32").IsDBCSLeadByteEx
    lead.argtypes, lead.restype = [c_uint, c_ubyte], c_int
    for cp in PAGES:
        bits = results[cp][0]["lead"]
        delta = [hex(n) for n, bit in enumerate(bits) if bool(lead(cp, n)) != bool(bit)]
        print(f"Local Windows difference at CP{cp}: {', '.join(delta) or 'none'}")
        if cp in (932, 936):
            require(not delta, "local Japanese or Simplified Chinese table changed")


def compare(image, cp, expected):
    table, rows = expected
    current = None

    def boot(r):
        nonlocal current
        current = CodePage(r, cp)
        require(current.test() == table and current.checked == 256, "lead table differs")
        r.text.detail = True

    observed = native_trace(image, script(), startup=boot, mounts=MOUNTS["gaiji"])
    for step, (a, b) in enumerate(zip_longest(observed, rows), 1):
        if a != b:
            field = next((k for k in (a or {}) if a[k] != (b or {}).get(k)), "length")
            raise ValueError(f"CP{cp} step {step} {field} differs")
    current.r.text.source.workspace.close()
    require(current.checked > 256, "script skipped the lead-byte predicate")
    return current.checked-256


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, default=DEFAULT_MODEL)
    parser.add_argument("--also-model", type=Path)
    parser.add_argument("--system", action="store_true", help="compare Windows IsDBCSLeadByteEx")
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--strict", action="store_true")
    parser.add_argument("folders", nargs="+")
    args = parser.parse_args()
    results = predictions(args.model.resolve())
    if args.also_model:
        require(results == predictions(args.also_model.resolve()), "code page builds differ")
    if args.system:
        host(results)
    profiles = []
    report = dict(cases=summary(results), script_checks={}, verified_profiles=profiles)
    for p, image, _ in select_games(args.folders, all_seven=args.write):
        for cp in PAGES:
            calls = compare(image, cp, results[cp])
            require(report["script_checks"].setdefault(str(cp), calls) == calls, "CRT check count")
        profiles.append(p["id"])
        steps = sum(q["steps"] for q in report["cases"].values())
        print(f"{p['id']:10} {256*len(PAGES)} lead flags, {sum(report['script_checks'].values())} "
              f"script tests, {steps} steps", flush=True)
    if args.strict:
        saved = read_json("codepages")
        require(set(profiles) <= set(saved["verified_profiles"]) and
                all(report[k] == saved[k] for k in ("cases", "script_checks")), "code page report")
    if args.write:
        (DB/"codepages.json").write_text(json_text(report), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
