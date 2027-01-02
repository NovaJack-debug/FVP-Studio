#pragma once
#include "display.hpp"
#include "load_fade.hpp"
#include "movie_frame.hpp"
#include "transform.hpp"
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <map>
#include <vector>

// A platform-independent record of the D3D9 requests. Resource 0 denotes the
// back buffer for target/copy and an unbound texture for SetTexture.
namespace fvp::render {
using U32 = std::uint32_t;
struct Point { int x = 0, y = 0; };
struct Sprite {
    Size size{};
    bool single = true;
    Point origin{}, pivot{}, parent{};
    std::array<int, 3> camera{};
    Primitive prim{};
    Sprite() {
        prim.alpha = 255;
        prim.scaleX = prim.scaleY = 1000;
    }
};
// In a multi-layer frame, slots 0..4095 represent Graph, 4096..4127 Text.
// Only descriptors and handles are needed to reconstruct the draw calls.
struct Binding {
    int slot;
    Size size;
    Point origin{}, pivot{};
    U32 first = 0;
    unsigned revision = 0;
    bool single = false;
};
// Both offsets start at -0.5. The startup test can clear them together.
// A later successful sample does not restore an offset cleared earlier.
struct PixelCenter {
    float offset = -.5f;
    void accept(Byte blue) { if (blue != 255) offset = 0; }
    static constexpr U32 source = 1, system = 2, target = 3;
    // The second GetSurfaceLevel is on the first texture again.
    static constexpr std::array<U32, 3> surfaces{source, source, target};
    static constexpr std::array<U32, 2> locks{surfaces[0], surfaces[1]};
    static constexpr U32 pixel(unsigned x, unsigned y) {
        return x == 1 && y == 1 ? 0xffffffffu : 0xff000000u;
    }
};
struct Request {
    Size canvas{}, monitor{};
    int mode = 1; // 0 initial window, 1 fit monitor, 2 matched exclusive
    int ticks = 0;
    Size mask{};
    bool square = false, preview = false, traceReleases = false;
    U32 presentResult = 0;
    Sprite image{};
    MovieFrame movie{};
    PixelCenter center{};
    bool traceMoviePixels = true, uhdPreview = false;
};
struct Vertex {
    float x, y, z, rhw;
    U32 diffuse;
    float u, v;
};
static_assert(sizeof(Vertex) == 28 && offsetof(Vertex, diffuse) == 16);
using Quad = std::array<Vertex, 4>;
enum class Op {
    Device, Reset, Window, Alloc, Begin, End, Target, View, Clear, Render,
    Sampler, Stage, Fvf, Texture, Draw, Solid, Copy, Read, Mask, Upload, Present,
    MovieTexture, MoviePixels, Release
};
struct Command {
    Op op;
    std::array<U32, 5> args{};
    Quad vertices{};
    bool previewTarget = false; // an intermediate can share the 1080p scene allocation size
};
struct Plan {
    bool matched = false, success = false;
    int mode = 0;
    Size output{};
    Point offset{};
    std::array<Size, 6> views{};
    std::vector<Command> calls;
    MovieFrame sample{};
    std::vector<TextureUpdate> graphUpdates;
    bool describeUpdates = false;
    std::vector<MaskRef> masks; // one plane for each mounted capture in call order
    std::vector<std::array<int, 6>> load;
    std::vector<std::array<U32, 7>> hdLayers; // optional 2x model, first draw of the sweep
    U32 scene = 0, history = 0, auxiliary = 0, firstImage = 0;
    std::array<U32,32> textHandles{}; // per-frame texture ids, including reused slots
    void doubleText() {
        auto implicit = textHandles;
        // Include temporary allocations superseded before the first draw.
        for (auto& edit : graphUpdates) {
            auto& g = edit.image;
            if (!g.text()) continue;
            check(g.single && g.size.width <= 1024 && g.size.height <= 1024, "logical text extent");
            g.size.width *= 2;
            g.size.height *= 2;
            for (int& value : g.patch) value *= 2;
            edit.surface.width *= 2;
            edit.surface.height *= 2;
            if (g.action == GraphAction::TextAllocate) {
                check(edit.before && edit.before <= calls.size(), "missing text allocation");
                auto& cmd = calls[edit.before-1];
                auto& a = cmd.args;
                check(cmd.op == Op::Alloc && a[4] == 1 && a[0] == edit.first &&
                      a[1]*2 == unsigned(edit.surface.width) && a[2]*2 == unsigned(edit.surface.height),
                      "unexpected text allocation");
                a[1] *= 2;
                a[2] *= 2;
                auto& active = implicit.at(unsigned(g.slot - 4096));
                if (active == edit.first) active = 0;
            }
        }
        // The layout-only path can supply a binding with no upload edits.
        // Allocate it at the doubled extent too, exactly once. A reused
        // handle has no Alloc here and must retain its previous surface.
        if (std::none_of(implicit.begin(),implicit.end(),[](U32 id){ return id!=0; })) return;
        for (auto& cmd : calls) {
            auto& a = cmd.args;
            if (cmd.op != Op::Alloc || a[4] != 1 || !a[0] ||
                std::find(implicit.begin(),implicit.end(),a[0]) == implicit.end()) continue;
            check(a[1] <= 1024 && a[2] <= 1024, "oversized implicit text texture");
            a[1] *= 2;
            a[2] *= 2;
        }
    }
};

inline bool equal(Size a, Size b) { return a.width == b.width && a.height == b.height; }
inline int powerOfTwo(int value) {
    check(value >= 1 && value <= 4096, "unsupported texture axis");
    int n = 1;
    while (n < value) n *= 2;
    return n;
}
inline Size backing(Size s, bool square) {
    int w = powerOfTwo(s.width), h = powerOfTwo(s.height);
    if (square) w = h = std::max(w, h);
    return {w, h};
}
inline Size fit(Size canvas, Size monitor) {
    const int w = monitor.width * canvas.height, h = monitor.height * canvas.width;
    return w <= h ? Size{monitor.width, w / canvas.width} : Size{h / canvas.height, monitor.height};
}

inline void setWindow(Plan& p, Size canvas, Size monitor, int mode) {
    check(mode >= 0 && mode <= 2, "unsupported window option");
    p.mode = mode == 2 && !p.matched ? 0 : mode;
    p.output = p.mode == 1 ? fit(canvas, monitor) : canvas;
    check(p.output.width && p.output.height, "empty output");
    p.offset = p.mode == 1 ? Point{(monitor.width - p.output.width) / 2,
                                   (monitor.height - p.output.height) / 2} : Point{};
}

class Builder {
    const Request& req;
    Plan plan{};
    std::map<int, Binding> resident;
    U32 count = 0, thumbnail = 0;
    U32 movieTexture = 0, movieGeneration = 0;
    int pendingMode = 0;
    Size movieBacking{};
    static constexpr U32 black = 0xff000000;
    static constexpr U32 white = 0xffffffff;

