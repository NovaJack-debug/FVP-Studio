#pragma once
#include "vm.hpp"
#include <ostream>
#include <optional>

namespace fvp::render {
// Copy a single layer at a known point in the frame. A load can replace
// both the motion maps and the whole thread array before JSON is emitted.
struct LayerWatch {
    struct Cursor { unsigned id, state, pc, sp, bp; };
    int id;
    Primitive layer;
    std::optional<Tween> rotation;
    std::vector<Cursor> threads;

    LayerWatch(const Vm& vm, int index)
        : id(index), layer(vm.host.display.primitives.at(unsigned(index))) {
        const auto& tracks = vm.host.motion.angle;
        auto it = tracks.find(index);
        if (it != tracks.end()) rotation = it->second;
        for (unsigned i = 0; i < vm.threads.size(); ++i) {
            const auto& t = vm.threads[i];
            if (t.state) threads.push_back({i,t.state,t.pc,t.sp,t.bp});
        }
    }
    void write(std::ostream& out) const {
        out << "{\"id\":" << id << ",\"position\":[" << layer.x << ',' << layer.y
            << "],\"pivot\":[" << layer.opX << ',' << layer.opY
            << "],\"angle\":" << layer.angle << ",\"scale\":[" << layer.scaleX << ','
            << layer.scaleY << "],\"rotation\":";
        if (rotation) {
            const auto& t = *rotation;
            out << "{\"from\":" << t.from[0] << ",\"to\":" << t.to[0]
                << ",\"curve\":" << t.curve << ",\"elapsed\":" << t.elapsed
                << ",\"duration\":" << t.duration << ",\"resist_skip\":"
                << (t.resistSkip ? "true" : "false") << '}';
        } else out << "null";
        out << ",\"threads\":[";
        bool first = true;
        for (const auto& t : threads) {
            if (!first) out << ',';
            first = false;
            out << "{\"id\":" << t.id << ",\"state\":" << t.state << ",\"pc\":" << t.pc
                << ",\"sp\":" << t.sp << ",\"bp\":" << t.bp << '}';
        }
        out << "]}";
    }
};
} // namespace fvp::render
