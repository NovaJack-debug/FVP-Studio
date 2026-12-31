#pragma once
#include "display.hpp"

namespace fvp {
// Engine+0x6a49c0. The constructor starts on an empty first line, count 1.
// Field numbers 0/1 are byte strings. Their meaning is script-dependent.
struct Backlog {
    struct Line {
        std::array<std::string, 2> fields;
        int number = -1;
    };
    std::array<Line, 100> lines{};
    int count = 1, cursor = 0;

    void write(const Value* args, const Values& values) {
        if (args[0].is(Tag::Nil)) {
            if (count < 100) ++count;
            cursor = (cursor + 1) % 100;
            lines[cursor] = Line{};
        } else if (within(args[0], 0, 1) && args[1].text()) {
            lines[cursor].fields[args[0].bits] = values.text(args[1]);
        } else if (within(args[0], 2, 2) && args[1].is(Tag::Int) && args[1].integer() >= 0) {
            lines[cursor].number = args[1].integer();
        }
    }
    Value read(const Value* args, Values& values) const {
        if (args[0].is(Tag::Nil)) return Value::integer(count);
        if (!within(args[0], 0, 2) || !within(args[1], 0, count - 1)) return {};
        const auto& line = lines[(cursor + 100 - args[1].integer()) % 100];
        if (args[0].bits < 2) return values.makeString(line.fields[args[0].bits]);
        return line.number < 0 ? Value{} : Value::integer(line.number);
    }
};

// The supported x86 CRT chooses its multibyte table independently from
// LOGFONTA.lfCharSet. Keep packed bytes, including invalid trail bytes.
struct TextEncoding {
    int requested = 932;
    int effective() const {
        switch (requested) {
        case 932: case 936: case 949: case 950: case 1361: case 1252:
            return requested;
        case 65001:
            // This CRT rejects UTF-8 during a cold start, leaving page 0.
            return 0;
        default:
            throw std::runtime_error("unverified code page");
        }
    }
    bool lead(unsigned byte) const {
        switch (effective()) {
        case 932:
            return (byte >= 0x81 && byte <= 0x9F) || (byte >= 0xE0 && byte <= 0xFC);
        case 936: case 949: case 950:
            return byte >= 0x81 && byte <= 0xFE;
        case 1361:
            return (byte >= 0x81 && byte <= 0xD3) || (byte >= 0xD8 && byte <= 0xDE) ||
                   (byte >= 0xE0 && byte <= 0xF9);
        default:
            return false;
        }
    }
    std::vector<std::uint16_t> pack(std::string_view bytes) const {
        std::vector<std::uint16_t> words;
        for (std::size_t i = 0; i < bytes.size(); ++i) {
            unsigned first = Byte(bytes[i]);
            if (lead(first)) {
                check(i+1 < bytes.size(), "truncated synthetic character");
                first = (first << 8) | Byte(bytes[++i]);
            }
            words.push_back(std::uint16_t(first));
        }
        return words;
    }
};
} // namespace fvp
