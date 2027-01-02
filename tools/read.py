"""Query symbols or lift an HCB function to redacted IR / readable pseudocode."""
import argparse
from pathlib import Path
import struct
import sys
from hcb import NAMES, OPERANDS, WIDTH, ARG_FMT, header, analyse, bind, read_script, u32
from layout import BASE, read_json, require, json_text


def query(term):
    functions = read_json("functions")
    api = read_json("syscalls")
    ops = read_json("opcodes")
    annotations = read_json("semantics")
    samples = read_json("samples")
    globals_ = read_json("globals")
    graphics_sites = {c["rva"]: c for c in read_json("renderer")["callsites"]}
    try:
        number = int(term, 0)
        if number >= BASE:
            number -= BASE
    except ValueError:
        number = None
    name = term.casefold()
    output = []
    for f in functions:
        for edge in f["edges"]:
            site = graphics_sites.get(edge["at"])
            if site:
                qualified = site["interface"] + "::" + site["method"]
                edge["symbol"] = qualified
                if site["rva"] == number or name in (qualified.casefold(), site["method"].casefold()):
                    output.append(dict(site, va=hex(BASE + site["rva"]), caller=f["names"][0]))
        if f["rva"] != number and not any(
                value.casefold() == name or value.split("::")[-1].casefold() == name
                for value in f["names"]):
            continue
        address = f["rva"]
        info = dict(f, va=hex(address + BASE), callers=[])
        for other in functions:
            for edge in other["edges"]:
                if edge.get("to") == address:
                    info["callers"].append(dict(names=other["names"], at=edge["at"]))
        for group, table in (("syscalls", api), ("opcodes", ops)):
            linked = []
            for item in table:
                if item["handler_rva"] != address:
                    continue
                symbol = item["name"]
                sites = "syscall_sites" if group == "syscalls" else "opcodes"
                linked.append(dict(item, observed=annotations[group].get(symbol),
                                   sites={p: row[sites].get(symbol, 0) for p, row in samples.items()}))
            if linked:
                info[group] = linked
        if f["kind"] == "core":
            info["observed"] = next(r for r in read_json("core") if r["rva"] == address)
        output.append(info)
    for record in globals_:
        if record["name"].casefold() == name or record["rva"] == number:
            output.append(record)
    for structure in read_json("structures"):
        if structure["name"].casefold() == name:
            output.append(structure)
        for field in structure["fields"]:
            full = structure["name"] + "." + field["name"]
            if full.casefold() == name:
                output.append(dict(field, owner=structure["name"]))
    require(output, "no such symbol or entry address")
    return output


def lift(data, start=None):
    """Linear function extent ends at the next init. Track explicit branch edges."""
    stats = analyse(data)
    h = header(data)
    links = bind(h.calls, read_json("syscalls"))
    entry = stats["entry"] if start is None else start
    p = 4
    while p < min(entry, h.end):
        p += WIDTH[data[p]] or 2 + data[p + 1]
    require(p == entry and p < h.end and data[p] == 1, "expected an init boundary")
    leaders = {entry}
    rows = []
    while p < h.end:
        op = data[p]
        if op == 1 and p != entry:
            break
        kind = OPERANDS[op]
        after = p + (WIDTH[op] or 2 + data[p + 1])
        row = dict(at=p, op=op, name=NAMES[op], next=after)
        if kind == "str":
            row.update(literal_offset=p + 2, byte_length=max(0, data[p + 1] - 1))
        elif kind == "f32":
            row.update(bits=u32(data, p + 1))
        elif kind != "-":
            args = struct.unpack_from("<" + ARG_FMT[kind], data, p + 1)
            row["args"] = list(args)
            if op == 2:
                row["arity"] = data[args[0] + 1]
            elif op == 3:
                link = links[args[0]]
                row.update(native=link["name"], arity=link["arity"], handler_rva=link["handler_rva"])
            elif op in (6, 7):
                leaders.add(args[0])
        if op in (4, 5, 6, 7):
            leaders.add(after)
        rows.append(row)
        p = after
    blocks = []
    for row in rows:
        if row["at"] in leaders:
            blocks.append(dict(at=row["at"], instructions=[], successors=[]))
        blocks[-1]["instructions"].append(row)
    for block in blocks:
        last = block["instructions"][-1]
        if last["op"] in (6, 7):
            block["successors"].append(last["args"][0])
        if last["op"] not in (4, 5, 6):
            block["successors"].append(last["next"])
    if any(r.get("native") == "ThreadStart" for r in rows):
        sites = {r["at"]: r for r in analyse(data, threads=True)["thread_graph"]["sites"]}
        for row in rows:
            if row["at"] in sites:
                row["thread"] = sites[row["at"]]
    return dict(entry=entry, end=p, parameters=data[entry + 1], locals=data[entry + 2], blocks=blocks)


