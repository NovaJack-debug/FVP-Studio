// Verify both ways a Plan obtains a text texture. No device or fonts required.
#include "../engine/hd_scene.hpp"

int main() {
    using namespace fvp;
    using namespace fvp::render;
    Plan p;
    p.textHandles[1] = 8;   // explicit allocation 7 replaced with 8
    p.textHandles[2] = 9;   // binding only, as used by the legacy text probe
    p.textHandles[3] = 5;   // reused texture, no new allocation
    for (unsigned id : {6u,7u,8u,9u}) {
        p.calls.push_back({fvp::render::Op::Alloc, {id,256,128,0,1}});
        if (id != 7 && id != 8) continue;
        GraphUpdate g{GraphAction::TextAllocate,4097,id,{241,87}};
        g.single = true;
        p.graphUpdates.push_back({p.calls.size(),id,g,{256,128}});
    }
    const auto result = doubleResources(p);
    for (const auto& c : result.calls) {
        const auto& a = c.args;
        const unsigned factor = a[0] == 6 ? 1 : 2;
        check(a[1] == 256*factor && a[2] == 128*factor, "wrong 2x allocation size");
    }
    for (const auto& g : result.graphUpdates) {
        check(equal(g.image.size,{482,174}) && equal(g.surface,{512,256}), "wrong text extent");
    }
    check(result.calls.size()==4 && result.textHandles==p.textHandles &&
          p.calls[3].args[1]==256, "unexpected change to a binding or source plan");
    return 0;
}
