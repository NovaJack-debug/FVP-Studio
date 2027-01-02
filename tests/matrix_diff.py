"""Compare FVP's live D3DX inputs, x86 D3DX9_31 and the portable renderer."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
from pathlib import Path
from struct import pack, unpack, unpack_from
import subprocess

from matrix_cases import COUNT, F32, point_set, projected, radians, rotation_table, signatures
from render_cases import probes, layer_cases, PANEL
from layout import ROOT, DB, json_text, read_json, require, select_games
from matrix_oracle import angles, MatrixCalls, MatrixLog
from render_oracle import RenderReference


class Measured(MatrixCalls, RenderReference):
    pass


def record(task):
    image,expected = task
    require(angles(image)==expected, "x86 radians mismatch")
    log = MatrixLog()
    for name,probe in probes():
        if name in ("angle","pivot","flip","crop"):
            r = Measured(image)
            r.matrix_log = log
            r.frame(**probe)
    for name,code,canvas,slots,extra in layer_cases():
        if name in ("hcb_mix","hcb_depth","history_transform","movie_transform"):
            r = Measured(image)
            r.matrix_log = log
            r.layers(code,canvas,PANEL,slots,**extra)
    return log


def run(exe, flags, data=b""):
    return subprocess.run([exe,*flags],input=data,stdout=subprocess.PIPE,check=True,
                          timeout=120).stdout


def measure(exe, bits, table, points, log):
    require(run(exe,["--portable"])==table, f"{bits} portable rotation table")
    portable = run(exe,["--points"],b"".join(points))
    require(len(portable)==COUNT*8, "point count")
    before = run(exe,[],b"P")
    raw = radians(table)
    rotations = b"".join(b"R"+raw[i:i+4] for i in range(0,len(raw),4))
    vectors = b"".join(b"V"+p for p in points)
    reply = run(exe,["--device"],b"P"+rotations+vectors+log.data)
    width,control = unpack_from("<II",reply)
    w0,c0 = unpack("<II",before)
    require(bits==w0==width, "wrong D3DX build")
    if bits==32:
        require(control & 0x30000 == 0x20000, "x87 did not switch to 24 bits")
    offset = 8
    changed = []
    for i in range(65536):
        if reply[offset:offset+8]!=table[12*i+4:12*i+12]:
            changed.append(i-32768)
        offset += 64
    require(bits==64 or not changed, "x86 D3DX rotation mismatch")
    diff = [0,0]
    native = bytearray()
    for i,row in enumerate(points):
        for j,choices in enumerate(projected(row)):
            at = offset+j*4
            actual = reply[at:at+4]
            native.extend(actual)
            reference = F32.pack(choices[0])
            require(portable[i*8+4*j:i*8+4*j+4]==reference, f"portable axis {i}:{j}")
            for k,val in enumerate(choices):
                diff[k] += actual!=F32.pack(val)
        offset += 16
    require(bits==64 or diff[0]==0, "x86 D3DX projection mismatch")
    calls = log.verify(reply[offset:],strict=bits==32)
    return dict(control_before=hex(c0),control_after=hex(control),
                rotations_different=len(changed),examples=changed[:8],coordinates=COUNT*2,
                differences_x_then_translation=diff[0],differences_x_then_y=diff[1],
                native_xy_sha256=sha256(native).hexdigest(),
                portable_xy_sha256=sha256(portable).hexdigest(),replayed=calls)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--x86",type=Path,default=ROOT/"build/fvp-matrix-x86.exe")
    p.add_argument("--x64",type=Path,default=ROOT/"build/fvp-matrix.exe")
    p.add_argument("--jobs",type=int,choices=range(1,8),default=1)
    p.add_argument("--write",action="store_true")
    p.add_argument("folders",nargs="+")
    args = p.parse_args()
    table = rotation_table()
    points = list(point_set())
    games = [(p["id"],im) for p,im,_ in select_games(args.folders,all_seven=args.write)]
    log = None
    with ProcessPoolExecutor(max_workers=args.jobs) as pool:
        for (name,_),test in zip(games,pool.map(record,((im,radians(table)) for _,im in games)),strict=True):
            if log is None:
                log = test
            require(test.data==log.data and test.replies==log.replies,"different D3DX trace "+name)
            print(name, "65536 signed angles and",len(test.replies),"D3DX requests",flush=True)
    require(log is not None, "no renderer")
    result = dict(angles=signatures(table),call_inputs_sha256=sha256(log.data).hexdigest())
    for bits,exe in [(32,args.x86),(64,args.x64)]:
        data = measure(exe.resolve(),bits,table,points,log)
        result["x"+("86" if bits==32 else "64")] = data
        print(bits,"bit system D3DX differences vs x86 order",data["rotations_different"],
              "rotations,",data["differences_x_then_translation"],"coordinates",flush=True)
    profiles = [name for name,_ in games]
    if args.write:
        result["verified_profiles"] = profiles
        (DB/"matrices.json").write_text(json_text(result),encoding="utf-8",newline="\n")
    else:
        stored = read_json("matrices")
        require(set(profiles)<=set(stored.pop("verified_profiles")) and result==stored,
                "different D3DX report")


if __name__=="__main__":
    main()
