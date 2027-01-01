"""Interactive resolution comparison. The slider and its controls are HCB code."""
from functools import lru_cache

from fixtures import ROOT, archive, compressed
from mask_cases import header
from window_cases import Case, child, parent, idle, messages
import plate_cases as p

START, MINIMUM, MAXIMUM = 1408, 96, 1824


def program(f, cuts, last):
    # The control itself lives in the VM, including its in-memory save.
    f.call("ExitMode",2).push(START).emit("setglobal",0).emit("jmp","draw")
    f.label("input").call("ExitMode",0).emit("result").emit("jz","keys")
    f.label("exit").call("ThreadExit",0).emit("ret")
    f.label("keys").call("InputGetEvent")
    f.call("InputGetRepeat").emit("result").emit("setglobal",1)

    def unless(bit, target):
        f.emit("global",1).push(bit).emit("bittest").emit("jz",target)

    unless(6,"save")
    f.emit("jmp","exit")
    f.label("save")
    unless(17,"restore")  # F5
    f.push(True).emit("setglobal",8).call("SaveCreate",3,51).call("ThreadNext")
    f.emit("jmp","input")
    f.label("restore")
    unless(21,"space")  # F9
    f.emit("global",8).emit("jz","space").call("Load",51).emit("jmp","input")
    f.label("space")
    unless(8,"left")
    f.emit("global",0).push(960).emit("ge").emit("jz","show4k")
    f.push(MINIMUM).emit("setglobal",0).emit("jmp","draw")
    f.label("show4k").push(MAXIMUM).emit("setglobal",0).emit("jmp","draw")
    for key,bit,op,dest in (("left",11,"sub","right"),("right",12,"add","pointer")):
        f.label(key)
        unless(bit,dest)
        f.emit("global",0).push(32).emit(op).emit("setglobal",0)
    f.label("pointer").call("InputGetState").emit("result").push(4).emit("bittest").emit("jz","clamp")
    f.call("InputGetCursX").emit("result").emit("setglobal",0)
    f.label("clamp").emit("global",0).push(MINIMUM).emit("lt").emit("jz","upper")
    f.push(MINIMUM).emit("setglobal",0)
    f.label("upper").emit("global",0).push(MAXIMUM).emit("gt").emit("jz","draw")
    f.push(MAXIMUM).emit("setglobal",0)
    f.label("draw")
    for idx,x,h in cuts:
        # Sprites use thousandths. At 500, two texture pixels cover one script unit.
        f.push(idx).emit("global",0).push(x).emit("sub").push(2).emit("mul").push(h)
        f.emit("sys","PrimSetWH")
    for i,y,offset in ((last-2,150,0),(last-1,128,6),(last,969,6)):
        f.push(i).emit("global",0).push(offset).emit("sub").push(y).emit("sys","PrimSetXY")
    f.call("ThreadNext").emit("jmp","input")
    return f.finish()


def half(rgb,w,h):
    # A second, coarser reference built solely from the generated chart.
    stride = w*3
    result = bytearray()
    for y in range(0,h,2):
        i = y*stride
        row,other = rgb[i:i+stride], rgb[i+stride:i+stride*2]
        for x in range(0,stride,6):
            for j in range(x,x+3):
                result.append((row[j]+row[j+3]+other[j]+other[j+3]+2)//4)
    return bytes(result)


@lru_cache(maxsize=1)
def assets():
    data = {}
    for name,rgb,w,h in (("radial",p.radial(),p.SIDE,p.SIDE),("bars",p.grating(),*p.STRIP[2:])):
        data[name] = compressed(header((w,h),0)+rgb)
        data[name+"low"] = compressed(header((w//2,h//2),0)+half(rgb,w,h))
    return archive(data)


def scene():
    return p.scene(program)


def trial():
    def press(key):
        return [parent(256,key,1),idle(),parent(257,key,0xc0000001),idle()]
    fit = parent(0x104,13,0x20000001,"alt")
    steps = [child(512),idle(),*press(32),*press(32),*press(37),
             child(513,432,740),idle(12,432,740),idle(13,256,640),child(514,256,640),idle(),
             *press(116),*press(39),fit,child(15),idle(),*press(120),idle(),idle(),
             child(513,2250,1120),idle(9,2250,1120),child(514,2250,1120),idle(),
             fit,idle(),child(15),parent(256,27,1),idle()]
    return Case(steps,scene(),(1920,1080),(2560,1600),False,(("--bin","art",assets()),))


def write_demo(path):
    case = trial()
    (path/"slider.hcb").write_bytes(case.script)
    (path/"slider.bin").write_bytes(case.mounts[0][2])
    (path/"slider.steps").write_bytes(messages(case.steps))


if __name__ == "__main__":
    write_demo(ROOT/"build")
