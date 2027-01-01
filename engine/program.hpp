#pragma once
#include "generated.hpp"
#include <algorithm>
#include <cstdint>
#include <iterator>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

namespace fvp {
using Byte = std::uint8_t;
using Address = std::uint32_t; // HCB file offset, never a host pointer.

inline void check(bool condition, const std::string& message) {
    if (!condition) throw std::runtime_error(message);
}
inline void check(bool condition, const char* message) {
    if (!condition) throw std::runtime_error(message);
}

inline int signed8(unsigned n) {
    n &= 0xffu;
    return n < 0x80 ? int(n) : int(n) - 0x100;
}
inline int signed16(unsigned n) {
    n &= 0xffffu;
    return n < 0x8000 ? int(n) : int(n) - 0x10000;
}

// In the original build even 0x10 selects entry 0. No Studio extensions here.
inline Size originalMode(Byte raw) {
    const int mode = signed8(raw);
    return modes[mode >= 0 && mode < int(std::size(modes)) ? mode : 0];
}

inline const Native& resolve(std::string_view name, int arity) {
    // All observed names are ASCII with exact spelling. The original does a
    // binary search in a sorted collection using Windows lstrcmpA.
    for (const Native& native : registry) {
        if (native.name == name) {
            check(int(native.arity) == arity, "wrong arity for " + std::string(name));
            return native;
        }
    }
    throw std::runtime_error("unknown native name");
}

struct Program {
    std::vector<Byte> bytes;
    Address end = 0, entry = 0;
    unsigned globals = 0, transient = 0;
    Byte mode = 0, reserved = 0;
    std::vector<const Native*> imports;
    std::vector<bool> boundary;
    unsigned instructionCount = 0, functionCount = 0;
    Address tail = 0;
    // 0x439110 reads a second, separately stored name table. Keep the
    // 32-bit word opaque until a consumer of that field is identified.
    struct Declaration {
        Address nameAt;
        unsigned bytes;
        int tag;
        std::uint32_t word;
    };
    std::vector<Declaration> declarations;
    std::vector<unsigned> nameOrder;

    explicit Program(std::vector<Byte> data) : bytes(std::move(data)) {
        check(bytes.size() >= 17 && bytes.size() <= (64u << 20), "unsupported HCB size");
        end = u32(0);
        check(end > 4 && end <= bytes.size() - 13, "bad metadata offset");
        entry = u32(end);
        globals = u16(end + 4);
        transient = u16(end + 6);
        check(globals < 0x8000 && transient < 0x8000, "negative variable count");
        mode = bytes[end + 8];
        reserved = bytes[end + 9];
        Address p = end + 10;
        (void)readString(p, Address(bytes.size())); // title deliberately not exported
        const int count = signed16(u16(p));
        check(count >= 0, "negative import count");
        p += 2;
        for (int i = 0; i < count; ++i) {
            const int argc = signed8(bytes.at(p++));
            const auto name = readString(p, Address(bytes.size()));
            // Import number is assigned by HCB declaration order only.
            imports.push_back(&resolve(name, argc));
        }
        tail = p;
        readDeclarations();
        validateCode();
    }

    unsigned u16(Address p) const {
        return unsigned(bytes.at(p)) | (unsigned(bytes.at(p + 1)) << 8);
    }
    Address u32(Address p) const {
        return u16(p) | (Address(u16(p + 2)) << 16);
    }
    std::string_view readString(Address& p, Address limit) const {
        check(p < limit, "missing length");
        const auto length = bytes.at(p++);
        if (length == 0) return {};
        check(length <= limit - p && bytes.at(p + length - 1) == 0, "bad string");
        const auto* text = reinterpret_cast<const char*>(&bytes.at(p));
        p += length;
        return {text, std::size_t(length - 1)};
    }
    Address next(Address p) const {
        const auto op = bytes.at(p);
        check(op < std::size(instructions), "unsupported opcode");
        const auto width = instructions[op].width;
        if (width) {
            check(width <= end - p, "truncated instruction");
            return p + width;
        }
        ++p;
        (void)readString(p, end);
        return p;
    }
    bool startsFunction(Address p) const {
        return p < end && boundary[p] && bytes[p] == unsigned(Op::Init);
    }
    bool startsLiteral(Address offset) const {
        return offset >= 6 && offset <= end && boundary[offset-2] &&
               bytes[offset-2] == unsigned(Op::Str);
    }
    const Native& syscall(unsigned id) const {
        check(id < imports.size(), "syscall ID outside script declarations");
        return *imports[id];
    }
    std::string_view declarationName(unsigned i) const {
        const auto& d = declarations.at(i);
        return {reinterpret_cast<const char*>(&bytes.at(d.nameAt)), d.bytes};
    }

private:
    void readDeclarations() {
        check(tail + 2 <= bytes.size(), "missing HCB extension count");
        const int n = signed16(u16(tail));
        check(n >= 0, "negative HCB extension count");
        Address p = tail + 2;
        for (int i = 0; i < n; ++i) {
            check(p + 6 <= bytes.size(), "truncated HCB extension");
            const auto word = u32(p);
            const int tag = signed8(bytes[p + 4]);
            const auto nameAt = p + 6;
            p += 5;
            const auto name = readString(p, Address(bytes.size()));
            check(!name.empty() && name.find('\0') == name.npos, "bad HCB extension name");
            declarations.push_back({nameAt, unsigned(name.size()), tag, word});
            nameOrder.push_back(unsigned(i));
        }
        check(p == bytes.size(), "unrecognized HCB extension suffix");
        // Model exact-byte names. lstrcmpA can have different collation
        // rules outside the synthetic ASCII names checked by the oracle.
        std::stable_sort(nameOrder.begin(), nameOrder.end(), [&](unsigned a, unsigned b) {
            return declarationName(a) < declarationName(b);
        });
        nameOrder.erase(std::unique(nameOrder.begin(),nameOrder.end(),[&](unsigned a,unsigned b) {
            return declarationName(a) == declarationName(b);
        }),nameOrder.end());
    }
    void validateCode() {
        boundary.assign(end, false);
        for (Address p = 4; p < end; p = next(p)) {
            boundary[p] = true;
            ++instructionCount;
            if (Op(bytes[p]) == Op::Init) {
                check(p + 3 <= end && bytes[p + 1] < 128 && bytes[p + 2] < 128, "invalid frame");
                ++functionCount;
            }
        }
        check(startsFunction(entry), "invalid entry");
        for (Address p = 4; p < end; p = next(p)) {
            const Op op = Op(bytes[p]);
            if (op == Op::Call || op == Op::Jmp || op == Op::Jz) {
                const auto target = u32(p + 1);
                check(target < end && boundary[target], "bad branch target");
                if (op == Op::Call) check(startsFunction(target), "call must target init");
            } else if (op == Op::Sys) {
                (void)syscall(u16(p + 1));
            }
        }
    }
};
} // namespace fvp
