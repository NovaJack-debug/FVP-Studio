#pragma once
#include "sound.hpp"
#include "movie_frame.hpp"

namespace fvp {
// The host supplies decoded RGB24 samples and/or arrival and EC_COMPLETE
// observations. A movie name from script data is never opened as a file.
struct Movie {
    std::map<std::string, std::string> sequences;
    std::map<std::string, render::MovieFrame> clips;
    std::size_t mountedBytes = 0;
    unsigned frameIndex = 0;
    bool automatic = false;
    std::string path, events;
    std::size_t cursor = 0;
    bool ready = false, playing = false, loop = false, attached = false;
    unsigned textureToken = 0, requests = 0, starts = 0, stops = 0, completed = 0, seeks = 0;
    int attenuation = 0;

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
        check(!data.empty() && !(data.size()%bytes) && data.size()/bytes <= 10000,
              "expected complete RGB24 movie frames");
        check(clips.size() < 128 && data.size() <= (256u<<20)-mountedBytes, "movie input limit");
        mountedBytes += data.size();
        clip.samples = std::make_shared<const std::vector<Byte>>(std::move(data));
        check(clips.emplace(key(name), std::move(clip)).second, "duplicate movie frame source");
    }
    void validateClips() const {
        for (const auto& item : sequences) {
            auto it = clips.find(item.first);
            check(it != clips.end(), "movie events require matching RGB24 frames");
        }
    }
    int nextEvent() const {
        if (!attached) return 0;
        if (!automatic) return cursor < events.size() ? events[cursor]-'0' : 0;
        if (!playing) return 0;
        const auto& clip = clips.at(path);
        return frameIndex < clip.samples->size()/clip.sampleBytes() ? 1 : 2;
    }
    render::MovieFrame sample() const {
        if (!attached) return {};
        auto it = clips.find(path);
        check(it != clips.end(), "movie is missing an RGB24 frame source");
        auto frame = it->second;
        frame.generation = starts;
        frame.ready = ready;
        frame.upload = (nextEvent() & 1) != 0;
        if (frame.upload) {
            check(frameIndex < frame.samples->size()/frame.sampleBytes(), "movie event exceeds RGB24 frames");
            frame.offset = std::size_t(frameIndex)*frame.sampleBytes();
        }
        return frame;
    }
    void stop() {
        if (attached) ++stops;
        ready = playing = loop = attached = false;
        events.clear();
        cursor = frameIndex = 0;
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
            if (!clips.count(path)) return {};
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
        if (event & 1) ++frameIndex;
        if (event & 2) {
            ++completed;
            if (loop) { ++seeks; frameIndex = 0; }
            else playing = false;
        }
        if (event & 1) ready = true;
    }
};
} // namespace fvp
