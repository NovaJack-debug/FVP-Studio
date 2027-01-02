#pragma once
#include "entrypoints.hpp"

namespace fvp {
// Match instruction ordinals across two independently validated HCB layouts.
// The only operands that may be changed are unambiguous i32 ThreadStart
// destinations which fail the destination script's function-entry test.
struct ThreadPair {
    struct Fix {
        Address site, push, slot, old, referenceSite, reference, mapped, ordinal;
        std::string_view status;
        unsigned args, locals;
    };
    struct Count {
        unsigned instructions, functions;
        void write(std::ostream& out) const {
            out << "{\"instructions\":" << instructions << ",\"functions\":" << functions << '}';
        }
    };
    Count size{}, before{}, after{};
    unsigned strings = 0, changed = 0, calls = 0, jumps = 0, tests = 0, moved = 0;
    unsigned starts = 0, movedStarts = 0;
    std::vector<Fix> fixes;

    static std::vector<Address> offsets(const Program& p) {
        std::vector<Address> x;
        x.reserve(p.instructionCount+1);
        for (Address at=4; at<p.end; at=p.next(at)) x.push_back(at);
        x.push_back(p.end);
        return x;
    }
    static Address ordinal(const std::vector<Address>& x, Address address) {
        auto i = std::lower_bound(x.begin(),x.end(),address);
        check(i!=x.end() && *i==address,"missing instruction boundary");
        return Address(i-x.begin());
    }

    ThreadPair(Program& p, const Program& ref) {
        check(p.mode==ref.mode && p.reserved==ref.reserved && p.globals==ref.globals &&
              p.transient==ref.transient && p.imports==ref.imports,"different script header");
        check(p.declarations.empty() && ref.declarations.empty(),"unsupported extension table");
        check(p.instructionCount==ref.instructionCount && p.instructionCount<=(8u<<20),
              "different or excessive instruction count");
        size={p.instructionCount,p.functionCount};
        const auto x=offsets(p), y=offsets(ref);
        check(ordinal(x,p.entry)==ordinal(y,ref.entry),"different entry");
        const ThreadMap left(p), right(ref);
        for (Address i=0; i<size.instructions; ++i) {
            const auto a=x[i], b=y[i];
            const auto op=Op(p.bytes[a]);
            check(op==Op(ref.bytes[b]),"different opcode");
            if (op==Op::Call || op==Op::Jmp || op==Op::Jz) {
                const auto dst=p.u32(a+1), src=ref.u32(b+1);
                check(y[ordinal(x,dst)]==src,"different control flow");
                if (op==Op::Call) ++calls;
                else if (op==Op::Jmp) ++jumps;
                else ++tests;
                moved += dst!=src;
                continue;
            }
            if (op==Op::I32) {
                auto l=left.sites.find(x[i+1]);
                if (l!=left.sites.end()) {
                    const auto r=right.sites.find(y[i+1]);
                    const auto& s=l->second;
                    check(r!=right.sites.end() && r->second.status=="entry" &&
                          s.slot==r->second.slot && (s.status=="entry" || s.status=="instruction" ||
                          s.status=="interior"),"unconfirmed thread pair");
                    const auto target=Address(*r->second.target);
                    const auto index=ordinal(y,target);
                    const auto mapped=x[index];
                    check(p.startsFunction(mapped),"expected mapped function");
                    if (s.status=="entry") {
                        check(mapped==Address(*s.target),"conflicting valid thread");
                    } else {
                        fixes.push_back({l->first,a,Address(*s.slot),Address(*s.target),r->first,
                                         target,mapped,index,s.status,p.bytes[mapped+1],p.bytes[mapped+2]});
                    }
                    ++starts;
                    movedStarts += mapped!=target;
                    continue;
                }
            }
            const bool same=std::equal(p.bytes.begin()+a+1,p.bytes.begin()+x[i+1],
                                       ref.bytes.begin()+b+1,ref.bytes.begin()+y[i+1]);
            if (op==Op::Str) {
                ++strings;
                changed += !same;
            } else check(same,"different operand");
        }
        check(starts==left.sites.size() && starts==right.sites.size(),"unsupported thread source");
        // Check the proposed graph before touching even the in-memory copy.
        const auto previous=left.visit(true);
        before={previous.total,previous.functions};
        ThreadMap updated=left;
        for (const auto& fix : fixes) {
            auto& s=updated.sites.at(fix.site);
            s.status="entry";
            s.target=std::int32_t(fix.mapped);
        }
        const auto current=updated.visit(true), expected=right.visit(true);
        after={current.total,current.functions};
        for (Address i=0; i<size.instructions; ++i)
            check(current.seen[x[i]]==expected.seen[y[i]],"different reachable instructions");
        for (const auto& fix : fixes)
            for (unsigned i=0; i<4; ++i) p.bytes[fix.push+1+i]=Byte(fix.mapped>>(i*8));
    }
    void write(std::ostream& out) const {
        out << "{\"instructions\":" << size.instructions << ",\"functions\":" << size.functions
            << ",\"strings\":" << strings << ",\"changed_strings\":" << changed
            << ",\"controls\":{\"call\":" << calls << ",\"jmp\":" << jumps
            << ",\"jz\":" << tests << ",\"moved\":" << moved << "},\"starts\":" << starts
            << ",\"moved_starts\":" << movedStarts << ",\"fixes\":[";
        bool first=true;
        for (const auto& f : fixes) {
            out << (std::exchange(first,false) ? "" : ",") << "{\"at\":" << f.site
                << ",\"push\":" << f.push << ",\"slot\":" << f.slot << ",\"old\":" << f.old
                << ",\"status\":\"" << f.status << "\",\"reference_at\":" << f.referenceSite
                << ",\"reference\":" << f.reference << ",\"mapped\":" << f.mapped
                << ",\"ordinal\":" << f.ordinal << ",\"args\":" << f.args
                << ",\"locals\":" << f.locals << '}';
        }
        out << "],\"before\":";
        before.write(out);
        out << ",\"after\":";
        after.write(out);
        out << "}\n";
    }
};
} // namespace fvp
