#pragma once
#include "context.hpp"
#include "renderer.hpp"

namespace fvp {
// Fold the current VM images, optional geometry-only declarations and text
// slots into the same binding table for recorded and interactive playback.
inline std::vector<render::Binding> sceneBindings(
        const Host& host, const std::vector<render::Binding>& bindings = {}, bool sequence = true) {
    std::vector<render::Binding> loaded;
    std::bitset<4096> ready;
    for (auto b : bindings) {
        if (sequence && !host.graphs.test(b.slot)) continue;
        ready.set(b.slot);
        b.revision = host.graphRevisions[b.slot];
        loaded.push_back(b);
    }
    for (const auto& [id, img] : host.images) {
        if (img.pixels.empty()) continue;
        ready.set(id);
        loaded.push_back({id, {img.width, img.height}, {img.x, img.y}, {img.pivotX, img.pivotY},
                          0, host.graphRevisions[id], img.single});
    }
    check(ready == host.graphs, "provide SLOT=WIDTHxHEIGHT for every loaded Graph");
    for (int i = 0; i < int(host.display.text.size()); ++i) {
        const auto& t = host.display.text[i];
        if (t.allocated)
            loaded.push_back({4096 + i, {t.width, t.height}, {}, {}, 0, t.revision, true});
    }
    return loaded;
}
} // namespace fvp
