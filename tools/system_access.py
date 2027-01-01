"""Count validated HCB instruction sites without exporting literal contents."""
import struct
from hcb import WIDTH, NAMES, analyse
from layout import require

ROLES = {0: "text_speed", 5: "fill_red", 6: "fill_green", 7: "fill_blue",
         8: "fill_alpha", 15: "cursor_move", 18: "inactive_update"}
OPS = (15, 17, 21, 23)


def counts(values):
    return {NAMES[op]: values[i] for i, op in enumerate(OPS)}


def scan(data, *, include_all=False, index=None):
    """Static direct references, including unreachable sites. Never infer a cell type."""
    meta = analyse(data)
    start, size = meta["globals"], meta["volatile"]
    if index is not None:
        require(0 <= index < size, "system index outside declaration")
    rows = [[0]*4 for _ in range(size)]
    totals = [0]*4
    outside = 0
    sites = []
    pc, end = 4, meta["code_bytes"] + 4
    while pc < end:
        op = data[pc]
        if op in OPS:
            slot = struct.unpack_from("<h", data, pc+1)[0]
            if start <= slot < start + size:
                pos = slot - start
                i = OPS.index(op)
                rows[pos][i] += 1
                totals[i] += 1
                if index is not None and pos == index:
                    sites.append(dict(pc=pc, op=NAMES[op]))
            elif not 0 <= slot < start:
                outside += 1
        pc += WIDTH[op] or 2 + data[pc+1]
    def describe(n):
        return dict(index=n, absolute=start+n, role=ROLES.get(n), **counts(rows[n]))
    if index is not None:
        return dict(**describe(index), sites=sites)
    return dict(base=start, count=size, referenced=sum(map(any, rows)),
                outside_globals=outside, totals=counts(totals),
                cells=[describe(n) for n in range(size) if include_all or n in ROLES])
