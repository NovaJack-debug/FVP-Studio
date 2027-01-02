#pragma once
#include "value.hpp"
#include "mask.hpp"
#include "graph_updates.hpp"
#include "snow.hpp"
#include <cstddef>

namespace fvp {
// Reconstruct the selection step before CreateDevice. The caller supplies
// successful X8R8G8B8 enumeration results. There is no physical screen here.
struct Presentation {
    Size canvas{};
    unsigned examined = 0;
    bool matched = false;
    int request = 0;
    bool option80 = false;

    void select(Size wanted, const std::vector<Size>& available) {
        canvas = wanted;
        examined = 0;
        matched = false;
        for (const Size candidate : available) {
            ++examined;
            if (candidate.width == wanted.width && candidate.height == wanted.height) {
                matched = true;
                break;
            }
        }
    }
    Value windowMode(Value operation) {
        if (!withinMode(operation)) return {};
        const int n = operation.integer();
        switch (n) {
        case -1:
            if (matched) request = 2;
            return Value::integer(matched ? -1 : 1);
        case 0: case 1:
            request = n;
            return Value::integer(n);
        case 2:
            return Value::integer(request == 2 ? -1 : request == 3 ? -2 : request);
        case 3: return Value::boolean(matched);
        case 4: option80 = true; break;
        case 5: option80 = false; break;
        case 6: return Value::boolean(option80);
        }
        return {};
    }
private:
    static bool withinMode(Value op) {
        return op.is(Tag::Int) && op.integer() >= -1 && op.integer() <= 6;
    }
};

// Offsets are relative to one 0x34-byte primitive under Engine + 0x61dd64.
// Unnamed fields are preserved as holes. No native address is dereferenced.
struct Primitive {
    std::uint32_t unknown00 = 0;
    Byte kind = 0, draw = 0, flags = 0, alpha = 0, blend = 0, motionPaused = 0;
    std::int16_t parent = -1, link0c = -1, previous = 0, next = 0;
    std::int16_t z = 0, x = 0, y = 0, width = 0, height = 0;
    std::int16_t u = 0, v = 0, opX = 0, opY = 0, angle = 0, scaleX = 1000, scaleY = 1000;
    std::int16_t first = 0, last = 0, resource = 0, tile = 0, text = 0;
};
static_assert(sizeof(Primitive) == 0x34 && offsetof(Primitive, x) == 0x14 &&
              offsetof(Primitive, resource) == 0x2e && offsetof(Primitive, text) == 0x32);

// Logical observations, not a binary overlay of the entire text renderer.
struct TextState {
    int font = 0, size = 0, rubyFont = 0, rubySize = 0;
    int outline = 0, rubyOutline = 0, shadow = 0;
    std::uint32_t color = 0, edgeColor = 0, shadowColor = 0;
    int featureA = 0, featureB = 0, featureC = 0;
    int spaceX = 0, spaceY = 0, field5ac = 0, field5ae = 0, field5b0 = 0, field5b4 = 0;
    int skip = 0, pause = 0, speed = 0, x = 0, y = 0;
    int width = 0, height = 0, lastPrintBytes = 0;
    bool allocated = false;
    bool pending = false, fast = false;
    int waitMode = 0;
    unsigned redraws = 0;
    unsigned revision = 0;
    std::vector<std::uint16_t> suspendChars;
};

inline void assignIf(int& target, Value source, int low, int high) {
    if (within(source, low, high)) target = source.integer();
}

// Engine+0x100FDC. Model a single frame after a scripted Dissolve.
// A text argument represents a caller-supplied, matching type-3 mask.
struct Dissolve {
    int kind = 0, color = 1, duration = 0, elapsed = 0;
    int x = 0, y = 0, width = 0, height = 0;
    bool rectangle = false;
    void start(const Value* a, Size s) {
        if (!within(a[0], 1, 300000)) return;
        duration = a[0].integer();
        elapsed = 0;
        if (within(a[1], 1, 255)) {
            kind = 3;
            color = a[1].integer();
            rectangle = true;
            x = y = 0;
            width = s.width;
            height = s.height;
            // RVAs 0x3A0BC and 0x3A0CC both store X, in that order.
            if (a[3].is(Tag::Int)) x = signed16(a[3].bits);
            if (a[4].is(Tag::Int)) x = signed16(a[4].bits);
            if (a[5].is(Tag::Int)) width = signed16(a[5].bits);
            if (a[6].is(Tag::Int)) height = signed16(a[6].bits);
        } else if (a[1].text()) {
            kind = a[2].is(Tag::True) ? 5 : 4;
        } else {
            kind = 2;
        }
    }
    void advance(int ticks) {
        check(ticks >= -300000 && ticks <= 300000, "unsupported frame delta");
        if (kind <= 1) return;
        elapsed += ticks;
        if (ticks < 0 || elapsed >= duration) kind = kind == 3 ? 1 : 0;
    }
};

struct Display {
    // Constructor fields plus the group and palette part of Engine::InitLayers.
    std::array<Primitive, 4096> primitives{};
    std::array<TextState, 32> text{};
    std::array<std::uint32_t, 256> palette{};
    std::uint32_t systemColor = 0; // computed for tile -1, never serialized into the palette
    int fontCount = 8; // default fixture count, replaced during enumeration
    int selectedFont = 0;
    Presentation presentation;
    Size thumbnail{96, 72};
    enum class Capture { Resize, Thumbnail, Mask, Graphic };
    struct CaptureRequest {
        Capture type;
        Size size;
        MaskRef plane{};
        GraphUpdate graph{};
    };
    std::vector<CaptureRequest> requests;
    GraphCapture graphCapture = GraphCapture::Off;
    std::size_t pendingPixels = 0;
    void queueGraph(GraphAction action, int slot, unsigned revision, Size size = {},
                    const GraphPixels* source = nullptr, GraphUpdate::Region patch = {},
                    bool single = false) {
        if (graphCapture == GraphCapture::Off) return;
        check(requests.size() < 16384, "too many drawing requests");
        GraphUpdate graph{action, slot, revision, size};
        graph.patch = patch;
        graph.single = single;
        if (source) {
            if (graphCapture == GraphCapture::Pixels) {
                pendingPixels += source->size();
                check(pendingPixels <= (32u << 20), "Graph snapshot budget");
            }
            graph.record(graphCapture, *source);
        }
        requests.push_back({Capture::Graphic, {}, {}, std::move(graph)});
    }
    void queueText(GraphAction action, int slot, const GraphPixels* pixels = nullptr,
                   GraphUpdate::Region area = {}) {
        const auto& layer = text.at(slot);
        queueGraph(action, 4096+slot, layer.revision, {layer.width, layer.height}, pixels, area, true);
    }
    void clearRequests() {
        requests.clear();
        pendingPixels = 0;
    }
    void queueMask(MaskRef plane = {}) {
        // Preserve dispatch order relative to SaveThumbSize and SaveCreate.
        std::size_t pixels = plane ? plane->alpha.size() : 0, count = 1;
        for (const auto& item : requests) {
            if (item.type != Capture::Mask) continue;
            ++count;
            if (item.plane) pixels += item.plane->alpha.size();
        }
        check(count <= 128 && pixels <= (64u << 20), "too many pending transition masks");
        requests.push_back({Capture::Mask, {}, std::move(plane)});
    }
    int exitGroup = 0;
    std::array<int, 3> camera{};
    Dissolve dissolve{};
    std::array<Snow, 2> snow;
    bool devicePrecision = false; // x87 precision after the 0x24 D3D9 CreateDevice

