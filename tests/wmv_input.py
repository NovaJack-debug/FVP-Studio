"""Prepare an original silent WMV and validate the decoded RGB24 sequence."""
from hashlib import sha256
from pathlib import Path
import subprocess

from layout import require
from slot_cases import binary
from support import run
from timed_movies import Decoded, TIMES


def generate(tool,folder,mode=""):
    path=Path(folder)/("色带"+mode+".wmv")
    require(not path.exists(),"fixture already present")
    result=subprocess.run([tool,path,*([mode] if mode else [])],capture_output=True,timeout=60)
    require(result.returncode==0 and path.exists(),f"WMV generation failed: {result.stderr[:160]!r}")
    return path


def decode(model,path):
    description,=run(model,["wmv",path])
    raw=binary(model,["wmv",path,"--rgb"],b"")
    clip=Decoded(raw)
    require(description==dict(size=[160,96],bytes=552960,duration=TIMES[-1],starts=TIMES[:-1]) and
            len(raw)==description["bytes"],"unexpected WMV format or times")
    for i in range(12):
        data=clip.frame(i)
        def center(x,y):
            at=3*(160*(95-y)+x)
            return data[at:at+3][::-1]
        for x in range(10):
            high,low=center(16*x+8,8),center(16*x+8,87)
            if x==i%10:
                require(high[1]>200 and low[1]>200,"highlighted column")
            else:
                require(25<high[1]<80 and 95<low[1]<150,"row order")
                require((high[0]>high[2])==(i>=10),"WMV channel order")
    return clip,dict(**description,rgb_sha256=sha256(raw).hexdigest())
