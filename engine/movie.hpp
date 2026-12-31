#pragma once
#include "sound.hpp"

namespace fvp {
// An in-memory DirectShow boundary. The host supplies only frame-ready
// and EC_COMPLETE observations. A movie name is never opened as a file.
struct Movie {
    std::map<std::string, std::string> sequences;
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
    void stop() {
        if (attached) ++stops;
        ready = playing = loop = attached = false;
        events.clear();
        cursor = 0;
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
        if (it == sequences.end()) return {};
        events = it->second;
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
        if (!attached || cursor == events.size()) return;
        const int event = events[cursor++] - '0';
        if (event & 2) {
            ++completed;
            if (loop) ++seeks;
            else playing = false;
        }
        if (event & 1) ready = true;
    }
};
} // namespace fvp
