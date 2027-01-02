"""Which script thread can execute a ThreadStart instruction?

No string is decoded. The scan follows both conditional destinations and the
continuation of calls. Static reachability gives possible origins, not timing.
"""
from bisect import bisect_right
from collections import Counter, defaultdict, deque

from entrypoints import immediate
from hcb import NAMES, WIDTH, analyse, header, u32
from layout import require


def walk_slot(data, end, roots):
    """Explore ordinary control flow within one slot, excluding the spawn edges."""
    pending = list(roots)
    seen = bytearray(end)
    instructions = functions = 0
    while pending:
        at = pending.pop()
        while at<end and not seen[at]:
            op = data[at]
            seen[at] = 1
            instructions += 1
            functions += op==1
            if op in (2,6,7):
                pending.append(u32(data,at+1))
            if op in (4,5,6):
                break
            at += WIDTH[op] or 2+data[at+1]
    return seen,dict(instructions=instructions,functions=functions,entries=len(roots))


def references(data,h,heads,sites):
    """Incoming code edges to owners, including jumps into their interiors."""
    owners = {s["owner"] for s in sites if s["owner"] is not None}
    refs = {a:dict(entry=0,call=0,jump=0,flow=0,thread=0,literal=0) for a in owners}

    def owner(pc):
        i = bisect_right(heads,pc)
        return heads[i-1] if i else None

    main = owner(h.entry)
    if main in owners:
        refs[main]["entry"] += 1
    for s in sites:
        if s["status"]=="entry" and s["target"] in owners:
            refs[s["target"]]["thread"] += 1
    at,inside,last = 4,None,None
    while at<h.end:
        op = data[at]
        if op==1:
            inside = at
            if at in owners and last not in (None,4,5,6):
                refs[at]["flow"] += 1
        elif op==2:
            dest = u32(data,at+1)
            if dest in owners:
                refs[dest]["call"] += 1
        elif op in (6,7):
            dest = u32(data,at+1)
            group = owner(dest)
            if group in owners and (group!=inside or group==dest):
                refs[group]["jump"] += 1
        elif op in (10,11,12):
            value = immediate(data,at)
            if value in owners:
                refs[value]["literal"] += 1
        at += WIDTH[op] or 2+data[at+1]
        last = op
    return refs


def scan(data,analysis=None):
    h = header(data)
    info = analysis if analysis is not None else analyse(data,graph=True)
    sites = info["thread_graph"]["sites"]
    roots = defaultdict(set)
    roots[0].add(h.entry)
    for s in sites:
        if s["status"]=="entry" and s["reach"]!="unreached":
            roots[s["slot"]].add(s["target"])
    heads = [a["pc"] for a in info["direct_call_graph"]]
    refs = references(data,h,heads,sites)
    writers = {s["at"]:[] for s in sites}
    enabled,slots = set(),{}
    for slot,entries in sorted(roots.items()):
        seen,counts = walk_slot(data,h.end,entries)
        slots[str(slot)] = counts
        enabled.update(k for k in refs if seen[k])
        for s in sites:
            if seen[s["at"]]:
                writers[s["at"]].append(slot)
    reasons = Counter()
    dormant = set()
    rows = []
    for s in sites:
        at,owner,slot = s["at"],s["owner"],s["slot"]
        sources = writers[at]
        require(bool(sources)==(s["reach"]!="unreached"),"inconsistent thread origin")
        if sources:
            reason = "reachable"
        elif owner is None:
            reason = "outside_function"
        elif owner in enabled:
            reason = "inside_reached_function"
        elif not any(refs[owner].values()):
            reason = "unreferenced_function"
            dormant.add(owner)
        else:
            reason = "no_path_to_function"
        reasons[reason] += 1
        rows.append(dict(at=at,owner=owner,slot=slot,target=s["target"],status=s["status"],sources=sources,
                         same_slot=slot in sources and s["status"]=="entry",reason=reason,
                         incoming=refs.get(owner)))
    summary = dict(sites=len(sites),reasons=dict(sorted(reasons.items())),
                   shared=sum(len(row["sources"])>1 for row in rows),
                   same_slot=sum(row["same_slot"] for row in rows),
                   unreferenced_functions=len(dormant),slots=slots)
    return dict(summary=summary,sites=rows)


def explain(data,site,info=None,report=None):
    """One function-level witness per originating slot at a selected site."""
    if info is None:
        info = analyse(data,graph=True)
    rows = (report if report is not None else scan(data,info))["sites"]
    record = next((dict(r) for r in rows if r["at"]==site),None)
    require(record is not None,"expected a ThreadStart site")
    h = header(data)
    commands = {v["at"]:v for v in info["thread_graph"]["sites"]}
    witness = {}
    if record["sources"]:
        # Search ordinary and launch edges breadth-first. A call keeps the
        # continuation because this is structural, not value-flow, analysis.
        root = (0,h.entry)
        queue,prev = deque([root]),{root:None}
        examined = 0
        while queue and len(witness)<len(record["sources"]):
            slot,source = queue.popleft()
            pending,seen = [source],set()
            while pending:
                at = pending.pop()
                while at<h.end and at not in seen:
                    examined += 1
                    require(examined<=32000000,"thread route search limit")
                    seen.add(at)
                    op = data[at]
                    if at==site and str(slot) not in witness:
                        path = []
                        key = slot,source
                        while prev[key] is not None:
                            last,pc,kind = prev[key]
                            path.append(dict(slot=key[0],function=key[1],via=pc,kind=kind))
                            key = last
                        witness[str(slot)] = [dict(slot=0,function=h.entry,kind="main"),*reversed(path)]
                    if op in (6,7):
                        pending.append(u32(data,at+1))
                    elif op==2 or (at in commands and commands[at]["status"]=="entry"):
                        dst = (slot,u32(data,at+1)) if op==2 else (commands[at]["slot"],commands[at]["target"])
                        if dst not in prev:
                            queue.append(dst)
                            prev[dst] = ((slot,source),at,"call" if op==2 else "ThreadStart")
                    if op in (4,5,6):
                        break
                    at += WIDTH[op] or 2+data[at+1]
        require(sorted(map(int,witness))==record["sources"],"incomplete witnesses")
    elif record["reason"]=="inside_reached_function":
        sites = info["thread_graph"]["sites"]
        roots = [h.entry]+[s["target"] for s in sites if s["status"]=="entry" and s["reach"]!="unreached"]
        seen,_ = walk_slot(data,h.end,roots)
        at = record["owner"]
        last = None
        while at<site:
            if seen[at]:
                op = data[at]
                last = dict(at=at,op=NAMES[op])
                if op==6:
                    last["to"] = u32(data,at+1)
            at += WIDTH[data[at]] or 2+data[at+1]
        record["last_reached_before"] = last
    return dict(record,witnesses=witness)
