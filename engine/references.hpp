#pragma once
#include "vm.hpp"
#include <ostream>
#include <type_traits>
#include <utility>

namespace fvp {
// Sparse, numeric view of the two pools. Report all non-default entries,
// including old probe positions and nonzero deltas on currently free IDs.
// Text bytes and host pointers stay out of this diagnostic.
struct ReferenceReport {
    std::ostream& out;
    unsigned rows = 0;
    static constexpr unsigned limit = 1u << 23;

    void entry(bool& first) {
        check(++rows <= limit, "reference report entry limit");
        if (!std::exchange(first, false)) out << ',';
    }
    template<class T, std::size_t N>
    void pool(const Pool<T,N>& p) {
        out << "{\"used\":" << p.used << ",\"order\":[";
        bool first = true;
        for (unsigned i = 0; i < N; ++i) {
            if (p.available[i] == i) continue;
            entry(first);
            out << '[' << i << ',' << p.available[i] << ']';
        }
        out << "],\"refs\":[";
        first = true;
        for (unsigned i = 0; i < N; ++i) {
            if (!p.refs[i]) continue;
            entry(first);
            out << '[' << i << ',' << p.refs[i] << ']';
        }
        out << "],\"ledger\":[";
        first = true;
        for (unsigned t = 0; t < p.ledger.size(); ++t) {
            for (unsigned i = 0; i < N; ++i) {
                if (!p.ledger[t][i]) continue;
                entry(first);
                out << '[' << t << ',' << i << ',' << signed16(p.ledger[t][i]) << ']';
            }
        }
        out << "],\"objects\":[";
        first = true;
        for (unsigned i = 0; i < N; ++i) {
            const auto& obj = p.objects[i];
            if constexpr (std::is_same_v<T, Table>) {
                if (!obj.capacity && !obj.probe && obj.cells.empty()) continue;
                entry(first);
                out << '[' << i << ',' << obj.capacity << ',' << obj.probe << ",[";
                bool initial = true;
                for (const auto& cell : obj.cells) {
                    entry(initial);
                    out << '[' << cell.key << ',' << cell.value.tagWord() << ','
                        << cell.value.bits << ']';
                }
                out << "]]";
            } else {
                if (obj.empty()) continue;
                entry(first);
                out << '[' << i << ',' << obj.size() << ']';
            }
        }
        out << "]}";
    }
    void append(const Vm& vm) {
        const auto& values = vm.values;
        out << ",\"references\":{\"strings\":";
        pool(values.strings);
        out << ",\"tables\":";
        pool(values.tables);
        out << ",\"globals\":[";
        bool first = true;
        for (unsigned i = 0; i < vm.globals.size(); ++i) {
            const auto v = vm.globals[i];
            if (!v.tagWord() && !v.bits) continue;
            entry(first);
            out << '[' << i << ',' << v.tagWord() << ',' << v.bits << ']';
        }
        out << "],\"words\":[";
        first = true;
        for (unsigned t = 0; t < vm.threads.size(); ++t) {
            const auto& thread = vm.threads[t];
            for (unsigned i = 0; i <= thread.stack.size(); ++i) {
                const auto v = i == thread.stack.size() ? thread.result : thread.stack[i];
                if (!v.tagWord() && !v.bits) continue;
                entry(first);
                out << '[' << t << ',' << i << ',' << v.tagWord() << ',' << v.bits << ']';
            }
        }
        out << "]}";
    }
};
} // namespace fvp
