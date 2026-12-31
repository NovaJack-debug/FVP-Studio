#pragma once
#include "program.hpp"
#include <algorithm>
#include <array>
#include <cstring>
#include <memory>
#include <string>
#include <type_traits>
#include <utility>
#include <vector>

// A slot is an uncompressed stream without a magic, schema version, thumbnail
// dimensions or global count. The caller supplies the latter two. All numbers
// below are little endian. This reader never evaluates a PC or opens an asset.
namespace fvp::slot {
using U16 = std::uint16_t;
using U32 = std::uint32_t;
using Bytes = std::vector<Byte>;
template<std::size_t N> using Block = std::array<Byte, N>;
using Positions = std::vector<std::pair<const char*, std::size_t>>;

class Codec {
    // The top-level byte and aggregate allocation limits are model limits.
    static constexpr std::size_t limit = 64u << 20;
    const Bytes* input;
    std::size_t cursor = 0, budget = 128u << 20;
    void need(std::size_t n) const {
        check(n <= (input ? input->size() : limit) - cursor, "truncated or oversized slot");
    }

public:
    Bytes output;
    Positions positions;
    explicit Codec(const Bytes* data = nullptr) : input(data) {
        check(!data || data->size() <= limit, "oversized slot");
    }
    bool reading() const { return input != nullptr; }
    void mark(const char* section) { positions.emplace_back(section, cursor); }
    void finish() {
        mark("end");
        check(!input || cursor == input->size(), "trailing slot data");
    }
    void raw(Byte* ptr, std::size_t n) {
        if (!n) return;
        need(n);
        if (input) std::memcpy(ptr, input->data() + cursor, n);
        else output.insert(output.end(), ptr, ptr+n);
        cursor += n;
    }
    template<std::size_t N> void raw(Block<N>& b) { raw(b.data(), N); }
    void operator()(Byte& n) { raw(&n, 1); }
    void operator()(U16& n) {
        Byte a[2]{Byte(n), Byte(n >> 8)};
        raw(a, 2);
        if (input) n = U16(a[0] | (a[1] << 8));
    }
    void operator()(U32& n) {
        Byte a[4]{Byte(n), Byte(n >> 8), Byte(n >> 16), Byte(n >> 24)};
        raw(a, 4);
        if (input) n = U32(a[0]) | (U32(a[1]) << 8) | (U32(a[2]) << 16) | (U32(a[3]) << 24);
    }
    template<class T, std::size_t N> void operator()(std::array<T,N>& items) {
        if constexpr (std::is_same_v<T,Byte>) raw(items);
        else for (auto& item : items) (*this)(item);
    }
    template<class T> void operator()(T& item) { item.fields(*this); }
    template<class T, class... Args> void operator()(T& first, Args&... rest) {
        (*this)(first);
        ((*this)(rest), ...);
    }
    template<class T> void count(std::vector<T>& items, std::size_t size,
                                 std::size_t minimum, std::size_t maxCount) {
        check(size <= maxCount && size <= budget / sizeof(T), "slot collection too large");
        need(size * minimum);
        budget -= size * sizeof(T);
        if (input) items.resize(size);
        else check(size == items.size(), "wrong slot collection length");
        if constexpr (std::is_same_v<T,Byte>) raw(items.data(), items.size());
        else for (auto& item : items) (*this)(item);
    }
    template<class T> void list(std::vector<T>& items, std::size_t minimum, std::size_t maxCount) {
        U32 len = U32(items.size());
        (*this)(len);
        count(items, len, minimum, maxCount);
    }
    // A label has no terminator. A pooled string includes its final zero.
    // Empty sentinel and allocated empty string have lengths 0 and 1.
    void string(Bytes& bytes, bool terminated = true) {
        U16 len = U16(bytes.size());
        (*this)(len);
        count(bytes, len, 1, terminated ? 65535 : 32767);
        if (terminated && len) check(bytes.back() == 0, "missing slot string terminator");
    }
};

struct Cell {
    // The upper 24 bits of the tag word include frame data or padding.
    U32 tag = 0, bits = 0;
    void fields(Codec& io) { io(tag, bits); }
};
struct Task {
    std::array<Cell, 256> stack{};
    Cell result;
    U32 state = 0, wait = 0;
    Byte yielded = 0;
    U32 pc = 0, sp = 0, bp = 0;
    std::array<U16, 128> strings{};
    std::array<U16, 256> tables{};
    void fields(Codec& io) {
        io(stack, result, state, wait, yielded, pc, sp, bp, strings, tables);
        check(sp <= 256 && bp <= 256 && (!state || bp <= sp || !sp), "invalid saved stack");
    }
};
struct Pair {
    Cell value;
    U32 key = 0;
    void fields(Codec& io) { io(value, key); }
};
struct Table {
    U32 growth = 16, probe = 0;
    std::vector<Pair> items;
    void fields(Codec& io) {
        U32 n = U32(items.size());
        io(n, growth, probe);
        io.count(items, n, 12, 1u << 20);
    }
};
struct String {
    Bytes data;
    void fields(Codec& io) { io.string(data); }
    std::string text() const {
        return data.empty() ? std::string{} : std::string(data.begin(), data.end()-1);
    }
};
template<class T, std::size_t N> struct Pool {
    U32 used = 0;
    std::array<T,N> objects;
    std::array<U16,N> order{}, refs{};
    Pool() { for (U16 i = 0; i < N; ++i) order[i] = i; }
    void fields(Codec& io) {
        io(used, objects, order, refs);
        check(used <= N, "invalid pool size");
        // Entries before used may repeat. Only the free tail is consulted.
        for (unsigned i = used; i < N; ++i) check(order[i] < N, "invalid free slot index");
    }
};
struct Timer {
    Byte active = 0;
    U32 ticks = 0, limit = 0;
    void fields(Codec& io) { io(active, ticks, limit); }
};
struct HistoryLine {
    Bytes first, second;
    U32 number = 0xffffffff;
    void fields(Codec& io) {
        io.list(first, 1, 1u << 24);
        io.list(second, 1, 1u << 24);
        io(number);
    }
};
struct GlyphSize {
    U32 size = 0;
    String path;
    void fields(Codec& io) { io(size, path); }
};
struct Gaiji {
    std::vector<U16> name;
    std::vector<GlyphSize> images;
    void fields(Codec& io) {
        io.list(name, 2, 1u << 20);
        io.list(images, 6, 65536);
    }
};
struct Graph {
    Byte ready = 0, fromFile = 0;
    String path;
    Block<3> tone{};
    U16 width = 0, height = 0;
    Byte single = 0;
    void fields(Codec& io) {
        io(ready);
        if (!ready) return;
        io(fromFile);
        if (fromFile) io(path, tone);
        else io(width, height);
        io(single);
    }
};
struct Part {
    Byte active = 0;
    U16 first = 0, second = 0;
    String path;
    Block<4> settings{};
    void fields(Codec& io) {
        io(active);
        if (active) io(first, second, path, settings);
    }
};
struct Text {
    Byte allocated = 0;
    Graph image;
    std::vector<U16> words;
    U32 wordCount = 0;
    Block<40> current{};
    std::vector<Block<40>> styles;
    U32 formatCount = 0;
    Block<4> flags{};
    U16 width = 0, height = 0;
    U32 speed = 0, extra = 0;
    U16 x = 0, y = 0;
    std::vector<U16> suspend;
    void fields(Codec& io) {
        io(allocated);
        if (!allocated) return;
        io(image);
        io.list(words, 2, 1u << 20);
        io(wordCount, current);
        io.list(styles, 40, 1u << 18);
        io(formatCount, flags, width, height, speed, extra, x, y);
        io.list(suspend, 2, 1u << 23);
    }
};
struct Movie {
    Byte active = 0, option = 0;
    String path;
    void fields(Codec& io) {
        io(active);
        if (active) io(option, path);
    }
};
struct Sound {
    Byte volume = 100, type = 0, loaded = 0, silent = 0, requested = 0, repeat = 0;
    String path;
    void fields(Codec& io) {
        io(volume, type, loaded);
        if (loaded) io(path);
        io(silent, requested, repeat);
    }
};
struct Snow {
    Byte active = 0;
    std::array<U32,17> params{};
    void fields(Codec& io) { io(active, params); }
};

// The pool cursor follows the index array. Inactive tracks may contain
// stale data, so a structural round trip keeps all fields in every record.
template<class T, std::size_t N> struct Tracks {
    std::array<T,N> entries{};
    std::array<U16,N> order{};
    U16 used = 0;
    Tracks() { for (U16 i = 0; i < N; ++i) order[i] = i; }
    void fields(Codec& io) {
        io(entries, order, used);
        check(used <= N, "invalid track count");
        for (unsigned i = used; i < N; ++i) check(order[i] < N, "invalid free track index");
    }
};
struct PartTrack {
    Byte active = 0;
    U16 slot = 0;
    Byte part = 0, frame = 0, extra = 0;
    U32 elapsed = 0, duration = 0;
    void fields(Codec& io) { io(active, slot, part, frame, extra, elapsed, duration); }
};
struct AlphaTrack {
    Byte active = 0, resist = 0;
    U16 slot = 0;
    Byte from = 0, to = 0, mode = 0;
    U16 node = 0;
    U32 elapsed = 0, duration = 0;
    void fields(Codec& io) { io(active, resist, slot, from, to, mode, node, elapsed, duration); }
};
struct FrameTrack {
    Byte mode = 0;
    U16 slot = 0;
    Byte count = 0, current = 0;
    U16 node = 0, left = 0;
    std::array<U16,256> links{}, durations{};
    void fields(Codec& io) { io(mode, slot, count, current, node, left, links, durations); }
};
template<std::size_t N> struct Movement {
    Byte curve = 0, resist = 0;
    U16 slot = 0, node = 0;
    // Position stores x0,y0,x1,y1. Scale stores x0,x1,y0,y1.
    std::array<U16,N> values{};
    U32 elapsed = 0, duration = 0;
    void fields(Codec& io) { io(curve, resist, slot, node, values, elapsed, duration); }
};
struct LipTrack {
    Byte state = 0;
    U16 slot = 0;
    Byte phase = 0, audio = 0;
    U16 node = 0, left = 0;
    std::array<U16,4> links{}, durations{};
    void fields(Codec& io) { io(state, slot, phase, audio, node, left, links, durations); }
};
struct Camera {
    Byte curve = 0, resist = 0, paused = 0;
    std::array<U16,3> from{}, to{};
    U32 elapsed = 0, duration = 0;
    std::array<U32,3> current{};
    void fields(Codec& io) { io(curve, resist, paused, from, to, elapsed, duration, current); }
};

struct File {
    U16 year = 0;
    Block<5> date{};
    std::array<Bytes,3> labels;
    Bytes thumbnail;
    std::vector<Cell> globals;
    std::array<Task,32> tasks;
    U32 cursor = 0;
    Pool<String,128> strings;
    Pool<Table,256> tables;
    Byte suspended = 0;
    std::array<Timer,16> timers;
    std::array<U32,256> palette{};
    U32 historyCount = 1, historyCursor = 0;
    std::array<HistoryLine,100> history;
    std::vector<Gaiji> gaiji;
    std::array<Graph,4096> graphs;
    std::array<Part,64> parts;
    // Preserve every byte of unmodelled fields, including inactive records.
    std::array<Block<52>,4096> primitives{};
    Tracks<PartTrack,8> partTracks;
    Tracks<AlphaTrack,256> alpha;
    Tracks<FrameTrack,32> frames;
    Tracks<Movement<4>,4096> position;
    Tracks<Movement<2>,512> rotation;
    Tracks<Movement<4>,512> scale;
    Tracks<Movement<2>,512> depth;
    Tracks<LipTrack,4> lips;
    Camera cameraTrack;
    U32 exitGroup = 0;
    std::array<Text,32> text;
    Movie movie;
    std::array<Sound,256> sound;
    std::array<Snow,2> snow;
    Block<2> input{};