    Display() {
        palette[1] = 0xff000000u;
        palette[2] = 0xffffffffu;
        changeKind(primitives[0], 1);
        primitives[0].next = -1;
    }

    void colorSet(const Value* a) {
        if (!within(a[0], 0, 255)) return;
        auto& color = palette[a[0].bits];
        constexpr unsigned shift[] = {16, 8, 0, 24}; // RGBA arguments -> packed ARGB
        for (unsigned c = 0; c < 4; ++c) {
            if (!a[c + 1].is(Tag::Int)) continue;
            const unsigned offset = shift[c];
            color = (color & ~(255u << offset)) | ((a[c + 1].bits & 255u) << offset);
        }
    }

    Primitive& node(int id) {
        check(id >= 0 && id < int(primitives.size()), "invalid primitive index");
        return primitives[unsigned(id)];
    }
    void unlink(int id) {
        auto& child = node(id);
        if (child.parent == -1) return;
        auto& group = node(child.parent);
        if (child.previous == -1) group.first = child.next;
        else node(child.previous).next = child.next;
        if (child.next == -1) group.last = child.previous;
        else node(child.next).previous = child.previous;
        // The native unlink leaves the old sibling indices in the detached record.
        child.flags |= 0x40;
        child.parent = -1;
    }
    void changeKind(Primitive& p, Byte kind) {
        if (p.kind != kind) {
            if (p.kind == 1) {
                int n = 0;
                for (int id = p.first; id != -1; id = node(id).next) {
                    check(++n <= 4096, "group chain cycle");
                    unlink(id);
                }
            }
            p.kind = kind;
            p.draw = 1;
            if (kind == 1) {
                p.first = p.last = -1;
                p.x = p.y = 0;
            }
        }
        p.flags |= 0x40;
        p.link0c = -1;
    }
    void group(Api api, const Value* a) {
        if (api == Api::PrimExitGroup) {
            if (within(a[0], 0, 4095)) exitGroup = a[0].integer();
            return;
        }
        if (!within(a[0], 1, 4095)) return;
        const auto id = std::int16_t(a[0].bits);
        if (api == Api::PrimGroupOut) return unlink(id);
        const bool append = api == Api::PrimGroupIn;
        if (!within(a[1], append ? 0 : 1, 4095)) return;
        const auto anchor = std::int16_t(a[1].bits);
        auto& other = node(anchor);
        auto& child = node(id);
        if (append) changeKind(other, 1);
        unlink(id);
        if (append) {
            child.parent = anchor;
            child.next = -1;
            child.previous = other.first == -1 ? -1 : other.last;
            if (other.first == -1) other.first = id;
            else node(other.last).next = id;
            other.last = id;
        } else {
            if (other.parent == -1) return;
            child.parent = other.parent;
            child.previous = anchor;
            child.next = other.next;
            other.next = id;
            if (child.next == -1) node(other.parent).last = id;
            // A middle insertion at RVA 0x38e8c leaves successor.previous unchanged.
        }
        child.flags |= 0x40;
    }

