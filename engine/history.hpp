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

// The test host supplies eight artificial names and four built-in aliases.
// The original looks up names by exact byte comparison, with a fallback.
struct Fonts {
    std::array<std::string, 8> names{"Face0", "Face1", "Face2", "Face3",
                                     "Face4", "Face5", "Face6", "Face7"};
    std::array<std::string, 4> special{"Face2", "Face3", "Absent4", "Absent5"};
    // The stored name is the requested face, even after a fallback.
    std::string requested;

    int lookup() const {
        for (auto face : {&requested, &special[0]}) {
            const auto it = std::find(names.begin(), names.end(), *face);
            if (it != names.end()) return int(it - names.begin());
        }
        return 0;
    }
    int select(int id) {
        requested = id >= 0 ? names.at(id) : special.at(unsigned(std::max(0, -id - 2)));
        return lookup();
    }
};

// Synthetic lead-byte predicate for a Shift-JIS test environment. The stored
// elements contain packed bytes, not decoded Unicode code points.
inline std::vector<std::uint16_t> packedCharacters(std::string_view bytes) {
    std::vector<std::uint16_t> words;
    for (std::size_t i = 0; i < bytes.size(); ++i) {
        unsigned first = Byte(bytes[i]);
        if ((first >= 0x81 && first <= 0x9f) || (first >= 0xe0 && first <= 0xfc)) {
            check(i+1 < bytes.size(), "truncated synthetic character");
            first = (first << 8) | Byte(bytes[++i]);
        }
        words.push_back(std::uint16_t(first));
    }
    return words;
}
} // namespace fvp
