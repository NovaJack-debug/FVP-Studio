#pragma once
#include "program.hpp"
#include <cstdint>
#include <memory>
#include <vector>

namespace fvp::audio {
// The game and decoder run on different clocks. The caller supplies playback
// and write cursors for a single worker wake, never a host audio interface.
// Stored on the EXE's Voice even when its decoder and buffer are released.
// A later file replaces only the loop comment fields that are present.
struct VoiceMemory {
    std::uint32_t startFrame = 0, endFrame = 0, lastPlay = 0, stopAt = 0;
};

class Stream {
    using U32 = std::uint32_t;
    struct Codec;
    std::unique_ptr<Codec> codec;
    std::vector<short> ring;
    void seek(U32 pos);
    U32 read(U32 offset, U32 bytes);
    void clear(U32 offset, U32 bytes);
    void refill(U32 play, U32 write, bool initial, bool lost);
public:
    static constexpr U32 capacity = 705600, chunk = 176400, lostBuffer = 0x88780096;
    enum class Reply { Ok, Lost, Busy };
    struct Wake { U32 channel, play, write; Reply reply; };
    struct Event { const char* name; std::vector<U32> args; };
    std::vector<Event> calls;
    U32 channels = 0, rate = 0, frames = 0, startFrame = 0, endFrame = 0;
    U32 position = 0, state = 0, next = 0, atEnd = 0, lastPlay = 0, stopAt = 0, status = 0;
    std::uint64_t decoded = 0, filled = 0, nonzero = 0;
    bool loop = false, worker = false;

    explicit Stream(std::vector<Byte> bytes, bool repeat, VoiceMemory previous = {});
    VoiceMemory retained() const { return {startFrame, endFrame, lastPlay, stopAt}; }
    ~Stream();
    void start(U32 play = 0, U32 write = 0, Reply reply = Reply::Ok);
    void tick(U32 play, U32 write, Reply reply);
    void stop();
    void appendUnlock(std::vector<Byte>& pcm) const;
    void event(const char* name, std::initializer_list<U32> args = {}) {
        check(calls.size() < 8192, "stream event budget");
        calls.push_back({name, args});
    }
};
} // namespace fvp::audio
