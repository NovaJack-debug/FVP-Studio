#pragma once
#include "controls.hpp"
#include <map>

namespace fvp {
// Explicit, in-memory test images at the boundary after archive decompression.
// Script strings are never opened as paths. Pixels are row-major ARGB words.
struct Image {
    std::string path; // original script name, never used as a host file path
    std::vector<Byte> source;
    std::vector<std::uint32_t> pixels;
    int width = 0, height = 0, x = 0, y = 0, pivotX = 0, pivotY = 0, type = 0, frames = 1;
    std::array<int, 3> color{100, 100, 100};

    bool single = false;
    explicit Image(Size size) : width(size.width), height(size.height), single(true) {
        check(width > 0 && height > 0 && width <= 4096 && height <= 4096, "blank graph dimensions");
        pixels.resize(std::size_t(width) * height);
    }

    // SaveData(13) creates a single, opaque texture with no backing NVSG.
    Image(Size size, const Byte* bgra) : Image(size) {
        for (auto& pixel : pixels) {
            pixel = bgra[0] | (bgra[1] << 8) | (bgra[2] << 16) | 0xff000000u;
            bgra += 4;
        }
    }

    explicit Image(std::vector<Byte> raw) : source(std::move(raw)) {
        check(source.size() >= 32 && source[0] == 'N' && source[1] == 'V'
              && source[2] == 'S' && source[3] == 'G', "expected a raw NVSG test card");
        const auto word = [&](unsigned off) {
            return signed16(unsigned(source[off]) | (unsigned(source[off+1]) << 8));
        };
        type = word(6);
        check(type >= 0 && type <= 2, "unsupported NVSG pixel type");
        width = word(8);
        height = word(10);
        check(width >= 1 && width <= 4096 && height >= 1 && height <= 4096, "NVSG dimensions");
        if (type == 2) frames = word(20);
        check(frames > 0 && frames <= 256, "unsupported NVSG frame count");
        const auto required = std::uint64_t(width) * height * frames * (type ? 4 : 3);
        check(source.size() == 32 + required, "NVSG pixel length");
        x = word(12);
        y = word(14);
        pivotX = word(16);
        pivotY = word(18);
    }
    void upload() {
        check(source.size() >= 32, "GraphLoad needs an NVSG source");
        color = {100, 100, 100};
        pixels.resize(std::size_t(width) * height * frames);
        const Byte* p = source.data() + 32;
        for (auto& argb : pixels) {
            const auto a = std::uint32_t(type ? p[3] : 255);
            argb = p[0] | (p[1] << 8) | (p[2] << 16) | (a << 24);
            p += type ? 4 : 3;
        }
    }
    static unsigned adjust(unsigned c, unsigned alpha, unsigned level) {
        if (level < 100) return c * level / 100;
        if (level == 100) return c;
        return std::min(alpha, c + alpha * (level - 100) / 255);
    }
    void tint(const Value* args) {
        if (pixels.empty()) return;
        for (unsigned i = 0; i < color.size(); ++i)
            color[i] = within(args[i], 0, 200) ? args[i].integer() : 100;
        for (auto& argb : pixels) {
            const unsigned a = argb >> 24;
            const unsigned r = adjust((argb >> 16) & 255, a, color[0]);
            const unsigned g = adjust((argb >> 8) & 255, a, color[1]);
            const unsigned b = adjust(argb & 255, a, color[2]);
            argb = (a << 24) | (r << 16) | (g << 8) | b;
        }
    }
    bool hit(const Primitive& p, int px, int py) const {
        if (pixels.empty()) return false;
        px -= x;
        py -= y;
        if (px < 0 || py < 0 || px >= width || py >= height) return false;
        if (p.flags & 1) {
            if (px >= p.width || py >= p.height) return false;
            px += p.u;
            py += p.v;
            if (px < 0 || py < 0 || px >= width || py >= height) return false;
        }
        return (pixels[std::size_t(py) * width + px] >> 24) != 0;
    }
};

using Images = std::map<int, Image>;

inline void invalidateGraph(Display& d, int id) {
    for (unsigned i = 1; i < d.primitives.size(); ++i) {
        auto& p = d.primitives[i];
        if (p.kind == 4 && p.resource == id) p.flags |= 0x40;
    }
}

// PrimHit follows a different traversal from drawing. Checking a group probes
// its children with the same inherited offset. It does not run DrawPrimitive.
inline bool hitTest(Display& d, const Images& images, const Input& input, int id, bool force) {
    if (!input.inside) return false;
    const auto& p = d.node(id);
    if (!force && !p.draw) return false;
    int x = input.x, y = input.y, budget = 32768;
    bool rooted = false;
    for (int parent = p.parent; parent != -1; parent = d.node(parent).parent) {
        check(--budget > 0, "hit parent cycle");
        const auto& group = d.node(parent);
        if (!group.draw) return false;
        if (!parent || parent == d.exitGroup) rooted = true;
        x -= group.x;
        y -= group.y;
    }
    if (!rooted) return false;
    auto visit = [&](auto&& self, int index, unsigned depth) -> bool {
        check(depth < 128, "hit group nesting");
        auto* node = &d.node(index);
        while (node->link0c != -1) {
            check(--budget > 0, "hit redirect cycle");
            node = &d.node(node->link0c);
        }
        const int px = x - node->x, py = y - node->y;
        if (node->kind == 1) {
            for (int child = node->first; child != -1; child = d.node(child).next) {
                check(--budget > 0, "hit sibling cycle");
                if (self(self, child, depth + 1)) return true;
            }
        } else if (node->kind == 2) {
            return node->alpha && px >= 0 && py >= 0 && px < node->width && py < node->height;
        } else if (node->kind == 4) {
            auto it = images.find(node->resource);
            return it != images.end() && it->second.hit(*node, px, py);
        }
        return false;
    };
    return visit(visit, id, 0);
}
} // namespace fvp
