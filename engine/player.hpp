#pragma once
#include "window_pump.hpp"
#include <memory>

namespace fvp {
struct PlayerOptions {
    Size canvas{}, replay{};
    unsigned limit = 0, capture = 0;
    bool fit = false, hd = false, binarySettings = false, uhdPreview = false;
    bool scripted() const { return replay.width != 0; }
    bool hidden() const { return scripted() || limit != 0; }
};

class Player {
public:
    virtual ~Player() = default;
    virtual Host& host() = 0;
    virtual void begin(const WindowPump::Startup&) = 0;
    virtual const slot::Bytes& finish(bool lastSave) = 0;
    virtual bool replay(const WindowPump::Step& step) = 0;
    virtual void run() = 0;
    virtual void report() const = 0;
    virtual const std::vector<Byte>& picture() const = 0;
};
#ifdef _WIN32
std::unique_ptr<Player> makePlayer(const Program& code, PlayerOptions options);
#else
inline std::unique_ptr<Player> makePlayer(const Program&, PlayerOptions) {
    throw std::runtime_error("play requires Windows and D3D9");
}
#endif
} // namespace fvp