    void fields(Codec& io, Size thumb, unsigned globalCount) {
        check(thumb.width >= 20 && thumb.width <= 200 && thumb.height >= 15 && thumb.height <= 150,
              "invalid slot thumbnail dimensions");
        io.mark("date"); io(year, date);
        io.mark("labels");
        for (auto& label : labels) io.string(label, false);
        io.mark("thumbnail"); io.count(thumbnail, thumb.width * thumb.height * 4, 1, 120000);
        io.mark("globals"); io.count(globals, globalCount, 8, 65535);
        io.mark("threads"); io(tasks);
        io.mark("cursor"); io(cursor);
        check(cursor <= 32, "invalid slot cursor");
        io.mark("strings"); io(strings);
        io.mark("tables"); io(tables);
        io.mark("timers"); io(suspended, timers);
        io.mark("palette"); io(palette);
        io.mark("history"); io(historyCount, historyCursor, history);
        io.mark("gaiji"); io.list(gaiji, 8, 65536);
        io.mark("graphs"); io(graphs);
        io.mark("parts"); io(parts);
        io.mark("primitives"); io(primitives);
        io.mark("partTracks"); io(partTracks);
        io.mark("alpha"); io(alpha);
        io.mark("frames"); io(frames);
        io.mark("position"); io(position);
        io.mark("rotation"); io(rotation);
        io.mark("scale"); io(scale);
        io.mark("depth"); io(depth);
        io.mark("lips"); io(lips);
        io.mark("cameraTrack"); io(cameraTrack);
        io.mark("exitGroup"); io(exitGroup);
        io.mark("text"); io(text);
        io.mark("movie"); io(movie);
        io.mark("sound"); io(sound);
        io.mark("snow0"); io(snow[0]);
        io.mark("snow1"); io(snow[1]);
        io.mark("input"); io(input);
        io.finish();
    }

    static std::unique_ptr<File> read(const Bytes& bytes, Size thumb, unsigned globals,
                                      Positions* positions = nullptr) {
        Codec source(&bytes);
        auto result = std::make_unique<File>();
        result->fields(source, thumb, globals);
        if (positions) *positions = std::move(source.positions);
        return result;
    }
    Bytes encode(Size thumb, unsigned globalCount, Positions* positions = nullptr) {
        Codec target;
        fields(target, thumb, globalCount);
        if (positions) *positions = std::move(target.positions);
        return std::move(target.output);
    }
};
} // namespace fvp::slot
