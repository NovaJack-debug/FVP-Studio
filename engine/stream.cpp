#include "stream.hpp"
#include <algorithm>
#include <charconv>
#include <string_view>
#include <utility>

// stb handles the container, books and packets. Match the original transform
// and overlap precision before the FVP voice writes interleaved PCM.
#include "../third_party/xiph-mdct/mdct.hpp"
#define FVP_VORBIS_TRANSFORM
#define STB_VORBIS_NO_STDIO
#define STB_VORBIS_NO_PUSHDATA_API
#if defined(__clang__)
#pragma clang diagnostic push
#pragma clang diagnostic ignored "-Wtautological-compare"
#endif
#include "../third_party/stb_vorbis.c"
#if defined(__clang__)
#pragma clang diagnostic pop
#endif

namespace fvp::audio {
static_assert(sizeof(short) == 2);

struct Stream::Codec {
    std::vector<Byte> bytes;
    stb_vorbis* handle;
    explicit Codec(std::vector<Byte> source) : bytes(std::move(source)), handle(nullptr) {
        check(bytes.size() >= 58 && bytes.size() <= (64u<<20), "unsupported Ogg size");
        int error = 0;
        handle = stb_vorbis_open_memory(bytes.data(), int(bytes.size()), &error, nullptr);
        check(handle, "cannot open Vorbis stream");
    }
    ~Codec() { stb_vorbis_close(handle); }
};

Stream::Stream(std::vector<Byte> bytes, bool repeat, VoiceMemory previous)
    : codec(std::make_unique<Codec>(std::move(bytes))), ring(capacity/2),
      startFrame(previous.startFrame), endFrame(previous.endFrame),
      lastPlay(previous.lastPlay), stopAt(previous.stopAt), loop(repeat) {
    const auto info = stb_vorbis_get_info(codec->handle);
    check(info.channels == 1 || info.channels == 2, "unsupported Vorbis channels");
    channels = U32(info.channels);
    rate = info.sample_rate;
    frames = stb_vorbis_stream_length_in_samples(codec->handle);
    check(frames && rate && rate <= 192000, "invalid Vorbis duration or rate");
    const auto comments = stb_vorbis_get_comment(codec->handle);
    for (int i = 0; i < comments.comment_list_length; ++i) {
        std::string_view s = comments.comment_list[i];
        const auto field = [&](std::string_view prefix, U32& dest) {
            if (s.size() <= prefix.size() || s.substr(0, prefix.size()) != prefix) return;
            U32 n = 0;
            auto result = std::from_chars(s.data()+prefix.size(), s.data()+s.size(), n);
            check(result.ec == std::errc{} && result.ptr == s.data()+s.size(), "invalid loop point");
            dest = n;
        };
        field("LOOPSTART=", startFrame);
        field("LOOPEND=", endFrame);
    }
    check(!loop || startFrame < (endFrame ? std::min(endFrame, frames) : frames),
          "invalid Vorbis loop interval");
    event("format", {rate, channels, 16, capacity, 0x580a0});
}

Stream::~Stream() = default;

void Stream::seek(U32 pos) {
    check(pos < frames && stb_vorbis_seek(codec->handle, pos), "Vorbis seek failed");
    position = pos;
    event("seek", {pos});
}

Stream::U32 Stream::read(U32 offset, U32 bytes) {
    const auto align = channels*2;
    // A shorter replacement may reach physical EOF before a retained LOOPEND.
    const U32 limit = loop && endFrame ? std::min(endFrame, frames) : frames;
    U32 total = 0;
    while (total < bytes) {
        if (position == limit) {
            if (!loop) break;
            seek(startFrame);
        }
        const U32 take = std::min((bytes-total)/align, limit-position);
        auto* dst = ring.data()+(offset+total)/2;
        const int n = stb_vorbis_get_samples_short_interleaved(codec->handle, int(channels),
                                                               dst, int(take*channels));
        check(n > 0 && U32(n) <= take, "short Vorbis source");
        position += U32(n);
        total += U32(n)*align;
    }
    event("read", {total});
    decoded += total;
    return total;
}

void Stream::clear(U32 offset, U32 bytes) {
    if (bytes == 0) return;
    std::fill_n(ring.data()+offset/2, bytes/2, short(0));
    event("zero", {offset, bytes});
}

void Stream::refill(U32 play, U32 write, bool initial, bool lost) {
    event("cursor", {play, write});
    if (initial) next = write;
    // Unsigned comparison is intentional. Only the play < write <= next
    // branch explicitly adds one lap before subtracting the fill position.
    const U32 available = play-next + (next >= write && play < write ? capacity : 0u);
    if (initial || available >= chunk) {
        event("lock", {next, chunk, lost ? lostBuffer : 0u});
        if (lost) state = 1;
        else {
            const U32 first = std::min(capacity-next, chunk), second = chunk-first;
            U32 total = 0;
            auto part = [&](U32 pos, U32 bytes, bool pad) {
                if (!bytes) return;
                const U32 n = pad ? 0 : read(pos, bytes);
                clear(pos+n, bytes-n);
                total += n;
                const auto p = ring.begin()+pos/2;
                nonzero += std::count_if(p, p+bytes/2, [](short x) { return x != 0; });
            };
            part(next, first, atEnd);
            // A short first segment also silences the second part of a split lock.
            part(0, second, atEnd || total < first);
            if (!atEnd && total != chunk) {
                atEnd = 1;
                lastPlay = play;
                stopAt = next+total; // stored before wrapping the next write position
            }
            event("unlock", {first, second});
            filled += chunk;
            next = (next+chunk)%capacity;
        }
    }
    if (atEnd && (lastPlay < stopAt ? play >= stopAt || play < lastPlay
                                    : play >= stopAt && play < lastPlay)) {
        event("stop");
        state = status = 0;
    }
}

void Stream::appendUnlock(std::vector<Byte>& pcm) const {
    check(filled && next < capacity, "missing stream lock");
    // Restore the logical order of the two DirectSound Lock spans. The
    // destination is interleaved signed PCM16, including final zero fill.
    const U32 first = (next + capacity - chunk) % capacity;
    const auto at = pcm.size();
    pcm.resize(at + chunk);
    for (U32 i = 0; i < chunk; i += 2) {
        const auto v = std::uint16_t(ring[((first + i) % capacity)/2]);
        pcm[at+i] = Byte(v);
        pcm[at+i+1] = Byte(v >> 8);
    }
}

void Stream::start(U32 play, U32 write, Reply reply) {
    check(!worker, "stream already started");
    check(play < capacity && write < capacity && !(play % (2*channels)) && !(write % (2*channels)),
          "invalid sound cursor");
    event("stop");
    event("rewind");
    seek(0);
    state = 2;
    atEnd = 0;
    refill(play, write, true, reply == Reply::Lost);
    event("play", {1});
    status = 3;
    worker = true;
    event("worker");
}

void Stream::tick(U32 play, U32 write, Reply reply) {
    check(worker, "stream worker not running");
    check(play < capacity && write < capacity && !(play % (2*channels)) && !(write % (2*channels)),
          "invalid sound cursor");
    calls.clear();
    event("wait", {10});
    if (state == 1) {
        event("restore", {reply == Reply::Busy ? lostBuffer : 0u});
        if (reply != Reply::Busy) state = 2;
    }
    if (state == 2) refill(play, write, false, reply == Reply::Lost);
}

void Stream::stop() {
    calls.clear();
    event("stop");
    status = 0;
    if (!worker) return;
    event("signal");
    event("join", {5000});
    event("close");
    worker = false;
}
} // namespace fvp::audio
