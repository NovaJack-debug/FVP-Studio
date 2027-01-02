#pragma once
#include "entrypoints.hpp"

namespace fvp {
// Propagate a bit per possible executing slot from the real script entry.
// Normal calls carry their caller's bits. A statically known ThreadStart
// seeds exactly one slot at the destination. Branch conditions are unknown.
struct ThreadRoutes {
    using Mask = std::uint32_t;
    struct Incoming {
        unsigned entry=0, call=0, jump=0, flow=0, thread=0, literal=0;
        bool empty() const { return !entry && !call && !jump && !flow && !thread && !literal; }
        void write(std::ostream& out) const {
            out << "{\"entry\":" << entry << ",\"call\":" << call << ",\"jump\":" << jump
                << ",\"flow\":" << flow << ",\"thread\":" << thread << ",\"literal\":" << literal << '}';
        }
    };
    struct Count {
        unsigned instructions=0, functions=0;
        std::set<Address> entries;
    };
    const Program& p;
    ThreadMap graph;
    std::map<Address,Incoming> inbound;
    std::array<Count,32> slots{};
    std::vector<Mask> reached;
    static Mask bit(unsigned n) { return Mask{1} << n; }

    explicit ThreadRoutes(const Program& program)
        : p(program), graph(program), reached(program.end) {
        std::set<Address> heads;
        for (const auto& item : graph.sites) {
            const auto& site = item.second;
            if (site.owner) inbound.try_emplace(site.owner);
        }
        bool flow = false;
        for (Address at=4; at<p.end; at=p.next(at)) {
            const auto op = Op(p.bytes[at]);
            if (op==Op::Init) {
                heads.insert(at);
                if (flow && inbound.count(at)) ++inbound.at(at).flow;
            }
            flow = op!=Op::Ret && op!=Op::Retv && op!=Op::Jmp;
        }
        const auto owner = [&](Address pc) -> Address {
            auto it = heads.upper_bound(pc);
            return it==heads.begin() ? 0 : *--it;
        };
        const auto first = owner(p.entry);
        if (inbound.count(first)) ++inbound.at(first).entry;
        Address inside = 0;
        for (Address at=4; at<p.end; at=p.next(at)) {
            const auto op = Op(p.bytes[at]);
            if (op==Op::Init) inside=at;
            else if (op==Op::Call) {
                const auto dest = p.u32(at+1);
                if (inbound.count(dest)) ++inbound.at(dest).call;
            } else if (op==Op::Jmp || op==Op::Jz) {
                const auto dest = p.u32(at+1), group = owner(dest);
                if ((group!=inside || group==dest) && inbound.count(group)) ++inbound.at(group).jump;
            } else if (auto v=graph.integer(at); v && *v>=4 && inbound.count(Address(*v))) {
                ++inbound.at(Address(*v)).literal;
            }
        }
        for (const auto& item : graph.sites) {
            const auto& site = item.second;
            if (site.status=="entry" && inbound.count(Address(*site.target)))
                ++inbound.at(Address(*site.target)).thread;
        }
        propagate();
    }

    void propagate() {
        std::vector<std::pair<Address,Mask>> work;
        slots[0].entries.insert(p.entry);
        work.emplace_back(p.entry,bit(0));
        while (!work.empty()) {
            auto [at,mask] = work.back();
            work.pop_back();
            while (at<p.end) {
                mask &= ~reached[at];
                if (!mask) break;
                reached[at] |= mask;
                const auto op = Op(p.bytes[at]);
                for (unsigned i=0; i<32; ++i) if (mask & bit(i)) {
                    ++slots[i].instructions;
                    slots[i].functions += op==Op::Init;
                }
                if (op==Op::Call || op==Op::Jz || op==Op::Jmp) work.emplace_back(p.u32(at+1),mask);
                if (op==Op::Sys) {
                    const auto it = graph.sites.find(at);
                    if (it!=graph.sites.end() && it->second.status=="entry") {
                        const unsigned slot = unsigned(*it->second.slot);
                        const Address dest = Address(*it->second.target);
                        if (slots[slot].entries.insert(dest).second) work.emplace_back(dest,bit(slot));
                    }
                }
                if (op==Op::Ret || op==Op::Retv || op==Op::Jmp) break;
                at = p.next(at);
            }
        }
    }

    void write(std::ostream& out) const {
        std::map<std::string_view,unsigned> reasons;
        std::set<Address> dormant;
        unsigned shared=0, same=0;
        bool first=true;
        out << "{\"sites\":[";
        for (const auto& [at,site] : graph.sites) {
            const auto mask = reached[at];
            const auto reason = mask ? "reachable" : !site.owner ? "outside_function"
                : reached[site.owner] ? "inside_reached_function"
                : inbound.at(site.owner).empty() ? "unreferenced_function" : "no_path_to_function";
            if (std::string_view(reason)=="unreferenced_function") dormant.insert(site.owner);
            const bool self = site.status=="entry" && (mask & bit(unsigned(*site.slot)));
            shared += (mask & (mask-1))!=0;
            same += self;
            ++reasons[reason];
            out << (std::exchange(first,false) ? "" : ",") << "{\"at\":" << at << ",\"owner\":";
            if (site.owner) out << site.owner;
            else out << "null";
            out << ",\"slot\":";
            if (site.slot) out << *site.slot;
            else out << "null";
            out << ",\"target\":";
            if (site.target) out << *site.target;
            else out << "null";
            out << ",\"status\":\"" << site.status << "\",\"sources\":[";
            bool start = true;
            for (unsigned i=0; i<32; ++i)
                if (mask & bit(i)) out << (std::exchange(start,false) ? "" : ",") << i;
            out << "],\"same_slot\":" << (self ? "true" : "false") << ",\"reason\":\""
                << reason << "\",\"incoming\":";
            if (site.owner) inbound.at(site.owner).write(out);
            else out << "null";
            out << '}';
        }
        out << "],\"summary\":{\"sites\":" << graph.sites.size() << ",\"reasons\":{";
        first=true;
        for (const auto& [why,n] : reasons)
            out << (std::exchange(first,false) ? "" : ",") << '"' << why << "\":" << n;
        out << "},\"shared\":" << shared << ",\"same_slot\":" << same
            << ",\"unreferenced_functions\":" << dormant.size() << ",\"slots\":{";
        first=true;
        for (unsigned i=0; i<32; ++i) {
            const auto& slot = slots[i];
            if (!slot.instructions) continue;
            out << (std::exchange(first,false) ? "" : ",") << '"' << i
                << "\":{\"instructions\":" << slot.instructions << ",\"functions\":" << slot.functions
                << ",\"entries\":" << slot.entries.size() << '}';
        }
        out << "}}}\n";
    }
};
} // namespace fvp