    // Engine::DrawLayers traverses the normal root and an optional second root.
    // Bounded work, including linked redirects, for malformed input graphs.
    template<class Draw, class Between>
    void walk(Draw&& draw, Between&& between) {
        int budget = 32768;
        auto visit = [&](auto&& self, int id, int x, int y, unsigned depth) -> void {
            check(depth < 128, "too many nested groups");
            Primitive* p = &node(id);
            while (p->draw) {
                check(--budget >= 0, "primitive traversal limit");
                if (p->link0c == -1) break;
                id = p->link0c;
                auto& redirect = node(id);
                redirect.x = p->x;
                redirect.y = p->y;
                redirect.alpha = p->alpha;
                p = &redirect;
            }
            if (!p->draw) return;
            if (p->kind == 1) {
                for (int i = p->first; i != -1; i = node(i).next) {
                    check(--budget >= 0, "sibling traversal limit");
                    self(self, i, x + p->x, y + p->y, depth + 1);
                }
            } else if (p->kind == 2 || p->kind == 4 || p->kind == 5 || p->kind == 7) {
                draw(id, *p, x, y);
            }
        };
        visit(visit, 0, 0, 0, 0);
        between();
        if (exitGroup) visit(visit, exitGroup, 0, 0, 0);
    }
    static void setPair(std::int16_t& x, std::int16_t& y, const Value* a) {
        if (a[0].is(Tag::Int)) x = std::int16_t(signed16(a[0].bits));
        if (a[1].is(Tag::Int)) y = std::int16_t(signed16(a[1].bits));
    }

