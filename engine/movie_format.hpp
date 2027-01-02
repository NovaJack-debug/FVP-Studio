#pragma once
#include "movie_frame.hpp"
#include <array>

namespace fvp::media {
// In-memory little-endian DirectShow GUIDs, usable without the Windows SDK.
using Guid = std::array<Byte,16>;
inline constexpr Guid video{0x76,0x69,0x64,0x73,0,0,0x10,0,0x80,0,0,0xaa,0,0x38,0x9b,0x71};
inline constexpr Guid rgb24{0x7d,0xeb,0x36,0xe4,0x4f,0x52,0xce,0x11,0x9f,0x53,0,0x20,0xaf,0x0b,0xa7,0x70};
inline constexpr Guid videoInfo{0x80,0x9f,0x58,0x05,0x56,0xc3,0xce,0x11,0xbf,0x01,0,0xaa,0,0x55,0x59,0x5a};
inline constexpr std::uint32_t pointerError=0x80004003u, argumentError=0x80070057u;
inline constexpr std::uint32_t failure=0x80004005u, unexpected=0x8000ffffu;

struct Type {
    Guid major{}, subtype{}, format{};
    static std::uint32_t inspect(const Type* type) {
        if (!type) return pointerError;
        if (type->format != videoInfo) return argumentError;
        return type->major == video && type->subtype == rgb24 ? 0u : failure;
    }
};

struct Clip {
    Size size{};
    std::vector<Byte> data;
    std::vector<std::int64_t> starts;
    std::int64_t duration = 0; // DirectShow units, 100 ns
    static constexpr unsigned maxFrames = 10000;
    static constexpr std::size_t maxBytes = 64u<<20;
    static constexpr std::int64_t ticksPerMs = 10000;
};
} // namespace fvp::media