    template <typename... T>
    void add(Op op, T... args) {
        check(plan.calls.size() < 65536, "draw request budget reached");
        plan.calls.push_back({op, {static_cast<U32>(args)...}, {}});
    }
    U32 allocate(Size s, int pool) {
        add(Op::Alloc, ++count, s.width, s.height, pool == 0, pool);
        return count;
    }
    void targets() {
        const Size padded = backing(req.canvas, req.square);
        plan.scene = allocate(padded, 0);
        plan.history = allocate(padded, 0);
        plan.auxiliary = allocate(padded, 0);
    }
    void target(U32 id, Size area) {
        add(Op::Target, id);
        add(Op::View, area.width, area.height);
    }
    void resetWindow(int mode) {
        auto& p = plan;
        setWindow(p, req.canvas, req.monitor, mode);
        add(Op::Window, p.offset.x, p.offset.y, p.output.width, p.output.height);
        add(Op::Reset, p.output.width, p.output.height, p.mode == 2 ? 21 : 0, p.mode != 2);
        targets();
    }
    void configure() {
        auto& p = plan;
        const Size s = req.canvas, m = req.monitor;
        check(s.width >= 8 && s.width <= 4096 && s.height >= 8 && s.height <= 4096,
              "canvas dimensions must be 8..4096");
        check(m.width > 0 && m.height > 0 && m.width <= 32768 && m.height <= 32768,
              "unsupported monitor dimensions");
        p.matched = equal(s, m); // one supplied adapter mode
        setWindow(p, s, m, req.mode);
        pendingMode = p.mode;
        // The first reduction should be 2:1 even with an adapted 4K scene.
        // Keep the final thumbnail resolution specified by the script.
        const auto v = req.uhdPreview ? Size{3840,2160} : s;
        p.views = {s, s, Size{v.width / 2, v.height / 2}, Size{v.width / 4, v.height / 4},
                   Size{v.width / 8, v.height / 8}, Size{96, 72}};
        add(Op::Device, 0, 0, 0, 1);
        add(Op::Clear, black);
        allocate(backing(s, req.square), 2); // system memory
        thumbnail = allocate(backing(p.views[5], req.square), 2);
        targets();
        if (p.mode) resetWindow(p.mode);
    }
    void begin() {
        add(Op::Begin);
        target(plan.scene, req.canvas);
        add(Op::Clear, black);
        sceneState();
    }
    void sceneState() {
        add(Op::Render, 7, 0);   // ZENABLE
        add(Op::Render, 137, 0); // LIGHTING
        add(Op::Render, 27, 1);  // ALPHABLENDENABLE
        add(Op::Render, 20, 6);  // DESTBLEND = INVSRCALPHA
        add(Op::Render, 19, 5);  // SRCBLEND = SRCALPHA
        add(Op::Render, 22, 1);
        add(Op::Render, 26, 0);
        add(Op::Render, 141, 1);
        add(Op::Render, 145, 1);
        linear();
        add(Op::Sampler, 0, 4, 0);
        add(Op::Sampler, 0, 1, 3);
        add(Op::Sampler, 0, 2, 3);
        add(Op::Stage, 0, 4, 4);
        add(Op::Stage, 0, 1, 4);
        add(Op::Stage, 1, 1, 1);
    }
    void linear() {
        add(Op::Sampler, 0, 5, 2);
        add(Op::Sampler, 0, 6, 2);
    }
    void blitState() {
        add(Op::Render, 19, 2);
        add(Op::Render, 20, 1);
        add(Op::Stage, 0, 1, 2);
        add(Op::Stage, 0, 2, 2);
        add(Op::Stage, 0, 4, 3);
        add(Op::Stage, 0, 6, 0);
        add(Op::Fvf, 0x144);
    }
    void fullQuad(Size dest, bool presenting, U32 diffuse = white) {
        const Size s = req.canvas, t = backing(s, req.square);
        const float u = float(s.width) / t.width, v = float(s.height) / t.height;
        // The last window quad adds +0.5 to its right and bottom edges.
        const float o = req.center.offset, farEdge = o + (presenting ? .5f : 0.f);
        const float x = dest.width + farEdge, y = dest.height + farEdge;
        Quad vertices{{{o, o, 0.5f, 1, diffuse, 0, 0}, {x, o, 0.5f, 1, diffuse, u, 0},
                       {o, y, 0.5f, 1, diffuse, 0, v}, {x, y, 0.5f, 1, diffuse, u, v}}};
        add(Op::Draw);
        plan.calls.back().vertices = vertices;
    }
    void preview(bool betweenFrames = false) {
        blitState();
        U32 source = plan.scene;
        for (unsigned i = 2; i <= 5; ++i) {
            const Size view = plan.views[i];
            const U32 dest = allocate(backing(view, req.square), 0);
            plan.calls.back().previewTarget = true;
            target(dest, view);
            add(Op::Texture, source);
            fullQuad(view, false);
            // Use 1/4 for the final pass only if 1/8 is strictly larger
            // than the thumbnail in both dimensions (e.g. 3840x2160).
            const auto output = plan.views[5];
            if (i <= 3 || (i == 4 && (view.width <= output.width || view.height <= output.height)))
                source = dest;
        }
        if (betweenFrames) target(0, plan.output);
        else target(plan.scene, req.canvas);
        add(Op::Texture, 0);
        add(Op::Read, count, thumbnail);
        if (req.traceReleases) {
            // Drop the temporary reference to the thumbnail surface, then
            // the four intermediate targets, surface before texture.
            add(Op::Release, thumbnail, 1);
            for (U32 i = 0; i < 4; ++i) {
                add(Op::Release, count-i, 1);
                add(Op::Release, count-i, 0);
            }
        }
    }
    void present() {
        target(0, plan.output);
        if (equal(req.canvas, plan.output)) {
            add(Op::Copy, plan.scene, 0, req.canvas.width, req.canvas.height, 1);
        } else {
            add(Op::Clear, black);
            blitState();
            linear();
            add(Op::Texture, plan.scene);
            fullQuad(plan.output, true);
        }
        add(Op::End);
        add(Op::Present, plan.mode == 1);
        check(req.presentResult == 0 || req.presentResult == 0x88760868u ||
              req.presentResult == 0x8876086cu, "unsupported Present result");
        plan.success = req.presentResult == 0;
        if (plan.success) add(Op::Copy, plan.scene, plan.history, 0, 0, 1);
    }
    U32 allocateImage(Size s, bool single) {
        check(s.width > 0 && s.height > 0 && s.width <= 4096 && s.height <= 4096,
              "image must fit the 16 by 16 tile grid");
        const Size tex = single ? backing(s, req.square) : Size{256, 256};
        const int cols = (s.width + tex.width - 1) / tex.width;
        const int rows = (s.height + tex.height - 1) / tex.height;
        U32 first = count + 1;
        if (!plan.firstImage) plan.firstImage = first;
        for (int i = 0; i < rows * cols; ++i) allocate(tex, 1);
        return first;
    }
    Size graphSurface(const Binding& item) const {
        return item.single ? backing(item.size, req.square) : Size{256,256};
    }
    void graphUpdate(GraphUpdate image) {
        const int slot = image.slot;
        const auto old = resident.find(slot);
        if (image.load() || image.action == GraphAction::Release) {
            if (old != resident.end()) {
                const auto& item = old->second;
                GraphUpdate drop{GraphAction::Release, slot, item.revision, item.size};
                drop.single = item.single;
                plan.graphUpdates.push_back({plan.calls.size(), item.first, drop, graphSurface(item)});
                resident.erase(old);
            }
            if (!image.load()) return;
            const auto first = allocateImage(image.size, image.single);
            resident.emplace(slot, Binding{slot, image.size, {}, {}, first, image.revision, image.single});
        }
        const auto it = resident.find(slot);
        if (image.action == GraphAction::Parts && it != resident.end())
            image.revision = it->second.revision;
        check(it != resident.end() && equal(image.size, it->second.size) &&
              image.revision == it->second.revision, "Graph edit on a stale texture");
        image.single = it->second.single;
        plan.graphUpdates.push_back({plan.calls.size(), it->second.first, image, graphSurface(it->second)});
    }
    void texturedState(U32 id, int blend) {
        add(Op::Render, 19, 5);
        if (blend < 2) add(Op::Render, 20, blend == 0 ? 6 : 2);
        add(Op::Stage, 0, 1, 4);
        add(Op::Stage, 0, 2, 2);
        add(Op::Stage, 0, 3, 0);
        add(Op::Stage, 0, 4, 4);
        add(Op::Stage, 0, 5, 2);
        add(Op::Stage, 0, 6, 0);
        add(Op::Fvf, 0x144);
        add(Op::Texture, id);
    }

