#pragma once
#include "renderer.hpp"
#include "studio_present.h"

// Optional research adapter. The original script and Builder always operate in
// their native coordinate system. Transform a copy of the emitted command list.
namespace fvp::render {
inline void doubleAllocation(Command& c) {
    auto& a = c.args;
    // 1080p scene/history/scratch use a padded 2048-square allocation.
    // Preview targets and all Graph image tiles stay at source size.
    if (!c.previewTarget && (a[4] == 0 || a[0] == 1) && a[1] == 2048 && a[2] == 2048)
        a[1] = a[2] = 4096;
}

// Startup, Reset and load-time uploads have no final draw. They use the
// same backing dimensions and texture revisions as the next full frame.
inline Plan doubleResources(Plan p) {
    p.output = p.views[0] = p.views[1] = {3840,2160};
    p.mode = 1;
    p.doubleText();
    for (auto& c : p.calls) {
        check(c.op != Op::Present && c.op != Op::Begin, "expected a resource batch");
        if (c.op == Op::Alloc) doubleAllocation(c);
        if (c.op == Op::Reset) {
            c.args[0] = 3840;
            c.args[1] = 2160;
        }
    }
    return p;
}

inline Plan doubleScene(Plan p, bool align) {
    constexpr Size original{1920,1080}, uhd{3840,2160};
    check(equal(p.views[0], original) && p.mode == 1 && equal(p.output, uhd),
          "2x pass requires a 1920x1080 scene fitted to 3840x2160");
    p.views[0] = p.views[1] = uhd;
    p.doubleText();
    U32 target = 0, texture = 0;
    unsigned finals = 0;
    for (std::size_t i = 0; i < p.calls.size(); ++i) {
        auto& c = p.calls[i];
        auto& a = c.args;
        switch (c.op) {
        case Op::Alloc:
            doubleAllocation(c);
            break;
        case Op::Target: target = a[0]; break;
        case Op::Texture: texture = a[0]; break;
        case Op::View:
            if (target == p.scene) {
                check(a[0] == 1920 && a[1] == 1080, "unexpected scene viewport");
                a[0] = 3840;
                a[1] = 2160;
            }
            break;
        case Op::Solid:
        case Op::Draw:
            if (target == p.scene) {
                // The pixel center is already included in the final vertices.
                // Moving after projection also preserves parent/camera effects.
                for (auto& v : c.vertices) {
                    v.x = (v.x+.5f)*2-.5f;
                    v.y = (v.y+.5f)*2-.5f;
                }
            } else if (!target) {
                check(c.op == Op::Draw && texture == p.scene, "unknown back-buffer draw");
                // The useful area and its backing both double. UVs are invariant.
                Quad corrected{};
                check(fvp_align_quad(c.vertices.data(), uhd.width, uhd.height, corrected.data()),
                      "unexpected final quad");
                if (align) c.vertices = corrected;
                ++finals;
            }
            break;
        case Op::Mask: {
            // Read and upload the complete UHD surfaces. The only scaled
            // data are the single-channel thresholds from the script.
            check(i && i+1 < p.calls.size(), "incomplete mask capture");
            const auto& read = p.calls[i-1];
            const auto& upload = p.calls[i+1];
            check(read.op == Op::Read && read.args[0] == p.scene && read.args[1] == 1 &&
                  a[0] == 1 && a[1] == 1920 && a[2] == 1080 &&
                  upload.op == Op::Upload && upload.args[0] == 1 && upload.args[1] == p.auxiliary,
                  "unexpected mask capture");
            a[3] = a[1];
            a[4] = a[2];
            a[1] = 3840;
            a[2] = 2160;
            break;
        }
        case Op::Upload:
            check(i && p.calls[i-1].op == Op::Mask, "unpaired mask upload");
            break;
        default: break;
        }
    }
    check(finals == 1, "expected one fitted output pass");
    return p;
}
} // namespace fvp::render