    void setPrimitive(Api api, const Value* a) {
        const bool allowZero = api == Api::PrimSetDraw || api == Api::PrimSetBlend;
        if (!within(a[0], allowZero ? 0 : 1, 4095)) return;
        Primitive& p = primitives[a[0].bits];
        switch (api) {
        case Api::PrimSetNull:
            changeKind(p, 0);
            return;
        case Api::PrimSetSprt:
        case Api::PrimSetSnow: {
            const bool sprite = api == Api::PrimSetSprt;
            if (!within(a[1], sprite ? -2 : 0, sprite ? 4095 : 1)) return;
            changeKind(p, sprite ? 4 : 7);
            p.flags = 0;
            p.resource = std::int16_t(a[1].integer());
            p.x = p.y = p.u = p.v = p.width = p.height = p.opX = p.opY = p.angle = 0;
            p.scaleX = p.scaleY = p.z = 1000;
            p.alpha = 255;
            p.blend = 0;
            setPair(p.x, p.y, a + 2);
            return;
        }
        case Api::PrimSetText:
            changeKind(p, 5);
            p.flags &= 0xfe;
            p.x = p.y = 0;
            p.alpha = 255;
            p.blend = 0;
            p.text = within(a[1], 0, 31) ? std::int16_t(a[1].integer()) : 0;
            setPair(p.x, p.y, a + 2);
            return;
        case Api::PrimSetTile:
            changeKind(p, 2);
            p.x = p.y = p.width = p.height = 0;
            p.alpha = 255;
            p.blend = 0;
            p.tile = within(a[1], -1, 255) ? std::int16_t(a[1].integer()) : 255;
            setPair(p.x, p.y, a + 2);
            setPair(p.width, p.height, a + 4);
            return;
        case Api::PrimSetDraw:
            if (within(a[1], 0, 1)) p.draw = Byte(a[1].bits);
            return;
        case Api::PrimSetBlend:
            if (within(a[1], 0, 1)) p.blend = Byte(a[1].bits);
            return;
        case Api::PrimSetAlpha:
            if (within(a[1], 0, 255)) p.alpha = Byte(a[1].bits);
            return;
        case Api::PrimSetXY:
            setPair(p.x, p.y, a + 1);
            break;
        case Api::PrimSetWH:
        case Api::PrimSetUV:
        case Api::PrimSetOP:
            if (api != Api::PrimSetWH && p.kind != 4) return;
            if (a[1].is(Tag::Int) || a[2].is(Tag::Int))
                p.flags |= api == Api::PrimSetOP ? 2 : 1;
            if (api == Api::PrimSetWH) setPair(p.width, p.height, a + 1);
            if (api == Api::PrimSetUV) setPair(p.u, p.v, a + 1);
            if (api == Api::PrimSetOP) setPair(p.opX, p.opY, a + 1);
            break;
        case Api::PrimSetZ:
            if (a[1].is(Tag::Int)) {
                p.z = std::int16_t(std::clamp(a[1].integer(), 100, 10000));
                p.flags |= 4;
            } else if (!a[1].is(Tag::True)) {
                p.flags &= 0xfb;
            }
            break;
        case Api::PrimSetRS:
        case Api::PrimSetRS2: {
            if (a[1].is(Tag::Int)) {
                p.angle = std::int16_t((a[1].integer() % 3600 + 3600) % 3600);
                p.flags |= 0x40;
            }
            auto scale = [&](std::int16_t& out, Value in) {
                if (!in.is(Tag::Int)) return;
                out = std::int16_t(std::clamp(in.integer(), 100, 10000));
                p.flags |= 0x40;
            };
            scale(p.scaleX, a[2]);
            scale(p.scaleY, a[api == Api::PrimSetRS ? 2 : 3]);
            return;
        }
        default: throw std::runtime_error("unmodelled primitive API");
        }
        p.flags |= 0x40;
    }

