"""Compare the two original settings copy sites, the fresh pools and slot reload."""
import argparse
from pathlib import Path
from cell_cases import BASE, COUNT, SLOT, trials, report
from layout import DB, read_json, json_text, require, select_games
from settings_cases import MODE
from settings_oracle import SettingsProbe, END
from system_access import ROLES, scan
from flow import analyse_image
from native_trace import native_trace
from oracle import UC_HOOK_CODE, EAX, ECX, ESP, GLOBALS, ENGINE, STACK
from pool_oracle import PoolReference
from support import DEFAULT_MODEL


def check_sites(image):
    # Seven calls and one inline load in the verified instruction graph.
    calls = {0x31077:0, 0x33543:0, 0x38BEF:5, 0x38BFC:6, 0x38C09:7, 0x38C16:8, 0x41776:18}
    sites = {edge["at"]:f["names"][0] for f in analyse_image(image) for edge in f["edges"]
             if edge.get("to") == 0x37210 and edge["kind"]=="direct"}
    require(calls.keys() == sites.keys(), "VolatileInt call sites changed")
    # Confirm each pushed argument. Text::Tick sets EBX to zero on entry.
    import capstone as cs
    md = cs.Cs(cs.CS_ARCH_X86,cs.CS_MODE_32)
    def decode(at):
        return next(md.disasm(image.block(at+0x400000,12), at+0x400000))
    def match(at, mnemonic, operand):
        ins = decode(at)
        require((ins.mnemonic,ins.op_str)==(mnemonic,operand), f"unexpected argument at {at:#x}")
    match(0x31045, "xor", "ebx, ebx")
    pushes = (0x31070,0x3353B,0x38BEB,0x38BF4,0x38C01,0x38C0E,0x4176E)
    found = []
    for (at,index), push in zip(calls.items(),pushes):
        match(push,"push","ebx" if push==0x31070 else (hex(index) if index>=10 else str(index)))
        found.append(dict(rva=at, caller=sites[at], index=index, role=ROLES[index]))
    ins = decode(0x374AC)
    md.detail = True
    require(ins.mnemonic == "cmp" and decode(0x374AC).operands[0].mem.disp == 15*8,
            "inline CursorMove cell")
    found.append(dict(rva=0x374AC, caller="CursorMove", index=15, role=ROLES[15], inline=True))
    return found


def integers(r):
    saved = r.cpu.context_save()
    stack = bytes(r.cpu.mem_read(STACK,8))
    values = []
    for index in range(COUNT):
        r.pack(STACK,"<II",END,index)
        r.regs([(ECX,ENGINE),(ESP,STACK)])
        r.run(0x437210,END,32)
        require(r.cpu.reg_read(ESP)==STACK+8, "system integer call stack")
        values.append(r.cpu.reg_read(EAX))
    r.cpu.mem_write(STACK,stack)
    r.cpu.context_restore(saved)
    return values


def verify(image, name, run, snap):
    boots, transfers = [], []
    slots = []

    def attach(r):
        def copy(cpu, pc, size, _):
            dst, src, length = r.read(cpu.reg_read(ESP),"<3I")
            reading = pc == 0x4393C9
            require(length == COUNT*8 and (dst if reading else src) == GLOBALS+BASE*8,
                    "system copy location")
            transfers.append((reading, bytes(cpu.mem_read(src,length))))

        for site in (0x4393C9,0x439795):
            r.cpu.hook_add(UC_HOOK_CODE,copy,begin=site,end=site)
        system = r.settings = SettingsProbe(r)
        boot = system.boot(run.previous or None)
        r.record_references(boot)
        boot['system_integers'] = integers(r)
        require(boot == run.boot, name+" initial globals or pools")
        boots.append(system)

    def replace(frame, saves):
        if frame != 1:
            return
        require(name == "slot" and saves.disk[SLOT] == snap, name+" slot data")
        saves.disk[SLOT] = snap
        slots.append(SLOT)

    rows = list(native_trace(image,run.code,[MODE],frames=run.frames,schedule=True,
                             startup=attach,reference=PoolReference,slot_check=replace))
    require(slots == ([SLOT] if run.saved else []), name+" slot count")
    require(len(rows)==len(run.trace), name+" trace length")
    for i,(x86,cpp) in enumerate(zip(rows,run.trace)):
        if x86 != cpp:
            keys = [k for k in x86.keys() | cpp.keys() if x86.get(k)!=cpp.get(k)]
            raise ValueError(f"{name} at {i} differs in {sorted(keys)}")
    instance, = boots
    if run.saved:
        require(instance.disk["settings"] == run.saved, name+" write after save")
    require(instance.close() == run.closed, name+" closing file")
    expected = [(read,payload[:COUNT*8]) for read,payload in
                ((True,run.previous),(False,run.saved),(False,run.closed)) if payload]
    require(transfers == expected,name+" system cell transfers")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folders",nargs="+")
    parser.add_argument("--model",type=Path,default=DEFAULT_MODEL)
    parser.add_argument("--also-model",type=Path)
    parser.add_argument("--write",action="store_true")
    args = parser.parse_args()
    model = args.model.resolve()
    outputs, snap = trials(model)
    if args.also_model:
        require((outputs,snap)==trials(args.also_model.resolve()),"models disagree about system cells")
    results = report(model,outputs,snap)
    counts = results["per_image"]
    profiles = []
    saved = {} if args.write else read_json("system_cells")
    accesses = {}
    for p,image,script in select_games(args.folders,all_seven=args.write):
        sites = check_sites(image)
        require(sites == results.setdefault("sites",sites),"system consumer sites changed")
        accesses[p["id"]] = scan(script)
        for name, run in outputs.items():
            verify(image,name,run,snap)
        profiles.append(p["id"])
        print(f"{p['id']:10} {counts['boots']} starts, {counts['copies']} cell transfers, "
              f"{counts['bytes']:,} system + {counts['slot_bytes']:,} slot bytes, "
              f"{counts['steps']} instructions",flush=True)
    if args.write:
        results["verified_profiles"] = profiles
        results["accesses"] = accesses
        (DB/"system_cells.json").write_text(json_text(results),encoding="utf-8",newline="\n")
    else:
        require(all(saved["accesses"][k] == v for k,v in accesses.items()),"system references changed")
        require(all(saved[k] == v for k,v in results.items()),"system cell results changed")
        require(set(profiles)<=set(saved["verified_profiles"]),"unlisted settings sample")


if __name__ == "__main__":
    main()