def pseudocode(ir):
    """Linear expression folding inside a basic block. Unknown inputs stay explicit."""
    lines = [f"function fn_{ir['entry']:06X}(args={ir['parameters']}, locals={ir['locals']}) {{"]
    for block in ir["blocks"]:
        lines.append(f"L_{block['at']:06X}:")
        stack = []

        def flush():
            for value in stack:
                lines.append(f"    push({value});")
            stack.clear()

        def pop():
            if stack:
                return stack.pop()
            key = f"in_{len(lines)}"
            lines.append(f"    auto {key} = pop();")
            return key

        for row in block["instructions"]:
            op, name = row["op"], row["name"]
            val = row.get("args", [None])[0]
            statement = None
            if op == 1:
                continue
            if op == 0:
                statement = "nop()"
            elif op in (2, 3):
                args = [pop() for _ in range(row["arity"])][::-1]
                target = f"fn_{val:06X}" if op == 2 else "engine." + row["native"]
                thread = row.get("thread")
                if thread and thread["status"] == "entry":
                    args[1] = f"address(fn_{thread['target']:06X})"
                statement = f"result = {target}({', '.join(args)})"
            elif op in (4, 5):
                statement = "return" if op == 4 else "return " + pop()
            elif op in (6, 7):
                condition = "" if op == 6 else f"if (isNil({pop()})) "
                statement = f"{condition}goto L_{val:06X}"
            elif op in (8, 9):
                stack.append(name)
            elif op in (10, 11, 12):
                stack.append(str(val))
            elif op == 13:
                stack.append(f"f32_bits(0x{row['bits']:08X})")
            elif op == 14:
                stack.append(f"literal_at(0x{row['literal_offset']:X}, {row['byte_length']})")
            elif op in (15, 16, 17, 18, 21, 22, 23, 24):
                slot = f"global[{val}]" if op in (15, 17, 21, 23) else (
                    f"local[{val}]" if val >= 0 else f"arg[{ir['parameters'] + 1 + val}]")
                value = pop() if op >= 21 else None
                if op in (17, 18, 23, 24):
                    slot += f"[{pop()}]"
                if value is None:
                    stack.append(slot)
                else:
                    statement = f"{slot} = {value}"
            elif op == 19:
                first = pop()
                key = f"dup_{row['at']:06X}"
                flush()
                lines.append(f"    auto {key} = {first};")
                stack.extend((key, key))
            elif op == 20:
                key = f"ret_{row['at']:06X}"
                lines.append(f"    auto {key} = take(result);")
                stack.append(key)
            elif op == 25:
                stack.append(f"neg({pop()})")
            else:
                rhs, lhs = pop(), pop()
                stack.append(f"{name}({lhs}, {rhs})")
            if statement is not None:
                flush()
                lines.append(f"    {statement};  // 0x{row['at']:06X}")
            if stack and len(stack[-1]) > 180:
                flush()
        flush()
    return "\n".join(lines + ["}"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("lookup").add_argument("symbol", help="name, structure.field, D3D9 method, RVA or VA")
    script = sub.add_parser("script")
    script.add_argument("file", type=Path)
    script.add_argument("--graph", action="store_true")
    pair = sub.add_parser("thread-map", help="verify two layouts and report only confirmed target changes")
    pair.add_argument("file", type=Path)
    pair.add_argument("reference", type=Path)
    routes = sub.add_parser("thread-routes", help="find possible callers of each thread launch")
    routes.add_argument("file",type=Path)
    selection = routes.add_mutually_exclusive_group()
    selection.add_argument("--summary",action="store_true")
    selection.add_argument("--at",type=lambda value:int(value,0),
                           help="one structural path per originating slot")
    threads = sub.add_parser("threads")
    threads.add_argument("file", type=Path)
    threads.add_argument("--at", type=lambda value: int(value, 0),
                         help="find a structural path after this ThreadStart site to ThreadNext")
    threads.add_argument("--summary", action="store_true")
    variables = sub.add_parser("variables", help="count direct system variable reads and writes")
    variables.add_argument("file", type=Path)
    group = variables.add_mutually_exclusive_group()
    group.add_argument("--all", action="store_true", help="include all declared system variables")
    group.add_argument("--index", type=lambda value: int(value, 0), help="list sites for a system index")
    show = sub.add_parser("lift")
    show.add_argument("file", type=Path)
    show.add_argument("--at", type=lambda value: int(value, 0))
    show.add_argument("--json", action="store_true")
    for cmd in (show, threads, routes):
        cmd.add_argument("--thread-reference", type=Path, help="use corresponding thread entries in memory")
    args = parser.parse_args()
    def input_bytes():
        data = read_script(args.file)
        if args.thread_reference is not None:
            from thread_pair import compare
            _, data = compare(data, read_script(args.thread_reference))
        return data
    if args.command == "lookup":
        output = query(args.symbol)
    elif args.command == "script":
        output = analyse(read_script(args.file), graph=args.graph)
    elif args.command == "variables":
        from system_access import scan
        output = scan(read_script(args.file), include_all=args.all, index=args.index)
    elif args.command == "thread-map":
        from thread_pair import compare
        output, _ = compare(read_script(args.file), read_script(args.reference))
    elif args.command == "thread-routes":
        import thread_routes
        data = input_bytes()
        output = thread_routes.scan(data) if args.at is None else thread_routes.explain(data,args.at)
        if args.summary:
            output = output["summary"]
    elif args.command == "threads":
        from entrypoints import first_yield
        data = input_bytes()
        output = analyse(data, threads=True)["thread_graph"]
        if args.at is not None:
            require(not args.summary, "choose --at or --summary")
            output = first_yield(data, header(data), output, args.at)
        elif args.summary:
            output = output["summary"]
    else:
        output = lift(input_bytes(), args.at)
        if not args.json:
            print(pseudocode(output))
            return
    print(json_text(output), end="")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError) as exc:
        sys.exit(str(exc))