    void snowfall(const Snow& s, U32 atlas) {
        if (!s.running) return;
        texturedState(atlas, 0);
        for (int i : s.order) {
            const auto& f = s.flakes[i];
            int alpha = s.nearAlpha;
            if (f.depth > s.nearZ) {
                if (f.depth < s.midZ) {
                    alpha = int(single(float(s.nearAlpha) + single(single((f.depth - s.nearZ) *
                                (s.midAlpha - s.nearAlpha)) / (s.midZ - s.nearZ))));
                } else if (f.depth < s.farZ) {
                    alpha = int(single(float(s.midAlpha) + single(single((f.depth - s.midZ) *
                                (s.farAlpha - s.midAlpha)) / (s.farZ - s.midZ))));
                } else alpha = s.farAlpha;
            }
            const auto color = (U32(alpha) << 24) | 0xFFFFFFu;
            const float k = 1000.f / f.depth;
            const float hw = single((s.cellW - 1) * 0.5f * k), hh = single((s.cellH - 1) * 0.5f * k);
            auto corner = [&](bool right, bool bottom) {
                const float u = float(f.sprite * s.cellW + (right ? s.cellW - 1 : 0)) / 256;
                const float v = bottom ? float(s.cellH - 1) / 256 : 0.f;
                return Vertex{single(f.x + (right ? hw : -hw)) + req.center.offset,
                              single(f.y + (bottom ? hh : -hh)) + req.center.offset, .5f, 1, color, u, v};
            };
            add(Op::Draw);
            plan.calls.back().vertices = {corner(false, false), corner(true, false),
                                          corner(false, true), corner(true, true)};
        }
    }

