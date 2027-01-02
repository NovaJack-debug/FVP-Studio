#pragma once
#include "renderer.hpp"
#include "layer_watch.hpp"
#include <iomanip>
#include <istream>
#include <limits>
#include <ostream>

namespace fvp::render {
// Numeric input for tests only. The interactive CLI supplies named options.
inline Request readRequest(std::istream& in) {
    Request r;
    auto& i = r.image;
    auto& p = i.prim;
    int flags, alpha, blend;
    check(bool(in >> r.canvas.width >> r.canvas.height >> r.monitor.width >> r.monitor.height
               >> r.mode >> r.square >> r.preview >> r.presentResult >> i.size.width >> i.size.height
               >> i.single >> i.origin.x >> i.origin.y >> i.pivot.x >> i.pivot.y
               >> i.parent.x >> i.parent.y >> p.x >> p.y >> flags >> p.u >> p.v
               >> p.width >> p.height >> p.opX >> p.opY >> p.angle >> p.scaleX >> p.scaleY
               >> alpha >> blend), "bad render probe");
    check(flags >= 0 && flags <= 3 && alpha >= 0 && alpha <= 255 && blend >= 0 && blend <= 255,
          "invalid primitive field");
    p.flags = Byte(flags);
    p.alpha = Byte(alpha);
    p.blend = Byte(blend);
    return r;
}
inline void writeCommand(std::ostream& out, const Command& c) {
    const auto& a = c.args;
    auto fields = [&](const char* name, unsigned n) {
        out << "[\"" << name << '"';
        for (unsigned i = 0; i < n; ++i) out << ',' << a[i];
    };
    switch (c.op) {
    case Op::Device: fields("device", 4); break;
    case Op::Reset: fields("reset", 4); break;
    case Op::Window: fields("window", 4); break;
    case Op::Alloc: fields("alloc", 5); break;
    case Op::MovieTexture: fields("movie_texture", 5); break;
    case Op::MoviePixels: fields("movie_pixels", 5); break;
    case Op::Begin: fields("begin", 0); break;
    case Op::End: fields("end", 0); break;
    case Op::Target: fields("target", 1); break;
    case Op::View: fields("view", 2); break;
    case Op::Clear: fields("clear", 1); break;
    case Op::Render: fields("render", 2); break;
    case Op::Sampler: fields("sampler", 3); break;
    case Op::Stage: fields("stage", 3); break;
    case Op::Fvf: fields("fvf", 1); break;
    case Op::Texture: fields("texture", 1); break;
    case Op::Draw: case Op::Solid:
        fields(c.op == Op::Draw ? "draw" : "solid", 0);
        for (const auto& v : c.vertices) {
            out << ",[" << v.x << ',' << v.y << ',' << v.z << ',' << v.rhw << ','
                << v.diffuse;
            if (c.op == Op::Draw) out << ',' << v.u << ',' << v.v;
            out << ']';
        }
        break;
    case Op::Copy: {
        auto rect = [&] {
            if (a[2]) out << ",[0,0," << a[2] << ',' << a[3] << ']';
            else out << ",[]";
        };
        fields("copy", 1);
        rect();
        out << ',' << a[1];
        rect();
        out << ',' << a[4];
        break;
    }
    case Op::Read: fields("read", 2); break;
    case Op::Release: fields("release", 2); break;
    case Op::Mask: fields("mask", a[3] ? 5 : 3); break;
    case Op::Upload: fields("upload", 2); break;
    case Op::Present: fields("present", 1); break;
    }
    out << ']';
}
inline void writeUpdates(std::ostream& out, const std::vector<TextureUpdate>& edits) {
    bool first = true;
    for (const auto& edit : edits) {
        const auto& graph = edit.image;
        out << (std::exchange(first,false) ? "{" : ",{") << "\"before\":" << edit.before
            << ",\"slot\":" << graph.slot << ",\"revision\":" << graph.revision
            << ",\"first\":" << edit.first << ",\"size\":[" << graph.size.width << ','
            << graph.size.height << "],\"action\":\"" << graph.name() << '"';
        if (graph.single)
            out << ",\"surface\":[" << edit.surface.width << ',' << edit.surface.height << ']';
        if (graph.partial()) {
            const auto& r = graph.patch;
            out << ",\"patch\":[" << r[0] << ',' << r[1] << ',' << r[2] << ',' << r[3] << ']';
        }
        if (graph.action != GraphAction::Release)
            out << ",\"sums\":[" << graph.sum << ',' << graph.weighted << ']';
        if (graph.pixels) {
            out << ",\"argb\":\"" << std::hex << std::setfill('0');
            for (auto c : *graph.pixels) out << std::setw(8) << c;
            out << std::dec << std::setfill(' ') << '"';
        }
        out << '}';
    }
}
inline void writePlan(std::ostream& out, const Plan& p, const LayerWatch* draw = nullptr,
                      const LayerWatch* restored = nullptr) {
    out << std::setprecision(std::numeric_limits<float>::max_digits10)
        << "{\"matched\":" << (p.matched ? "true" : "false")
        << ",\"mode\":" << p.mode << ",\"output\":[" << p.output.width << ','
        << p.output.height << ',' << p.offset.x << ',' << p.offset.y << "],\"views\":[";
    for (unsigned i = 0; i < p.views.size(); ++i)
        out << (i ? ",[" : "[") << p.views[i].width << ',' << p.views[i].height << ']';
    out << "],\"calls\":[";
    bool first = true;
    for (const auto& call : p.calls) {
        if (!std::exchange(first, false)) out << ',';
        writeCommand(out, call);
    }
    if (p.describeUpdates && !p.graphUpdates.empty()) {
        out << "],\"graph_updates\":[";
        writeUpdates(out, p.graphUpdates);
    }
    if (!p.masks.empty()) {
        out << "],\"mask_planes\":[";
        first = true;
        for (const auto& mask : p.masks) {
            const auto row = mask->summary();
            out << (std::exchange(first, false) ? "[" : ",[")
                << row[0] << ',' << row[1] << ',' << row[2] << ',' << row[3] << ']';
        }
    }
    if (!p.hdLayers.empty()) {
        out << "],\"hd_layers\":[";
        first = true;
        for (const auto& row : p.hdLayers) {
            out << (std::exchange(first, false) ? "[" : ",[");
            for (unsigned i = 0; i < row.size(); ++i) out << (i ? "," : "") << row[i];
            out << ']';
        }
    }
    if (!p.load.empty()) {
        out << "],\"load\":[";
        first = true;
        for (const auto& row : p.load) {
            out << (std::exchange(first, false) ? "[" : ",[");
            for (unsigned i = 0; i < row.size(); ++i) out << (i ? "," : "") << row[i];
            out << ']';
        }
    }
    out << ']';
    if (draw) {
        out << ",\"watch\":";
        draw->write(out);
    }
    if (restored) {
        out << ",\"after_load\":";
        restored->write(out);
    }
    out << ",\"success\":" << (p.success ? "true" : "false") << "}\n";
}
} // namespace fvp::render
