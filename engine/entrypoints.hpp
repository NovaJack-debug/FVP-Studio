#pragma once
#include "program.hpp"
#include <map>
#include <optional>
#include <ostream>
#include <set>

namespace fvp {
// Static HCB control flow, independently checked against tools/entrypoints.py.
// This reader never starts a VM. Only unambiguous pairs of integer pushes
// to a registered ThreadStart can contribute a new traversal edge.
class ThreadMap {
    friend struct ThreadPair;
    friend struct ThreadRoutes;
    using Maybe = std::optional<std::int32_t>;
    struct Site {
        Address owner;
        Maybe slot, target;
        std::string_view status;
    };
    struct Coverage {
        std::vector<bool> seen;
        unsigned total = 0, functions = 0;
        void write(std::ostream& out) const {
            out << "{\"instructions\":" << total << ",\"functions\":" << functions << '}';
        }
    };
    const Program& p;
    std::map<Address, Site> sites;

    Maybe integer(Address a) const {
        if (!a) return {};
        switch (Op(p.bytes[a])) {
        case Op::I8: return signed8(p.bytes[a+1]);
        case Op::I16: return signed16(p.u16(a+1));
        case Op::I32: {
            const auto word = p.u32(a+1);
            return word < 0x80000000u ? int(word) : -1-int(~word);
        }
        default: return {};
        }
    }
    bool literal(Address a) const {
        if (!a) return false;
        const auto op = Op(p.bytes[a]);
        return op == Op::Nil || op == Op::True || op == Op::Str || op == Op::F32;
    }
    Site identify(Address owner, Address a, Address b, bool merged) const {
        if (merged) return {owner, {}, {}, "merged"};
        Site site{owner, integer(a), integer(b), "dynamic"};
        if (literal(b)) site.status = "ignored";
        else if (!site.target) site.slot.reset();
        else if (literal(a) || (site.slot && (*site.slot < 0 || *site.slot >= 32))) site.status = "ignored";
        else if (site.slot) {
            const Address pc = Address(*site.target);
            if (pc < 4 || pc >= p.end) site.status = "outside";
            else if (!p.boundary[pc]) site.status = "interior";
            else site.status = p.startsFunction(pc) ? "entry" : "instruction";
        }
        return site;
    }

    Coverage visit(bool includeThreads) const {
        Coverage report{std::vector<bool>(p.end)};
        std::vector<Address> todo{p.entry};
        while (!todo.empty()) {
            const Address at = todo.back();
            todo.pop_back();
            if (at >= p.end || report.seen[at]) continue;
            report.seen[at] = true;
            ++report.total;
            const auto op = Op(p.bytes[at]);
            if (op == Op::Init) ++report.functions;
            if (op == Op::Call || op == Op::Jz || op == Op::Jmp) todo.push_back(p.u32(at + 1));
            if (op != Op::Ret && op != Op::Retv && op != Op::Jmp) todo.push_back(p.next(at));
            if (includeThreads && op == Op::Sys) {
                const auto it = sites.find(at);
                if (it != sites.end() && it->second.status == "entry")
                    todo.push_back(Address(*it->second.target));
            }
        }
        return report;
    }

public:
    explicit ThreadMap(const Program& program) : p(program) {
        std::vector<bool> joined(p.end);
        for (Address at = 4; at < p.end; at = p.next(at)) {
            const auto op = Op(p.bytes[at]);
            if (op == Op::Jmp || op == Op::Jz) joined[p.u32(at+1)] = true;
        }
        Address owner = 0, a = 0, b = 0;
        for (Address at = 4; at < p.end; at = p.next(at)) {
            const auto op = Op(p.bytes[at]);
            if (op == Op::Init) owner = at;
            if (op == Op::Sys && p.syscall(p.u16(at+1)).api == Api::ThreadStart)
                sites.emplace(at, identify(owner, a, b, joined[b] || joined[at]));
            a = b;
            b = at;
        }
    }

    void write(std::ostream& out) const {
        const auto direct = visit(false), full = visit(true);
        std::set<Address> targets;
        std::map<std::string_view, unsigned> counts, reached;
        out << "{\"sites\":[";
        bool first = true;
        const auto number = [&](Maybe v) {
            if (v) out << *v;
            else out << "null";
        };
        for (const auto& [at, site] : sites) {
            const auto reach = direct.seen[at] ? "direct" : full.seen[at] ? "thread" : "unreached";
            ++counts[site.status];
            ++reached[reach];
            if (site.status == "entry") targets.insert(Address(*site.target));
            out << (std::exchange(first, false) ? "" : ",") << "{\"at\":" << at << ",\"owner\":";
            if (site.owner) out << site.owner;
            else out << "null";
            out << ",\"slot\":";
            number(site.slot);
            out << ",\"target\":";
            number(site.target);
            out << ",\"status\":\"" << site.status << "\",\"reach\":\"" << reach << '"';
            if (site.status == "instruction" || site.status == "interior") {
                const Address target = Address(*site.target);
                Address start = target;
                while (!p.boundary[start]) --start;
                out << ",\"container\":\"" << instructions[p.bytes[start]].name << "\",\"delta\":"
                    << (target - start);
            }
            out << '}';
        }
        const auto histogram = [&](const auto& map) {
            out << '{';
            bool initial = true;
            for (const auto& [key, n] : map)
                out << (std::exchange(initial, false) ? "" : ",") << '"' << key << "\":" << n;
            out << '}';
        };
        out << "],\"summary\":{\"sites\":" << sites.size() << ",\"unique_targets\":" << targets.size()
            << ",\"status\":";
        histogram(counts);
        out << ",\"reach\":";
        histogram(reached);
        out << ",\"direct\":";
        direct.write(out);
        out << ",\"with_threads\":";
        full.write(out);
        out << "}}\n";
    }
};
} // namespace fvp
