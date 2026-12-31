#pragma once
#include "value.hpp"
#include <iomanip>
#include <locale>
#include <sstream>

namespace fvp {
// Pure data at the Win32 boundary. No paths are followed and no message is sent.
struct Platform {
    std::string projectFolder = "PROJECT", label, detail;
    int format = 0;
    unsigned messages = 0, questions = 0, closePosts = 0;
    bool confirmExit = false;
    bool hasPlacement = false;
    int windowLeft = 0, windowTop = 0;
    // GetSystemMetrics(7, 8, 4), supplied by the test host.
    std::array<int, 3> metrics{7, 11, 31};
    std::array<int, 4> normalRect(Size canvas) const {
        const auto add = [](int a, int b, int c, int d) {
            return Value{Tag::Int, std::uint32_t(a)+std::uint32_t(b)+2u*std::uint32_t(c)+std::uint32_t(d)}.integer();
        };
        return {windowLeft, windowTop, add(windowLeft, canvas.width, metrics[0], 0),
                add(windowTop, canvas.height, metrics[1], metrics[2])};
    }

    void diagnostic(const Value* a, const Values& values) {
        label = a[0].text() ? std::string(values.text(a[0])) : std::string{};
        const auto v = a[1];
        format = int(v.tag);
        switch (v.tag) {
        case Tag::Nil: detail = "false"; break;
        case Tag::True: detail = "true"; break;
        case Tag::Int: detail = std::to_string(v.integer()); break;
        case Tag::Float: {
            check(std::isfinite(v.floating()), "unsupported diagnostic number");
            std::ostringstream line;
            line.imbue(std::locale::classic());
            line << std::fixed << std::setprecision(6) << v.floating();
            detail = line.str();
            break;
        }
        case Tag::Literal: case Tag::String:
            format = 4; // both forms use the same quoted-string format
            detail = "\"" + std::string(values.text(v)) + "\"";
            break;
        case Tag::Table:
            detail = "[table]"; // normalized placeholder, never traverses the table
            break;
        }
        check(label.size() + detail.size() + 2 <= 4096, "diagnostic exceeds model limit");
        ++messages;
    }
};

inline std::uint32_t weightedBytes(std::string_view text) {
    std::uint32_t sum = 0, n = 0;
    for (unsigned char ch : text) sum += ++n * ch;
    return sum;
}
} // namespace fvp
