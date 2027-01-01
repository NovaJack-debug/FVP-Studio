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
    unsigned capture;
protected:
    unsigned presented = 0;
    std::vector<Byte> bmp;
    explicit Presenter(unsigned number) : capture(number) {}
    bool metrics() const { return !capture; }
    bool captureNext() const { return capture && presented + 1 == capture; }
public:
    virtual ~Presenter() = default;
    virtual void submit(const Plan& plan, Host& host, unsigned sweep, bool hd,
                        const LoadFrame* load = nullptr) = 0;
    bool done() const { return !bmp.empty(); }
    const std::vector<Byte>& picture() const {
        check(done(), "requested presentation was not reached");
        return bmp;
    }
};

#ifdef _WIN32
std::unique_ptr<Presenter> makeD3d9(unsigned capture);
#else
inline std::unique_ptr<Presenter> makeD3d9(unsigned) {
    throw std::runtime_error("D3D9 rendering requires Windows");
}
#endif
} // namespace render
} // namespace fvp
