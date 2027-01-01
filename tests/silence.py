"""Build deterministic silent and measurement Vorbis streams in memory.

Silent packets have no floor in any channel. With 1024-sample blocks, each
packet after the first contributes 512 sample frames before end trimming.
"""
import struct


def setup_header(block=1024, scale=None, large=0, coupled=False, paired=False):
    bits = []

    def put(n, size):
        if not 0 <= n < 1 << size:
            raise ValueError("test header field")
        bits.extend((n >> k) & 1 for k in range(size))

    # One scalar classification book. Test signals add a two-entry
    # type-2 residue book with values 0 and 2**scale.
    books = 1 if scale is None else 2
    put(books-1, 8)
    for i in range(books):
        put(0x564342, 24)
        put(1, 16)
        put(2, 24)
        put(0, 2)
        put(0, 10)
        put(2 if i else 0, 4)
        if i:
            put(0, 32)
            put(((788+scale)<<21) | 1, 32)
            put(0, 4)
            put(0, 1)
            put(0, 1)
            put(1, 1)
    put(0, 6)
    put(0, 16)  # time transform
    # Floor 1, no partitions, two endpoints.
    put(0, 6)
    put(1, 16)
    put(0, 5)
    put(0, 2)
    put((large or block).bit_length()-2, 4)
    # Silence uses residue 0 with no active passes. Measurements use
    # a single pass per channel (type 1) or interleaved pair (type 2).
    put(0, 6)
    put(2 if paired else int(scale is not None), 16)
    put(0, 24)
    extent = min(block//2,128)*(2 if paired else 1)
    put(block//2 if scale is None else extent, 24)
    put(0 if scale is None else extent-1, 24)
    put(0, 6)
    put(0, 8)
    put(int(scale is not None), 4)
    if scale is not None:
        put(1,8)
    # One mapping, optional magnitude/angle coupling and long blocks.
    put(0, 6)
    put(0, 16)
    put(0, 1)
    put(int(coupled), 1)
    if coupled:
        put(0,8)
        put(0,1)
        put(1,1)
    put(0,2)
    put(0,24)
    put(int(bool(large)),6)
    for mode in range(2 if large else 1):
        put(mode,1)
        put(0,16)
        put(0,16)
        put(0,8)
    put(1,1)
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
    return build(frames,rate,channels,tags,1024,None)


def packet(frame, channels, block, long_modes=(), paired=False):
    # A non-musical test pattern. Three separated spectral bins change
    # with packet and channel, so swaps, repeats and missed samples show.
    value, pos = 0, 1
    if long_modes:
        pos += 1
        if long_modes[frame]:
            value = 2 | (long_modes[frame-1]<<2) | (long_modes[frame+1]<<3)
            pos += 2
    for c in range(channels):
        level = 246-(frame*41+c*11)%47
        value |= (1+2*level+512*level)<<pos
        pos += 17
    pos += 1 if paired else channels
    extent = min(block//2,128)
    for c in range(channels):
        for j in range(3):
            band = (frame*frame*43+frame*17+11+23*c+19*j)%extent
            value |= 1<<(pos+(2*band+c if paired else extent*c+band))
    pos += extent*channels
    return value.to_bytes((pos+7)//8,"little")


def build(frames, rate, channels, tags, block=1024, scale=-4, large=0, coupled=False, paired=False):
    if (block not in (64,128,256,512,1024,2048,4096,8192) or
            (scale is not None and scale not in (-8,-4,-1,0,1)) or
            not block//2 <= frames <= 500000 or channels not in (1,2) or
            rate not in (8000,22050,44100,48000)):
        raise ValueError("unexpected Vorbis fixture format")
    if ((large and (large <= block or large not in (128,256,512,1024,2048,4096,8192))) or
            ((paired or coupled) and channels!=2) or (scale is None and (large or coupled or paired))):
        raise ValueError("unexpected Vorbis block or channel configuration")
    k = block.bit_length()-1
    ident = struct.pack("<7sIBIIII2B", b"\1vorbis", 0, channels, rate, 0, 0, 0, k+16*((large or block).bit_length()-1), 1)

    def field(text):
        return struct.pack("<I", len(text)) + text.encode("ascii")

    comment = b"\3vorbis" + field("FVP test") + struct.pack("<I", len(tags)) + b"".join(map(field, tags)) + b"\1"
    setup = setup_header(block,scale,large,coupled,paired)
    out = page(0, 2, 0, [ident]) + page(1, 0, 0, [comment, setup])
    pattern = (0,1,1,0,0,1,0,0) if large else (0,)
    offsets, modes = [0], [0]
    previous = block
    while offsets[-1] < frames:
        mode = pattern[len(modes)%len(pattern)]
        size = large if mode else block
        offsets.append(min(frames,offsets[-1]+(previous+size)//4))
        modes.append(mode)
        previous = size
    modes.append(0)  # virtual successor at end of stream
    for i in range(0, len(offsets), 32):
        end = min(i+32, len(offsets))
        packets = ([b"\0"]*(end-i) if scale is None else
                   [packet(j,channels,block,modes if large else (),paired) for j in range(i,end)])
        out += page(i//32+2, 4 if end==len(offsets) else 0, offsets[end-1], packets)
    return out
