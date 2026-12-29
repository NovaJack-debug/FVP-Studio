"""Derive portable metadata from local copies. No paths, titles from HCB or narrative."""
import argparse
from collections import Counter
import sys

from hcb import NAMES, OPERANDS, STUDIO_100, WIDTH, header, analyse
from layout import DB, json_text, read_json, require, select_games


def records(inputs):
    profiles = {}
    common = None
    for p, image, script in inputs:
        name = p["id"]
        reg, dispatch, modes = image.registrations(), image.dispatch(), image.modes()
        h = header(script)
        require(script[h.tail:] == b"\0\0", "expected empty extra declaration list")
        require(image.import_name(0x45D088) == "lstrcmpA", "name comparator changed")
        this = (reg, dispatch, modes, h.calls)
        if common is None:
            common = this
        require(common == this, "metadata differs between games")
        stats = analyse(script, reg)
        profiles[name] = dict(font_charset=image.font_charset(), **stats)
        print(f"{name:10}  {stats['instructions']:9,} instructions  "
              f"{stats['functions']:5,} init  {stats['referenced']:3} referenced APIs")
    require(common is not None, "no games selected")
    reg, dispatch, modes, calls = common
    opcodes = [dict(**entry, name=NAMES[i], studio_100=STUDIO_100[i],
                    operand=OPERANDS[i], width=WIDTH[i] or None)
               for i, entry in enumerate(dispatch)]
    ids = {call["name"]: call["id"] for call in calls}
    require(len(ids) == len(calls), "reference scripts contain duplicate declarations")
    natives = [dict(**entry, script_id=ids.get(entry["name"])) for entry in reg]
    return dict(opcodes=opcodes, syscalls=natives, modes=modes, samples=profiles)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folders", nargs="+", help="folders with matching EXE + HCB")
    parser.add_argument("--write", action="store_true", help="regenerate db using all seven pairs")
    args = parser.parse_args()
    actual = records(select_games(args.folders, all_seven=args.write))
    for name, data in actual.items():
        if args.write:
            (DB / (name + ".json")).write_text(json_text(data), encoding="utf-8", newline="\n")
        else:
            expected = read_json(name)
            if name == "samples":
                expected = {key: expected[key] for key in data}
            require(data == expected, f"db/{name}.json differs")
    totals = Counter()
    for sample in actual["samples"].values():
        totals.update(sample["opcodes"])
    print(f"{sum(totals.values()):,} instructions, {totals['init']:,} init, "
          f"{totals['sys']:,} sys, {sum(x > 0 for x in totals.values())} opcodes used")
    print("DB regenerated" if args.write else "DB verified")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as exc:
        sys.exit(str(exc))
