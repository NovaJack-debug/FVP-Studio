"""Storage size changes and the previous image in a series of thumbnails."""
from fixtures import Fixture, sample
import rotation_cases as rt

# 135 is exactly the eighth-height of the logical 1080p surface.
SIZES = ((96,72),(160,90),(200,134),(200,135),(200,136),(200,150),(20,15),(96,72))
ANGLES = (675,900,1197,1197,1197,1800,225,-554)


def series(mode):
    w,h = rt.CANVAS[mode]
    factor = 2 if mode==14 else 1
    x,y = w//2-rt.PIVOT[0], h//2-rt.PIVOT[1]
    f = Fixture(mode=mode,counts=(8,0)).label("main").emit("init",0,0)
    f.call("WindowMode",int(mode!=17))
    f.call("ColorSet",1,11,26,49,255).call("PrimSetTile",1,1,0,0,w,h).call("PrimGroupIn",1,0)
    f.call("GraphLoad",3,"art/dial")
    f.call("PrimSetSprt",5,3,x,y).call("PrimSetOP",5,*rt.PIVOT).call("PrimGroupIn",5,0)
    for i,(size,angle) in enumerate(zip(SIZES,ANGLES,strict=True)):
        f.call("PrimSetRS",5,angle,1000//factor).call("ThreadNext")
        f.call("SaveThumbSize",*size).call("SaveCreate",3,63+i)
    return f.call("GraphLoad",3,None).call("ThreadNext").emit("ret").finish()


def frames():
    return [sample(16)]*(1+len(SIZES))


def plans(model,mode,correct=False,original=False):
    from pathlib import Path
    from tempfile import TemporaryDirectory
    from fixtures import frame_text
    from support import run
    with TemporaryDirectory() as temp:
        main,art=Path(temp)/"dial.hcb",Path(temp)/"art.bin"
        main.write_bytes(series(mode))
        art.write_bytes(rt.assets())
        options = (["align-2x"] if mode==14 and not original else [])+(["--uhd-preview"] if correct else [])
        return run(model,["sequence",main,"3840x2160","studio","--watch-layer=5",*options,"--bin","art",art],
                   stdin=frame_text(frames()).encode("ascii"))
