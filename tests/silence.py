"""Build a small, entirely silent Vorbis stream without a codec or media assets.

All audio packets have no floor in any channel. With 1024-sample blocks, each
packet after the first contributes 512 sample frames before end trimming.
"""
import struct


def setup_header():
    bits = []

    def put(n, size):
        if not 0 <= n < 1 << size:
            raise ValueError("test header field")
        bits.extend((n >> k) & 1 for k in range(size))

    # A single codebook with two one-bit codes and no lookup vector.
    put(0, 8)
    put(0x564342, 24)
    put(1, 16)
    put(2, 24)
    put(0, 2)
    put(0, 10)
    put(0, 4)
    put(0, 6)
    put(0, 16)  # time transform
    # Floor 1, no partitions, two endpoints.
    put(0, 6)
    put(1, 16)
    put(0, 5)
    put(0, 2)
    put(9, 4)
    # Residue 0, one classification, no active passes.
    put(0, 6)
    put(0, 16)
    put(0, 24)
    put(512, 24)
    put(0, 24)
    put(0, 6)
    put(0, 8)
    put(0, 4)
    # One mapping, one mode, no channel coupling.
    put(0, 6)
    put(0, 16)
    put(0, 4)
    put(0, 24)
    put(0, 6)
    put(0, 1)
    put(0, 16)
    put(0, 16)
    put(0, 8)
    put(1, 1)
    return b"\5vorbis" + sum(v << i for i, v in enumerate(bits)).to_bytes((len(bits)+7)//8, "little")


def page(number, flags, frames, packets):
    if len(packets) > 255 or any(len(p) >= 255 for p in packets):
        raise ValueError("only short synthetic packets are supported")
    data = bytearray(struct.pack("<4sBBQIIIB", b"OggS", 0, flags, frames, 62817,
                                 number, 0, len(packets)))
    data += bytes(map(len, packets)) + b"".join(packets)
    checksum = 0
    for b in data:
        checksum ^= b << 24
        for _ in range(8):
            checksum = ((checksum << 1) ^ (0x04C11DB7 if checksum >> 31 else 0)) & 0xffffffff
    struct.pack_into("<I", data, 22, checksum)
    return bytes(data)


def blank(frames=110250, rate=44100, channels=2, tags=()):
    if not (512 <= frames <= 500000 and channels in (1, 2) and rate in (8000, 22050, 44100, 48000)):
        raise ValueError("unexpected silent fixture format")
    ident = struct.pack("<7sIBIIII2B", b"\1vorbis", 0, channels, rate, 0, 0, 0, 0xaa, 1)

    def field(text):
        return struct.pack("<I", len(text)) + text.encode("ascii")

    comment = b"\3vorbis" + field("FVP test") + struct.pack("<I", len(tags)) + b"".join(map(field, tags)) + b"\1"
    out = page(0, 2, 0, [ident]) + page(1, 0, 0, [comment, setup_header()])
    total = (frames+511)//512+1
    for i in range(0, total, 32):
        end = min(i+32, total)
        out += page(i//32+2, 4 if end == total else 0, min((end-1)*512, frames), [b"\0"]*(end-i))
    return out
