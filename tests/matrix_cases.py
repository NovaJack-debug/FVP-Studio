"""Deterministic angle and affine input sets. No GPU or game files needed."""
from hashlib import sha256
from math import cos, pi, sin
from random import Random
from struct import Struct

F32 = Struct("<f")
TRIPLE = Struct("<fff")
POINT = Struct("<18f")
COUNT = 25000


def f32(value):
    return F32.unpack(F32.pack(value))[0]


def rotation_table():
    table = bytearray()
    for value in range(-32768, 32768):
        angle = f32(f32(value / 3600) * f32(pi))
        table.extend(TRIPLE.pack(angle, cos(angle), sin(angle)))
    return bytes(table)


def radians(table):
    return b"".join(table[i:i+4] for i in range(0, len(table), TRIPLE.size))


def signatures(table):
    return dict(entries=len(table)//TRIPLE.size, radians_sha256=sha256(radians(table)).hexdigest(),
                triples_sha256=sha256(table).hexdigest())


def point_set():
    """Independent random affine inputs, deliberately not confined to script angles."""
    rng = Random(34103)
    for _ in range(COUNT):
        a = f32(rng.randint(-32768,32767)*f32(pi)/3600)
        x,y = rng.randint(-9000,9000),rng.randint(-9000,9000)
        sx,sy = rng.randint(100,10000)/1000,rng.randint(100,10000)/1000
        tx,ty = rng.randint(-3000,3000),rng.randint(-3000,3000)
        co,si = cos(a),sin(a)
        yield POINT.pack(x,y,co*sx,si*sy,0,0,-si*sx,co*sy,0,0,0,0,1,0,tx,ty,0,1)


def projected(row):
    x,y,xx,xy,_,_,yx,yy,_,_,_,_,_,_,tx,ty,_,_ = POINT.unpack(row)
    for m,n,t in [(xx,yx,tx),(xy,yy,ty)]:
        a,b = f32(x*m),f32(y*n)
        yield f32(f32(a+t)+b),f32(f32(a+b)+t)
