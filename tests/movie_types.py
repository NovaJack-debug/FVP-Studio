"""DirectShow GUID triples, encoded as the three fields occur in memory."""
from uuid import UUID

from layout import require
from support import digest, run

VIDEO = UUID("73646976-0000-0010-8000-00aa00389b71").bytes_le
RGB24 = UUID("e436eb7d-524f-11ce-9f53-0020af0ba770").bytes_le
INFO = UUID("05589f80-c356-11ce-bf01-00aa0055595a").bytes_le
GOOD = VIDEO+RGB24+INFO


def cases():
    items = {"null":None,"rgb24":GOOD,"unknown":bytes(48)}
    for name,at,key in (
        ("audio",0,"73647561-0000-0010-8000-00aa00389b71"),
        ("rgb32",16,"e436eb7e-524f-11ce-9f53-0020af0ba770"),
        ("yuy2",16,"32595559-0000-0010-8000-00aa00389b71"),
        ("mjpg",16,"47504a4d-0000-0010-8000-00aa00389b71"),
        ("wmv3",16,"33564d57-0000-0010-8000-00aa00389b71"),
        ("info2",32,"f72a76a0-eb0a-11d0-ace4-0000c0cc16ba")):
        items[name] = GOOD[:at]+UUID(key).bytes_le+GOOD[at+16:]
    for i in range(len(GOOD)):
        sample = bytearray(GOOD)
        sample[i] ^= 1
        items["field_"+str(i)] = bytes(sample)
    return items


def predictions(model):
    inputs = cases()
    text = "".join(("null" if v is None else v.hex())+"\n" for v in inputs.values())
    results = run(model,["movie-types"],stdin=text.encode("ascii"))
    return dict(zip(inputs,results,strict=True))


def summary(outputs):
    require(len(outputs)==len(cases()),"movie type count")
    return dict(count=len(outputs),named={k:f"0x{v:08X}" for k,v in outputs.items() if not k.startswith("field_")},
                checked=sum(k.startswith("field_") for k in outputs),digest=digest(outputs))