    Value setText(Api api, const Value* a) {
        if (!within(a[0], 0, 31)) return {};
        auto& t = text[a[0].bits];
        switch (api) {
        case Api::TextBuff: {
            const int w = a[1].is(Tag::Int) && a[1].integer() >= 0 ? a[1].integer() : 8;
            const int h = a[2].is(Tag::Int) && a[2].integer() >= 0 ? a[2].integer() : 8;
            check(w <= 1024 && h <= 1024, "TextBuff exceeds original 1024 per-axis limit");
            // Configure the slot here. Typesetting handles the CPU-side pixels.
            t.width = w;
            t.height = h;
            t.allocated = true;
            ++t.revision;
            // 0x430EDB allocates and clears the embedded Graph synchronously.
            // Text::Clear clears it a second time before TextBuff returns.
            queueText(GraphAction::TextAllocate, a[0].integer());
            t.font = t.rubyFont = -2;
            t.size = 16;
            t.rubySize = 12;
            t.outline = t.rubyOutline = t.shadow = 0;
            t.color = palette[1];
            t.edgeColor = t.shadowColor = palette[0];
            t.spaceX = t.spaceY = t.field5ac = t.field5ae = t.field5b0 = t.field5b4 = 0;
            t.featureA = t.featureB = t.featureC = t.speed = t.x = t.y = 0;
            break;
        }
        case Api::TextClear:
            if (t.allocated) {
                t.x = t.field5ac;
                t.y = 0;
            }
            for (unsigned i = 1; i < primitives.size(); ++i) {
                auto& p = primitives[i];
                if (p.kind == 5 && p.text == a[0].integer()) p.flags |= 0x40;
            }
            break;
        case Api::TextColor:
            if (within(a[1], 0, 255)) t.color = palette[a[1].bits];
            if (within(a[2], 0, 255)) t.edgeColor = palette[a[2].bits];
            if (within(a[3], 0, 255)) t.shadowColor = palette[a[3].bits];
            break;
        case Api::TextSize:
            assignIf(t.size, a[1], 12, 64);
            assignIf(t.rubySize, a[2], 8, 32);
            break;
        case Api::TextFont:
            if (within(a[1], -5, fontCount - 1)) t.font = signed16(a[1].bits);
            if (within(a[2], -5, fontCount - 1)) t.rubyFont = signed8(a[2].bits);
            break;
        case Api::TextOutSize:
            assignIf(t.outline, a[1], 0, 12);
            assignIf(t.rubyOutline, a[2], 0, 8);
            break;
        case Api::TextShadowDist:
            t.shadow = a[1].is(Tag::Int) ? std::clamp(a[1].integer(), 0, 12) : 0;
            break;
        case Api::TextFunction:
            assignIf(t.featureA, a[1], 0, 1);
            assignIf(t.featureB, a[2], 0, 2);
            assignIf(t.featureC, a[3], 0, 2);
            break;
        case Api::TextPos:
            if (a[1].is(Tag::Int)) t.x = signed16(a[1].bits);
            if (a[2].is(Tag::Int)) t.y = signed16(a[2].bits);
            break;
        case Api::TextFormat:
        case Api::TextSpace:
            assignIf(t.spaceX, a[1], -32, 32);
            assignIf(t.spaceY, a[2], -32, 32);
            if (api == Api::TextFormat) {
                assignIf(t.field5ae, a[3], 0, 64);
                if (within(a[4], 0, 64)) {
                    t.field5ac = a[4].integer();
                    t.x = std::max(t.x, t.field5ac);
                }
                assignIf(t.field5b4, a[5], -16, 16);
                assignIf(t.field5b0, a[6], -16, 16);
            }
            break;
        case Api::TextSpeed: assignIf(t.speed, a[1], -1, 300000); break;
        case Api::TextSkip: assignIf(t.skip, a[1], 0, 3); break;
        case Api::TextPause:
            if (a[1].is(Tag::Nil)) return Value::integer(t.pause);
            assignIf(t.pause, a[1], 0, 1);
            break;
        default: throw std::runtime_error("unmodelled text API");
        }
        return {};
    }
};
} // namespace fvp
