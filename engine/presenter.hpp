#pragma once
#include "renderer.hpp"
#include <memory>

namespace fvp {
struct Host;
namespace render {
// A sink consumes commands synchronously while the VM's published text layers
// and save header still belong to this presentation, including intermediate
// presentations in a Load. A reload with no transition can end in uploads.
class Presenter {
    unsigned capture, previewIndex = 0, previews = 0;
    bool report;
protected:
    unsigned presented = 0;
    std::vector<Byte> bmp;
    explicit Presenter(unsigned number, bool trace = true) : capture(number), report(trace) {}
    bool metrics() const { return !capture && report; }
    bool readback() const { return capture || report; }
    bool captureNext() const { return capture && presented + 1 == capture; }
    bool captureThisPreview() { return previewIndex && ++previews == previewIndex; }
public:
    virtual ~Presenter() = default;
    virtual void submit(const Plan& plan, Host& host, unsigned sweep, bool hd,
                        const LoadFrame* load = nullptr) = 0;
    virtual U32 cooperative() const = 0;
    unsigned frames() const { return presented; }
    void capturePreview(unsigned index) {
        check(index && !capture && !presented, "choose one picture to capture");
        previewIndex = index;
        report = false;
    }
    bool done() const { return !bmp.empty(); }
    const std::vector<Byte>& picture() const {
        check(done(), previewIndex ? "requested preview was not reached" : "requested presentation was not reached");
        return bmp;
    }
};

#ifdef _WIN32
std::unique_ptr<Presenter> makeD3d9(unsigned capture);
std::unique_ptr<Presenter> makeHostedD3d9(void* child, unsigned capture, bool metrics);
#else
inline std::unique_ptr<Presenter> makeD3d9(unsigned) {
    throw std::runtime_error("D3D9 rendering requires Windows");
}
#endif
} // namespace render
} // namespace fvp
