"""Shared clocks and generated WMV3 samples for bounded-memory playback."""
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from film_cases import FilmCase, SMALL, HD, UHD, DESKTOP, display, layer, finish, child, idle
from layout import require
from slot_cases import binary
from support import run
from timed_movies import Draw

SIZES={"long":(1280,720,48),"uhd":(3840,2160,6)}


@dataclass(frozen=True)
class TestClip:
    folder: Path
    width: int
    height: int
    count: int

    def path(self,n):
        return self.folder/f"rgb-{self.width}-{n}.bgr"

    def frame(self,n):
        require(0<=n<self.count,"sample index")
        frame=self.path(n).read_bytes()
        require(len(frame)==self.width*self.height*3,"RGB24 byte count")
        return frame


def decoded(model,folder,source,mode,check=False):
    clip=TestClip(folder,*SIZES[mode])
    w,h,n=clip.width,clip.height,clip.count
    meta,=run(model,["wmv",source])
    require(meta==dict(size=[w,h],starts=[i*1000000 for i in range(n)],
                       duration=n*1000000,bytes=w*h*n*3),mode+" WMV metadata")
    require(meta["bytes"]>64<<20,"input does not exceed old cache")
    # The *export* of the complete clip remains bounded. Indexed extraction
    # stops a still-running producer and checks that it releases its buffers.
    run(model,["wmv",source,"--rgb"],expected_error="WMV RGB export limit")
    run(model,["wmv",source,"--rgb="+str(n+1)],expected_error="WMV frame out of range")
    samples={}
    for i in range(n) if mode=="uhd" else (0,1,2,13,31,n-1):
        plane=binary(model,["wmv",source,f"--rgb={i+1}"],b"")
        require(len(plane)==3*w*h,mode+" frame size")
        for band in range(10):
            x=(w//10)*band+w//20
            at=lambda y: 3*((h-y-1)*w+x)
            upper=plane[at(h//4):at(h//4)+3]
            lower=plane[at(3*h//4):at(3*h//4)+3]
            if band==i%10:
                require(min(upper[1],lower[1])>200,"bad WMV stripe position")
            else:
                require(25<upper[1]<80 and 95<lower[1]<150 and (upper[2]>upper[0])==(i>=10),
                        "bad WMV colors or orientation")
        if check:
            require(clip.frame(i)==plane,"different decoded frames")
        else:
            clip.path(i).write_bytes(plane)
        samples[str(i)]=sha256(plane).hexdigest()
    return clip,dict(**meta,selected=samples)


def full(clip,canvas=UHD):
    # First draw uploads sample 0. The second draw latches it. A paint after
    # the final idle triggers seek, then a second paint receives sample 0.
    n=clip.count
    steps=[idle(0)]+[idle(100)]*n+[child(15),child(15),("quit",)]
    draws=[Draw(0,(0,),False,None),Draw(0,(),False,0)]
    draws.extend(Draw(i*100,(i,),False,i) for i in range(1,n))
    draws.extend((Draw(n*100,(),True,n-1),Draw(0,(0,),False,0)))
    flags="10"+"1"*(n-1)+"21"
    return FilmCase(steps,display(canvas),canvas,DESKTOP,clips={"clip":clip},events={"clip":flags}),draws


def interrupted(clip):
    # Stop three times while the producer still has queued frames. Each open
    # must start at 0. The last open is closed by the host on exit.
    f=layer(SMALL,True)
    f.call("PrimSetWH",14,640,360)
    for _ in range(3):
        f.call("ThreadNext").call("MovieStop").call("ThreadNext").call("Movie","clip",True)
    return FilmCase([idle(35),child(15),idle(30)]*3+[idle(20),child(15),("quit",)],
                    finish(f),SMALL,(960,760),clips={"clip":clip})