    void prepareMovie() {
        const auto& m = req.movie;
        plan.sample = m;
        if (!m.generation) {
            movieTexture = movieGeneration = 0;
            return;
        }
        if (m.generation != movieGeneration) {
            (void)m.sourcePitch();
            const bool pot = (m.caps & 2) && !(m.caps & 0x100);
            movieBacking = pot ? backing(m.size, (m.caps & 0x20) != 0) : m.size;
            movieGeneration = m.generation;
            movieTexture = ++count;
            add(Op::MovieTexture, movieTexture, movieBacking.width, movieBacking.height, 22, 1);
        }
        if (m.upload) add(Op::MoviePixels, movieTexture, m.size.width, m.size.height,
                          m.sourcePitch(), req.traceMoviePixels || !m.samples ? m.sampleSum() : 0u);
    }
    void sprite(const Sprite& image, U32 first, bool history = false, bool media = false) {
        const auto& p = image.prim;
        const Size s = image.size;
        check((p.flags & ~0x47) == 0, "unsupported image flags");
        for (auto pt : {image.origin, image.pivot})
            for (int a : {pt.x, pt.y}) check(a >= -32768 && a <= 32767, "invalid image offset");
        for (int a : {image.parent.x, image.parent.y})
            check(a >= -4194304 && a <= 4194304, "invalid parent coordinate");
        const Size tex = media ? movieBacking : image.single ? backing(s, req.square) : Size{256, 256};
        const int cols = (s.width + tex.width - 1) / tex.width;
        const int rows = (s.height + tex.height - 1) / tex.height;
        if (!p.alpha) return;
        const Point pivot = p.flags & 2 ? Point{p.opX, p.opY} : image.pivot;
        const int u = !history && (p.flags & 1) ? p.u - image.origin.x : 0;
        const int v = !history && (p.flags & 1) ? p.v - image.origin.y : 0;
        const int w = p.flags & 1 ? p.width : s.width, h = p.flags & 1 ? p.height : s.height;
        const int x0 = image.parent.x + p.x, y0 = image.parent.y + p.y;
        float kx = p.scaleX / 1000.f, ky = p.scaleY / 1000.f;
        float tx = float(x0 + pivot.x), ty = float(y0 + pivot.y);
        if (p.flags & 4) {
            const auto eye = image.camera;
            const auto depth = std::int64_t(p.z) - eye[2];
            check(depth != 0 && p.scaleX && p.scaleY, "singular layer projection");
            kx = single(float(p.scaleX) / float(depth));
            ky = single(float(p.scaleY) / float(depth));
            tx = Affine::projected(x0,eye[0],p.scaleX,kx,req.canvas.width/2);
            ty = Affine::projected(y0,eye[1],p.scaleY,ky,req.canvas.height/2);
        }
        const Affine transform(p.angle,kx,ky,tx,ty);
        const U32 diffuse = (U32(p.alpha) << 24) | 0xFFFFFFu;
        U32 id = first;
        for (int row = 0; row < rows; ++row) {
            for (int col = 0; col < cols; ++col, ++id) {
                const int x = col * tex.width, y = row * tex.height;
                const int l = std::max(x, u), r = history ? w : std::min(x + tex.width, u + w);
                const int t = std::max(y, v), b = history ? h : std::min(y + tex.height, v + h);
                if (!history && (r <= l || b <= t)) continue;
                auto point = [&](int i, int j) {
                    const float dx = float(image.origin.x - pivot.x + i - u);
                    const float dy = float(image.origin.y - pivot.y + j - v);
                    const float px = transform.x(dx,dy), py = transform.y(dx,dy);
                    return Vertex{px + req.center.offset, py + req.center.offset, .5f, 1, diffuse,
                                  float(i - x) / tex.width, float(j - y) / tex.height};
                };
                texturedState(id, p.blend);
                add(Op::Draw);
                auto& q = plan.calls.back().vertices;
                q = {point(l, t), point(r, t), point(l, b), point(r, b)};
                if (history) {
                    // Both special sources use the full active rectangle.
                    q[1].u = q[3].u = float(s.width) / tex.width;
                    const auto extent = float(s.height) / tex.height;
                    q[0].v = q[1].v = media ? extent : 0.f;
                    q[2].v = q[3].v = media ? 0.f : extent;
                    add(Op::Texture, 0);
                }
            }
        }
    }
    void solid(const Primitive& p, int x, int y, U32 color) {
        const float l = float(x + p.x) + req.center.offset, t = float(y + p.y) + req.center.offset;
        const float r = l + p.width, b = t + p.height;
        const U32 diffuse = (color & 0xffffffu) | ((((color >> 24) * p.alpha) / 255) << 24);
        add(Op::Render, 27, 1);
        add(Op::Render, 19, 5);
        if (p.blend < 2) add(Op::Render, 20, p.blend == 0 ? 6 : 2);
        add(Op::Stage, 0, 1, 2);
        add(Op::Stage, 0, 2, 0);
        add(Op::Stage, 0, 4, 2);
        add(Op::Stage, 0, 5, 0);
        add(Op::Fvf, 0x44);
        auto corner = [=](float px, float py) { return Vertex{px, py, .5f, 1, diffuse, 0, 0}; };
        add(Op::Solid);
        plan.calls.back().vertices = {corner(l, t), corner(r, t), corner(l, b), corner(r, b)};
    }
    void transition(Display& d, int ticks) {
        auto& f = d.dissolve;
        f.advance(ticks);
        if (!f.kind) return;
        const int progress = f.kind == 1 ? 255 : f.elapsed * (f.kind == 5 ? 510 : 255) / f.duration;
        if (f.kind <= 3) {
            Primitive tile;
            tile.alpha = Byte(f.kind == 2 ? 255 - progress : progress);
            tile.x = std::int16_t(f.x);
            tile.y = std::int16_t(f.y);
            tile.width = std::int16_t(f.rectangle ? f.width : req.canvas.width);
            tile.height = std::int16_t(f.rectangle ? f.height : req.canvas.height);
            solid(tile, 0, 0, d.palette.at(f.color));
            return;
        }
        check(f.kind == 4 || f.kind == 5, "unknown dissolve mode");
        const bool subtract = progress > 255;
        const U32 alpha = U32(subtract ? progress - 255 : 255 - progress);
        add(Op::Sampler, 0, 5, 1);
        add(Op::Sampler, 0, 6, 1);
        add(Op::Stage, 0, 4, subtract ? 10 : 7);
        add(Op::Stage, 0, 5, 2);
        add(Op::Stage, 0, 6, subtract ? 1 : 0);
        add(Op::Stage, 0, 1, 2);
        add(Op::Stage, 0, 2, 2);
        add(Op::Texture, plan.auxiliary);
        if (f.kind == 4) {
            add(Op::Render, 15, 1);
            add(Op::Render, 24, 255);
            add(Op::Render, 25, 7);
        }
        add(Op::Render, 20, 6);
        add(Op::Render, 19, 5);
        add(Op::Fvf, 0x144);
        fullQuad(req.canvas, false, (alpha << 24) | 0xffffffu);
        if (f.kind == 4) add(Op::Render, 15, 0);
        linear();
    }
public:
    explicit Builder(const Request& r) : req(r) {}
    // The message pump owns Reset and the three default-pool surfaces. The
    // builder keeps the managed images, thumbnail and readback across paints.
    const Plan& initialize() {
        check(!count, "renderer already initialized");
        configure();
        return plan;
    }
    U32 serial() const { return count; }
    const Plan& drawOn(Display& d, const Plan& window, const std::array<U32, 3>& targets,
                       U32 serial, std::vector<Binding> images) {
        check(targets[0] && targets[1] && targets[2], "paint without render targets");
        check(count && serial >= count, "stale device allocation counter");
        count = serial;
        plan.output = window.output;
        plan.offset = window.offset;
        plan.mode = pendingMode = window.mode;
        plan.scene = targets[0];
        plan.history = targets[1];
        plan.auxiliary = targets[2];
        return frame(d, std::move(images));
    }
    // Startup uses its own three 4x4 textures and a fixed test quad.
    // IDs are scoped to the test. No scene textures survive this method.
    std::vector<Command> calibration(Size previousView) && {
        const Size card{4, 4};
        allocate(card, 1);
        allocate(card, 2);
        allocate(card, 0);
        add(Op::Begin);
        sceneState();
        blitState();
        add(Op::Sampler, 0, 5, 1);
        add(Op::Sampler, 0, 6, 1);
        target(PixelCenter::target, card);
        add(Op::Clear, black);
        add(Op::Texture, PixelCenter::source);
        add(Op::Draw);
        plan.calls.back().vertices = {{{-.5f,-.5f,.5f,1,white,0,0}, {3.5f,-.5f,.5f,1,white,1,0},
                                      {-.5f,3.5f,.5f,1,white,0,1}, {3.5f,3.5f,.5f,1,white,1,1}}};
        add(Op::Read, PixelCenter::target, PixelCenter::surfaces[1]);
        add(Op::End);
        target(0, previousView);
        return std::move(plan.calls);
    }
    Plan build() && {
        configure();
        if (req.image.size.width || req.image.size.height)
            allocateImage(req.image.size, req.image.single);
        begin();
        if (plan.firstImage) sprite(req.image, plan.firstImage);
        if (req.preview) preview();
        present();
        return std::move(plan);
    }
    Plan layers(Display& display, std::vector<Binding> images) && {
        frame(display, std::move(images));
        return std::move(plan);
    }
    // When the load loops are skipped, the EXE still replaces the saved
    // texture slots at the end of the sweep, after copying scene to history.
    const Plan& reload(Display& display, bool hd = false) {
        plan.calls.clear();
        plan.graphUpdates.clear();
        plan.masks.clear();
        for (const auto& request : display.requests) {
            check(request.type == Display::Capture::Graphic, "unexpected readback while restoring slots");
            graphUpdate(request.graph);
        }
        display.clearRequests();
        if (hd) plan.doubleText();
        return plan;
    }
    // A sequence reuses the device, the three scene textures, and unchanged
    // image slots. The caller consumes each command list before the next frame.
    const Plan& frame(Display& display, std::vector<Binding> images, const LoadFrame* load = nullptr) {
        if (!count) configure();
        else {
            plan.calls.clear();
            // The previous sweep requested a mode at runtime. Its reset is
            // recorded before this frame's first draw, after the last Present.
            if (!load && pendingMode != plan.mode) resetWindow(pendingMode);
        }
        // These calls happen synchronously, in dispatch order, before BeginScene.
        plan.masks.clear();
        plan.graphUpdates.clear();
        plan.describeUpdates = display.graphCapture == GraphCapture::Summary ||
                               display.graphCapture == GraphCapture::Pixels;
        unsigned captures = 0;
        for (const auto& request : display.requests) {
            if (request.type == Display::Capture::Graphic) {
                graphUpdate(request.graph);
            } else if (request.type == Display::Capture::Thumbnail) {
                preview(true);
            } else if (request.type == Display::Capture::Resize) {
                const auto size = request.size;
                if (equal(size, plan.views[5])) continue;
                plan.views[5] = size;
                thumbnail = allocate(backing(size, req.square), 2);
            } else {
                const auto size = request.plane ? request.plane->size : req.mask;
                check(equal(size, req.canvas), "type-3 mask must match canvas");
                if (request.plane) plan.masks.push_back(request.plane);
                ++captures;
                add(Op::Read, plan.scene, 1);
                add(Op::Mask, 1, size.width, size.height);
                add(Op::Upload, 1, plan.auxiliary);
            }
        }
        display.clearRequests();
        if (!captures) check(!req.mask.width && !req.mask.height, "no mask requested");
        if (!plan.masks.empty())
            check(plan.masks.size() == captures && !req.mask.width && !req.mask.height,
                  "cannot mix mask dimensions with loaded data");
        prepareMovie();
        std::array<const Binding*, 4128> slots{};
        std::map<int, Binding> updated;
        plan.textHandles.fill(0);
        for (auto& binding : images) {
            check(binding.slot >= 0 && binding.slot < int(slots.size()) && !slots[binding.slot],
                  "invalid or duplicate image slot");
            slots[binding.slot] = &binding;
            const auto old = resident.find(binding.slot);
            if (old != resident.end() && old->second.revision == binding.revision &&
                equal(old->second.size, binding.size) && binding.single == old->second.single)
                binding.first = old->second.first;
            else binding.first = allocateImage(binding.size, binding.slot >= 4096 || binding.single);
            if (binding.slot >= 4096) plan.textHandles[binding.slot-4096] = binding.first;
            updated.emplace(binding.slot, binding);
        }
        resident.swap(updated);
        begin();
        display.walk([&](int, const Primitive& p, int x, int y) {
            if (p.kind == 2) {
                if (!p.alpha) return;
                check(p.tile >= -1 && p.tile <= 255, "unknown solid color");
                solid(p, x, y, p.tile == -1 ? display.systemColor : display.palette[p.tile]);
                return;
            }
            if (p.kind == 7) {
                const auto& s = display.snow.at(p.resource);
                if (!s.running) return;
                check(slots[s.graph] != nullptr, "missing snow texture");
                snowfall(s, slots[s.graph]->first);
                return;
            }
            check(p.kind == 4 || p.kind == 5, "unsupported layer effect");
            const int slot = p.kind == 5 ? 4096 + p.text : p.resource;
            check(slot >= -2 && slot < int(slots.size()), "unknown sprite source");
            const bool media = slot == -2, special = slot < 0;
            if (media && (!movieTexture || !req.movie.ready)) return;
            const Binding previous{slot, media ? req.movie.size : req.canvas};
            const auto* binding = special ? &previous : slots[slot];
            if (!binding) return; // unloaded Graph or Text
            Sprite image;
            image.size = binding->size;
            image.single = special || slot >= 4096 || binding->single;
            image.origin = binding->origin;
            image.pivot = binding->pivot;
            image.parent = {x, y};
            image.camera = display.camera;
            image.prim = p;
            sprite(image, media ? movieTexture : special ? plan.history : binding->first, special, media);
        }, [&] {
            transition(display, load ? 0 : req.ticks);
            if (load && load->alpha >= 0) {
                Primitive curtain;
                curtain.alpha = Byte(load->alpha);
                curtain.width = std::int16_t(req.canvas.width);
                curtain.height = std::int16_t(req.canvas.height);
                solid(curtain, 0, 0, black);
            }
        });
        if (!load && req.preview) preview();
        present();
        if (load) return plan;
        pendingMode = req.mode == 2 && !plan.matched ? 0 : req.mode;
        if (pendingMode != plan.mode) display.dissolve.kind = 0;
        return plan;
    }
};
inline Plan build(const Request& request) { return Builder(request).build(); }
} // namespace fvp::render
