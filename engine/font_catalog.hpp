#pragma once
#include "program.hpp"
#include <algorithm>
#include <array>

namespace fvp {
// Byte strings as received by EnumFontFamiliesExA. lfCharSet is an input
// to the enumerator. The callback compares elfScript instead.
struct FontRecord {
    std::string face, script;
    unsigned type, charset;
};

std::vector<FontRecord> systemFonts(unsigned charset);

struct Fonts {
    // CP932 full-width MS Gothic, Mincho, P Gothic, P Mincho.
    static constexpr std::array<const char*, 4> builtin{
        "\x82\x6c\x82\x72 \x83\x53\x83\x56\x83\x62\x83\x4e",
        "\x82\x6c\x82\x72 \x96\xbe\x92\xa9",
        "\x82\x6c\x82\x72 \x82\x6f\x83\x53\x83\x56\x83\x62\x83\x4e",
        "\x82\x6c\x82\x72 \x82\x6f\x96\xbe\x92\xa9"};
    static constexpr std::size_t maximum = 4096;
    // Preserve the deterministic fixture host until a list is supplied.
    std::vector<std::string> names{"Face0", "Face1", "Face2", "Face3",
                                   "Face4", "Face5", "Face6", "Face7"};
    std::array<std::string, 4> special{"Face2", "Face3", "Absent4", "Absent5"};
    std::string requested;
    std::vector<unsigned> accepted, growth;
    bool catalog = false;

    // RVA 0x43B20. Keep duplicates, including alternate styles of a family.
    void enumerate(const std::vector<FontRecord>& records) {
        check(records.size() <= maximum, "font callback limit");
        catalog = true;
        names.clear();
        growth.clear();
        accepted.clear();
        std::copy(builtin.begin(), builtin.end(), special.begin());
        unsigned capacity = 0;
        for (unsigned i = 0; i < records.size(); ++i) {
            const auto& f = records[i];
            check(f.face.size() < 32 && f.script.size() < 32 && f.charset <= 255 &&
                  f.face.find('\0') == std::string::npos && f.script.find('\0') == std::string::npos,
                  "invalid font record");
            if (!(f.type & 4) || (!f.face.empty() && f.face.front() == '@') ||
                f.script != "\x93\xfa\x96\x7b\x8c\xea") continue;
            if (names.size() == capacity) {
                capacity += std::max(1u, capacity / 2);
                growth.push_back(capacity);
            }
            names.push_back(f.face);
            accepted.push_back(i);
        }
        requested = special[0];
    }

    int find(const std::string& face) const {
        const auto it = std::find(names.begin(), names.end(), face);
        return it == names.end() ? -1 : int(it - names.begin());
    }
    int lookup() const {
        const int i = find(requested);
        return i >= 0 ? i : std::max(0, find(special[0]));
    }
    const std::string& name(int id) const {
        if (id >= 0) {
            check(unsigned(id) < names.size(), "absent font index");
            return names[id];
        }
        return special[id >= -5 && id <= -2 ? -id-2 : 0];
    }
    int select(int id) {
        requested = name(id);
        return lookup();
    }
    // Text::Layout resolves -1 again at each format marker, even on repaint.
    const std::string& resolve(int id) const { return id == -1 ? requested : name(id); }
    int label(const std::string& face) const {
        for (int i = 0; i < 4; ++i) if (special[i] == face) return -2-i;
        return find(face); // -1 denotes a requested name absent from the list
    }
};
} // namespace fvp
