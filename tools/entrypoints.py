"""Recover immediate ThreadStart edges and distinguish them from ordinary calls.

The optional structural walks are deliberately conservative. They follow both
sides of a conditional and keep the continuation of every call. No script
instruction is executed, and no string data is decoded.
"""
from collections import Counter, deque
import struct

from hcb import NAMES, WIDTH, ARG_FMT, OPERANDS, u32
from layout import require


def immediate(data, pos):
    if pos is None or data[pos] not in (10, 11, 12):
        return None
    return struct.unpack_from("<" + ARG_FMT[OPERANDS[data[pos]]], data, pos+1)[0]


def classify(data, end, boundary, owner, at, before, last, joined):
    # Demand two adjacent integer pushes within one block. A branch to the
    # first push is harmless. A branch to the second or to sys can skip a push.
    slot = immediate(data, before)
    target = immediate(data, last)
    status = "dynamic"
    if at in joined or last in joined:
        status, slot, target = "merged", None, None
    elif last is not None and data[last] in (8, 9, 13, 14):
        status = "ignored"
    elif target is None:
        slot = None
    elif before is not None and data[before] in (8, 9, 13, 14):
        status = "ignored"
    elif slot is not None:
        if not 0 <= slot < 32:
            status = "ignored"
        elif not 4 <= target < end:
            status = "outside"
        elif not boundary[target]:
            status = "interior"
        elif data[target] != 1:
            status = "instruction"
        else:
            status = "entry"
    return dict(at=at, owner=owner, slot=slot, target=target, status=status)


def walk(data, h, sites):
    seen = bytearray(h.end)
    pending = [h.entry]
    count = functions = 0
    while pending:
        at = pending.pop()
        while at < h.end and not seen[at]:
            seen[at] = 1
            count += 1
            op = data[at]
            if op == 1:
                functions += 1
            elif op in (2, 6, 7):
                pending.append(u32(data, at+1))
            elif op == 3 and at in sites and sites[at]["status"] == "entry":
                pending.append(sites[at]["target"])
            if op in (4, 5, 6):
                break
            at += WIDTH[op] or 2 + data[at+1]
    return seen, dict(instructions=count, functions=functions)


def build(data, h, boundary, links):
    """Use an already validated instruction index from hcb.analyse."""
    ids = {i for i, row in enumerate(links) if row["name"] == "ThreadStart"}
    at = 4
    owner = last = before = None
    joined = set()
    raw = []
    while at < h.end:
        op = data[at]
        if op == 1:
            owner = at
        elif op in (6, 7):
            joined.add(u32(data, at+1))
        elif op == 3 and struct.unpack_from("<H", data, at+1)[0] in ids:
            raw.append((owner, at, before, last))
        before, last = last, at
        at += WIDTH[op] or 2 + data[at+1]
    sites = {q: classify(data, h.end, boundary, f, q, a, b, joined) for f,q,a,b in raw}
    direct, primary = walk(data, h, {})
    full, extended = walk(data, h, sites)
    for q,row in sites.items():
        row["reach"] = "direct" if direct[q] else "thread" if full[q] else "unreached"
        if row["status"] in ("instruction", "interior"):
            origin = row["target"]
            while not boundary[origin]:
                origin -= 1
            row.update(container=NAMES[data[origin]], delta=row["target"]-origin)
    targets = {row["target"] for row in sites.values() if row["status"] == "entry"}
    stats = dict(sites=len(sites), unique_targets=len(targets),
                 status=dict(sorted(Counter(r["status"] for r in sites.values()).items())),
                 reach=dict(sorted(Counter(r["reach"] for r in sites.values()).items())),
                 direct=primary, with_threads=extended)
    return dict(summary=stats, sites=list(sites.values()))


# Stop at the first scheduling operation on each path. Even an operation
# that might only yield under some conditions is treated as a barrier. A
# witness is a structural path, not evidence that the conditions occur.
BARRIERS = {"ThreadStart", "ThreadNext", "ThreadExit", "ThreadWait", "ThreadSleep",
            "ExitDialog", "DissolveWait", "Load", "TextPrint"}


def first_yield(data, h, graph, site, budget=50000):
    """Shortest path to an unconditional ThreadNext, using matched calls/returns."""
    require(any(s["at"] == site for s in graph["sites"]), "expected a ThreadStart site")
    require(0 < budget <= 100000, "invalid path budget")
    pending = deque([(site+3, (), 0, 0, 0)])
    seen = set()
    blocked = Counter()
    while pending and len(seen) < budget:
        at, returns, steps, calls, tests = pending.popleft()
        key = at, returns
        if key in seen:
            continue
        seen.add(key)
        if at >= h.end:
            blocked["end"] += 1
            continue
        op = data[at]
        after = at + (WIDTH[op] or 2 + data[at+1])
        if op == 3:
            name = h.calls[struct.unpack_from("<H", data, at+1)[0]]["name"]
            if name == "ThreadNext":
                return dict(site=site, status="path", at=at, steps=steps+1, calls=calls, branches=tests)
            if name in BARRIERS:
                blocked[name] += 1
                continue
        if op == 2:
            if len(returns) >= 24:
                blocked["depth"] += 1
                continue
            returns += (after,)
            calls += 1
            after = u32(data, at+1)
        elif op in (4, 5):
            if not returns:
                blocked["return"] += 1
                continue
            after, returns = returns[-1], returns[:-1]
        elif op == 6:
            after = u32(data, at+1)
        elif op == 7:
            tests += 1
            pending.append((u32(data, at+1), returns, steps+1, calls, tests))
        pending.append((after, returns, steps+1, calls, tests))
    limit = bool(pending or blocked.get("depth"))
    return dict(site=site, status="limit" if limit else "stopped", barriers=dict(sorted(blocked.items())))
