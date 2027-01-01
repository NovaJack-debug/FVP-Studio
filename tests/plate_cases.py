"""A self-contained spatial frequency plate drawn from an original FVP script."""
from functools import lru_cache
from math import atan2, cos, hypot, pi, sin
from fixtures import ROOT, Fixture, archive, compressed, frame_text, sample
from mask_cases import header, UHD

COLORS = ((10,20,35),(241,247,255),(72,225,210),(159,180,204),(45,66,89),
          (251,174,103),(154,147,255),(22,38,57))
SIDE = 1536
ORIGIN = (1024,156)
STRIP = (128,620,1472,144)
FAMILY = "MS PGothic"


@lru_cache(maxsize=1)
def radial():
    # Compute one quadrant of a continuous chart about a half-pixel origin.
    # The spoke count and ring period are independent of the script canvas.
    half = SIDE//2
    rows = []
    for j in range(half):
        y = half-j-.5
        quarter = bytearray()
        for i in range(half):
            x = half-i-.5
            r = hypot(x,y)
            a = atan2(y,x)
            rgb = COLORS[0]
            if r < 652:
                if r < 35:
                    rgb = COLORS[1] if (int(x)+int(y))%2 else COLORS[0]
                elif r < 48:
                    rgb = COLORS[0]
                else:
                    # A swept radial grating and a Siemens star meet at the
                    # diagonal. Use several pitches to expose interpolation.
                    spoke = .5+.5*cos(144*a)
                    wave = .5+.5*sin(.006*r*r)
                    f = sin(4*a+.005*r)
                    power = max(0,min(1,8*f+.5))
                    q = (spoke*power+wave*(1-power))**2
                    band = .55+.45*cos(.009*r-2.7)
                    glow = (.1+.90*q)*(.7+.3*band)
                    rgb = (int(12+glow*(53+98*band)),
                           int(24+glow*(196-55*band)),
                           int(42+glow*197))
                    if any(abs(r-c)<.85 for c in (49,216,434,651)):
                        rgb = COLORS[1]
            elif r < 698:
                tick = round(180*a/pi)
                length = 32 if tick%15==0 else 17 if tick%5==0 else 7
                if abs(tick*pi/180-a)*r < (2 if tick%15==0 else .85) and 662<=r<662+length:
                    rgb = COLORS[2 if tick%15==0 else 3]
                elif abs(r-658)<.55:
                    rgb = COLORS[4]
            elif r < 727:
                if min(x,y) < 2 or (abs(r-716)<1 and min(x,y)<25):
                    rgb = COLORS[5]
            elif (i%64==0 and j%64==0):
                rgb = COLORS[4]
            quarter.extend(rgb[::-1])
        row = bytearray(SIDE*3)
        row[:half*3] = quarter
        for channel in range(3):
            row[half*3+channel::3] = quarter[channel::3][::-1]
        rows.append(bytes(row))
    return b"".join(rows+rows[::-1])


def grating():
    _,_,w,h = STRIP
    rows = []
    for j in range(h):
        data = bytearray()
        for i in range(w):
            section,pos = divmod(i,384)
            period = (1,2,4,1)[section]
            if pos>=320:
                color = COLORS[0]
            elif section==3:
                color = COLORS[5] if (i^j)&1 else COLORS[7]
            elif (pos//period)%2:
                color = COLORS[(2,6,1)[section]]
            else:
                color = COLORS[0]
            data.extend(color[::-1])
        rows.append(data)
    return b"".join(rows)


@lru_cache(maxsize=1)
def assets():
    return archive({"radial":compressed(header((SIDE,SIDE),0)+radial()),
                    "bars":compressed(header(STRIP[2:],0)+grating())})


def scene(slider=None):
    f = Fixture(mode=14,counts=(8,32) if slider else (4,0),
                title="FVP / Spatial frequency").label("main").emit("init",0,0)
    if not slider:
        f.call("WindowMode",1)
    cuts = []
    for i,(r,g,b) in enumerate(COLORS):
        f.call("ColorSet",i,r,g,b,255)
    idx = 0
    def add(method,*args):
        nonlocal idx
        idx += 1
        f.call(method,idx,*args).call("PrimGroupIn",idx,0)
    def rect(x,y,w,h,color):
        add("PrimSetTile",color,x,y,w,h)
    def image(slot,name,x,y):
        if slider:
            f.call("GraphLoad",slot+10,"art/"+name+"low")
            add("PrimSetSprt",slot+10,x,y)
        f.call("GraphLoad",slot,"art/"+name)
        add("PrimSetSprt",slot,x,y)
        f.call("PrimSetRS",idx,0,500)
        cuts.append((idx,x,SIDE if name == 'radial' else STRIP[3]))
    slot = 0
    def label(x,y,size,string,color=1,width=750):
        nonlocal slot
        f.call("TextBuff",slot,width,size+14).call("TextSize",slot,size,10)
        f.call("TextColor",slot,color,0,0).call("TextPrint",slot,string)
        add("PrimSetText",slot,x,y)
        slot += 1
    rect(0,0,1920,1080,0)
    image(21,"radial",*ORIGIN)
    for i,n in enumerate((14,24,36)):
        rect(128+12*i,96-n,7,n,2)
    label(186,61,33,"FVP    /    RENDER LAB",1)
    if slider:
        label(1230,64,24,"LEFT     4K SOURCE       /       RIGHT     1080P SOURCE",2,640)
    else:
        label(1536,69,21,"TEST PLATE      01    /    01",3,320)
    rect(128,132,1664,1,4)
    label(127,206,24,"SPATIAL FREQUENCY",2)
    label(124,267,64,"3840 x 2160")
    label(128,361,30,"Drag to compare   /   Space for full view" if slider else
          "Native detail on a 1920 x 1080 canvas",3,842)
    rect(128,447,736,1,4)
    label(128,494,23,"01     SOURCE PIXEL WIDTH",1)
    for i,key in enumerate(("1 PX","2 PX","4 PX","1 x 1 PX")):
        label(128+i*192,568,22,key,(2,6,1,5)[i],160)
    image(22,"bars",*STRIP[:2])
    rect(128,752,736,1,4)
    label(128,796,23,"02     TEXT RASTER",1)
    label(128,856,41,"Aa  Ee  Ww  0123456789",1)
    label(128,918,18,"ABCDEFGHIJKLMNOPQRSTUVWXYZ     abcdefghijklmnopqrstuvwxyz",3)
    rect(128,974,1664,1,4)
    if slider:
        label(128,1009,21,"ARROWS    MOVE         SPACE    TOGGLE         ALT + ENTER    FIT",3,840)
        label(1173,1009,21,"F5    SAVE         F9    RESTORE         ESC    CLOSE",3,685)
        rect(1408,150,1,803,5)
        rect(1402,128,13,11,5)
        rect(1402,969,13,11,5)
        return slider(f,cuts,idx)
    label(128,1009,20,"D3D9      /      16 : 9      /      RGB",3)
    label(1362,1009,20,"VIEW AT 100% TO INSPECT THE GRATING",3,486)
    return f.call("ThreadNext").emit("ret").finish()


def timeline():
    return [sample(16,client=UHD)]


def write_plate(path):
    (path/"plate.hcb").write_bytes(scene())
    (path/"plate.bin").write_bytes(assets())
    (path/"plate.frames").write_text(frame_text(timeline()),encoding="ascii",newline="\n")


if __name__=="__main__":
    write_plate(ROOT/"build")
