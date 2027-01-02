#pragma once
#include "sound.hpp"
#include "wmv.hpp"
#include <functional>

namespace fvp {
// The host supplies decoded RGB24 samples and/or arrival and EC_COMPLETE
// observations. A movie name from script data is never opened as a file.
struct Movie {
    std::map<std::string, std::string> sequences;
    std::map<std::string, render::MovieFrame> clips;
    // Timed clips use DirectShow's 100 ns units. An entry contains the
    // start of every frame and one final end-of-stream position.
    using Timeline = std::vector<std::int64_t>;
    std::map<std::string, Timeline> clocks;
    std::map<std::string,std::filesystem::path> files;
    std::unique_ptr<media::Source> stream;
    std::int64_t ticks = 0;
    std::size_t peakStreamBytes = 0;
    unsigned queued = 0;
    int pending = 0;
    std::size_t mountedBytes = 0;
    unsigned frameIndex = 0;
    bool automatic = false;
    std::string path, events;
    std::size_t cursor = 0;
    bool ready = false, playing = false, loop = false, attached = false;
    unsigned textureToken = 0, requests = 0, starts = 0, stops = 0, completed = 0, seeks = 0;
    int attenuation = 0;
    std::uint64_t arrivals = 0, replacements = 0;

    static std::string key(std::string_view name) {
        check(name.size() < 255, "movie name too long");
        auto result = "root/" + std::string(name);
        std::replace(result.begin(), result.end(), '/', '\\');
        return result;
    }
    void fixture(std::string_view name, std::string pattern) {
        check(!pattern.empty() && pattern.size() <= 10000
              && pattern.find_first_not_of("0123") == std::string::npos, "invalid movie event sequence");
        check(sequences.size() < 128 && sequences.emplace(key(name), std::move(pattern)).second,
              "duplicate or excess movie fixtures");
    }
    void rgb(std::string_view name, Size size, std::vector<Byte> data) {
        render::MovieFrame clip{size};
        const auto bytes = clip.sampleBytes();
        check(!data.empty() && !(data.size()%bytes) && data.size()/bytes <= media::Clip::maxFrames,
              "expected complete RGB24 movie frames");
        check(clips.size() < 128 && data.size() <= (256u<<20)-mountedBytes, "movie input limit");
        mountedBytes += data.size();
        clip.samples = std::make_shared<const std::vector<Byte>>(std::move(data));
        check(clips.emplace(key(name), std::move(clip)).second, "duplicate movie frame source");
    }
    void timeline(std::string_view name, Timeline values) {
        check(values.size() >= 2 && values.size() <= media::Clip::maxFrames+1 &&
              values.front() >= 0 && values.back() <= 864000000000LL &&
              std::adjacent_find(values.begin(),values.end(),std::greater_equal<>()) == values.end(),
              "expected increasing movie timestamps");
        check(clocks.size() < 128 && clocks.emplace(key(name),std::move(values)).second,
              "duplicate or excess movie timelines");
    }
    bool mounted() const { return !clips.empty() || !files.empty(); }
    bool timed() const { return !clocks.empty() || !files.empty(); }
    void file(std::string_view name, const std::filesystem::path& source) {
        check(files.size()<128 && files.emplace(key(name),media::localWmv(source)).second,
              "duplicate or excess WMV mount");
    }
    void validateClips() const {
        for (const auto& item : files) {
            check(!clips.count(item.first) && !sequences.count(item.first) && !clocks.count(item.first),
                  "WMV mount already supplies frames and timestamps");
        }
        for (const auto& item : clocks) {
            auto it = clips.find(item.first);
            check(it != clips.end() && it->second.samples->size()/it->second.sampleBytes()+1==item.second.size(),
                  "movie timestamps do not match RGB24 frames");
            check(!sequences.count(item.first),"choose movie timestamps or events");
        }
        for (const auto& item : sequences) {
            auto it = clips.find(item.first);
            check(it != clips.end(), "movie events require matching RGB24 frames");
        }
    }
    void elapse(std::int64_t elapsed) {
        if (!playing || elapsed<=0 || !timed()) return;
        if (stream) {
            ticks += std::min(elapsed,media::Source::limit-ticks);
            return;
        }
        auto it = clocks.find(path);
        if (it != clocks.end()) ticks += std::min(elapsed,it->second.back()-ticks);
    }
    unsigned due(const Timeline& timeline) const {
        return unsigned(std::upper_bound(timeline.begin(),timeline.end()-1,ticks)-timeline.begin());
    }
    unsigned sourceEnd() const {
        if (stream) return queued;
        auto it = clocks.find(path);
        return it == clocks.end() ? frameIndex+1 : due(it->second);
    }
    int nextEvent() const {
        if (!attached) return 0;
        if (stream) return pending;
        if (!automatic) return cursor < events.size() ? events[cursor]-'0' : 0;
        if (!playing) return 0;
        auto it = clocks.find(path);
        if (it != clocks.end())
            return (due(it->second)>frameIndex ? 1 : 0) | (ticks>=it->second.back() ? 2 : 0);
        const auto& clip = clips.at(path);
        return frameIndex < clip.samples->size()/clip.sampleBytes() ? 1 : 2;
    }
    render::MovieFrame sample() {
        if (!attached) return {};
        if (stream) {
            render::MovieFrame frame{stream->size()};
            frame.generation = starts;
            frame.ready = ready;
            media::Sample latest;
            queued = frameIndex;
            while (playing && stream->take(ticks,latest)) ++queued;
            peakStreamBytes = std::max(peakStreamBytes,stream->storage());
            frame.samples = std::move(latest.data);
            frame.upload = bool(frame.samples);
            pending = int(frame.upload);
            if (playing && stream->ended() && ticks>=stream->duration()) pending |= 2;
            return frame;
        }
        auto it = clips.find(path);
        check(it != clips.end(), "movie is missing an RGB24 frame source");
        auto frame = it->second;
        frame.generation = starts;
        frame.ready = ready;
        frame.upload = (nextEvent() & 1) != 0;
        if (frame.upload) {
            const auto end = sourceEnd();
            check(end && end <= frame.samples->size()/frame.sampleBytes(), "movie event exceeds RGB24 frames");
            // One texture is reused. Only the newest due sample can be seen.
            frame.offset = std::size_t(end-1)*frame.sampleBytes();
        }
        return frame;
    }
    void stop() {
        if (attached) ++stops;
        ready = playing = loop = attached = false;
        stream.reset();
        pending = 0;
        queued = 0;
        events.clear();
        cursor = frameIndex = 0;
        ticks = 0;
        automatic = false;
    }
    Value start(const Value* a, const Values& values, const SoundBank& sound) {
        if (!a[0].text()) return {};
        return startPath(key(values.text(a[0])), !a[1].is(Tag::Nil), sound);
    }
    Value startPath(std::string savedPath, bool repeat, const SoundBank& sound) {
        stop();
        ++requests;
        path = std::move(savedPath);
        auto it = sequences.find(path);
        if (it == sequences.end()) {
            auto file = files.find(path);
            if (file!=files.end()) stream=media::openWmv(file->second);
            else if (!clips.count(path)) return {};
            automatic = true;
        } else events = it->second;
        attached = playing = true;
        textureToken = 1;
        loop = repeat;
        ++starts;
        const float volume = float(double(sound.master*sound.levels[1])/100.0);
        const float ratio = float(double(volume)/100.0);
        attenuation = ratio == 0 ? -10000 : int(float(3000.0*float(std::log10(double(ratio)))));
        return Value::boolean(true);
    }
    Value state(Value index) const {
        if (!within(index, 0, 1)) return {};
        return Value::boolean(index.bits == 0 ? ready : !playing);
    }
    void advance() {
        if (!attached) return;
        const int event = nextEvent();
        if (!automatic && cursor < events.size()) ++cursor;
        if (event & 1) {
            const auto end = sourceEnd();
            arrivals += end-frameIndex;
            replacements += end-frameIndex-1;
            frameIndex = end;
        }
        if (event & 2) {
            ++completed;
            if (loop) {
                if (stream) stream->rewind();
                ++seeks;
                frameIndex = 0;
                ticks = 0;
            }
            else playing = false;
        }
        if (event & 1) ready = true;
        pending = 0;
    }
};
} // namespace fvp
