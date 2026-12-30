#pragma once
#include "program.hpp"
#include <array>

namespace fvp::deflate {
// Bounded decoder for zlib streams inside hzc1 media. Work exclusively on
// the bytes of one entry and require the exact decompressed length.
class Bits {
    const Byte* data;
    std::size_t size, pos = 0;
    std::uint32_t pending = 0;
    unsigned available = 0;
public:
    Bits(const Byte* p, std::size_t n) : data(p), size(n) {}
    unsigned read(unsigned n) {
        while (available < n) {
            check(pos < size, "short compressed block");
            pending |= unsigned(data[pos++]) << available;
            available += 8;
        }
        const auto v = pending & ((1u << n) - 1);
        pending >>= n;
        available -= n;
        return v;
    }
    void align() { pending = available = 0; }
    bool end() const { return pos == size; }
};

struct Codes {
    std::array<unsigned,16> count{}, base{}, first{};
    std::vector<unsigned> symbols;
    Codes(const std::vector<unsigned>& lengths, unsigned start, unsigned size) : symbols(size) {
        for (unsigned i = start; i < start + size; ++i) {
            check(lengths[i] <= 15, "bad prefix length");
            if (lengths[i]) ++count[lengths[i]];
        }
        unsigned offset = 0;
        for (unsigned n = 1; n <= 15; ++n) {
            first[n] = (first[n-1] + count[n-1]) << 1;
            check(first[n] + count[n] <= 1u << n, "overfilled prefix table");
            base[n] = offset;
            offset += count[n];
        }
        auto idx = base;
        for (unsigned i = 0; i < size; ++i)
            if (auto len = lengths[start+i]) symbols[idx[len]++] = i;
    }
    unsigned read(Bits& src) const {
        unsigned code = 0;
        for (unsigned len = 1; len <= 15; ++len) {
            code = (code << 1) | src.read(1);
            const unsigned index = code - first[len];
            if (index < count[len]) return symbols[base[len] + index];
        }
        throw std::runtime_error("unknown prefix code");
    }
};

inline void block(Bits& src, bool fixed, std::vector<Byte>& out, std::size_t end) {
    unsigned litCount = 288, distCount = 32;
    std::vector<unsigned> lengths;
    if (fixed) {
        for (unsigned i = 0; i < litCount; ++i)
            lengths.push_back(i < 144 ? 8 : i < 256 ? 9 : i < 280 ? 7 : 8);
        lengths.resize(litCount + distCount, 5);
    } else {
        litCount = 257 + src.read(5);
        distCount = 1 + src.read(5);
        const auto n = 4 + src.read(4);
        check(litCount <= 286 && distCount <= 30, "hzc1 code count");
        constexpr unsigned order[] = {16,17,18,0,8,7,9,6,10,5,11,4,12,3,13,2,14,1,15};
        std::vector<unsigned> sizes(19);
        for (unsigned i = 0; i < n; ++i) sizes[order[i]] = src.read(3);
        Codes tree(sizes, 0, 19);
        while (lengths.size() < litCount + distCount) {
            auto value = tree.read(src);
            unsigned repeat = 1;
            if (value == 16) {
                check(!lengths.empty(), "empty length repeat");
                value = lengths.back();
                repeat = 3 + src.read(2);
            } else if (value >= 17) {
                repeat = value == 17 ? 3 + src.read(3) : 11 + src.read(7);
                value = 0;
            }
            check(lengths.size() + repeat <= litCount + distCount, "length repeat overrun");
            lengths.insert(lengths.end(), repeat, value);
        }
        check(lengths[256] != 0, "block missing end symbol");
    }
    Codes literals(lengths, 0, litCount), distances(lengths, litCount, distCount);
    constexpr unsigned sizes[] = {3,4,5,6,7,8,9,10,11,13,15,17,19,23,27,31,
                                  35,43,51,59,67,83,99,115,131,163,195,227,258};
    while (true) {
        auto sym = literals.read(src);
        if (sym == 256) return;
        if (sym < 256) {
            check(out.size() < end, "hzc1 output exceeds declared length");
            out.push_back(Byte(sym));
            continue;
        }
        check(sym <= 285, "reserved length code");
        const auto index = sym - 257;
        const auto length = sizes[index] + src.read(index < 8 || index == 28 ? 0 : index / 4 - 1);
        const auto code = distances.read(src);
        check(code < 30, "reserved distance code");
        const auto extra = code < 4 ? 0 : code / 2 - 1;
        const auto distance = code < 4 ? code + 1 : 1 + ((2 + code % 2) << extra) + src.read(extra);
        check(distance <= out.size() && length <= end - out.size(), "hzc1 copy range");
        for (unsigned i = 0; i < length; ++i) out.push_back(out[out.size()-distance]);
    }
}

inline std::vector<Byte> decode(const Byte* data, std::size_t size, std::size_t expected) {
    check(size >= 6 && (data[0] & 15) == 8 && (data[0] >> 4) <= 7 &&
          !(data[1] & 32) && (256 * data[0] + data[1]) % 31 == 0, "unsupported zlib stream");
    check(expected <= 64u * 1024 * 1024, "hzc1 pixel budget");
    Bits input(data + 2, size - 6);
    std::vector<Byte> out;
    out.reserve(expected);
    unsigned final;
    do {
        final = input.read(1);
        const unsigned type = input.read(2);
        if (type == 0) {
            input.align();
            unsigned length = input.read(16);
            check((length ^ input.read(16)) == 65535 && length <= expected - out.size(),
                  "bad stored block");
            while (length--) out.push_back(Byte(input.read(8)));
        } else {
            check(type < 3, "reserved block type");
            block(input, type == 1, out, expected);
        }
    } while (!final);
    check(input.end() && out.size() == expected, "hzc1 payload length");
    unsigned a = 1, b = 0;
    for (auto byte : out) {
        a = (a + byte) % 65521;
        b = (b + a) % 65521;
    }
    const Byte* t = data + size - 4;
    check(b == 256u * t[0] + t[1] && a == 256u * t[2] + t[3], "zlib checksum mismatch");
    return out;
}
} // namespace fvp::deflate
