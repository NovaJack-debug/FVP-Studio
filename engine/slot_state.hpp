#pragma once
#include "context.hpp"

namespace fvp {
// Temporary values while translating between VM state and the slot stream.
// Resource images and text pages are rebuilt independently from their descriptors.
struct SaveState {
    std::vector<Value> globals;
    std::array<Thread, 32> threads;
    Values values;
    std::array<Timer, 16> timers;
    bool suspended;
    std::array<std::uint32_t, 256> palette;
    Backlog backlog;
    std::array<Primitive, 4096> primitives;
    Motion motion;
    Lips lips;
    std::array<int, 3> camera;
    int exitGroup;
    std::array<Snow, 2> snow;
    bool mask, cursor;
    std::size_t bytes;
    Size thumb;
    std::map<int, slot::Graph> graphs;
    std::map<int, slot::Part> sheets;
    std::array<PartTrack,8> partTracks;
    std::array<unsigned,8> partOrder;
    unsigned partCount;
    std::array<slot::Sound,256> sound;
    slot::Movie movie;
    std::vector<slot::Gaiji> gaiji;
    std::array<slot::Text,32> text;

    slot::String assetName(const std::string& path) {
        if (path.empty()) return {};
        slot::String value;
        value.data.assign(path.begin(), path.end());
        value.data.push_back(0);
        bytes += value.data.size();
        return value;
    }

    explicit SaveState(const Program& program) : values(program), bytes(0) {}

    SaveState(const std::vector<Value>& vars, unsigned count, const std::array<Thread, 32>& tasks,
              const Values& v, const Host& host)
        : globals(vars.begin(), vars.begin() + count), threads(tasks), values(v),
          timers(host.clock.timers), suspended(host.clock.suspended), palette(host.display.palette),
          backlog(host.backlog), primitives(host.display.primitives), motion(host.motion),
          lips(host.lips), camera(host.display.camera), exitGroup(host.display.exitGroup),
          snow(host.display.snow), mask(host.input.mask), cursor(host.input.visible),
          bytes(sizeof(SaveState) + v.storage() + count * sizeof(Value)),
          thumb(host.display.thumbnail), partTracks(host.parts.tracks), partOrder(host.parts.free),
          partCount(host.parts.used) {
        for (unsigned i = 0; i < text.size(); ++i) {
            const auto& t = host.display.text[i];
            if (!t.allocated) continue;
            const auto& b = host.typeset.buffers[i];
            auto& target = text[i];
            target.allocated = 1;
            for (const auto& run : b.runs) {
                target.words.push_back(1);
                target.words.insert(target.words.end(), run.words.begin(), run.words.end());
                target.styles.push_back(run.format);
            }
            target.wordCount = b.words;
            target.current = TextRun::pack(t);
            target.formatCount = unsigned(b.runs.size());
            target.flags = {Byte(b.owner), Byte(t.pending), Byte(t.skip), Byte(t.pause)};
            target.width = slot::U16(t.width);
            target.height = slot::U16(t.height);
            target.speed = unsigned(t.speed);
            target.x = slot::U16(t.x);
            target.y = slot::U16(t.y);
            target.suspend = t.suspendChars;
            bytes += 2*(target.words.capacity()+target.suspend.capacity()) + 40*target.styles.capacity();
        }
        for (const auto& [id, image] : host.images) {
            if (image.pixels.empty() || !host.graphs.test(id)) continue;
            auto& g = graphs[id];
            g.ready = 1;
            g.fromFile = !image.path.empty();
            g.single = image.single;
            if (g.fromFile) {
                g.path = assetName(image.path);
                for (int i = 0; i < 3; ++i) g.tone[i] = Byte(image.color[i]);
            } else {
                g.width = slot::U16(image.width);
                g.height = slot::U16(image.height);
            }
            bytes += sizeof(g) + 64;
        }
        for (const auto& [id, image] : host.parts.sheets) {
            if (image.pixels.empty()) continue;
            auto& s = sheets[id];
            const auto& part = host.parts.slots.at(id);
            s.active = 1;
            s.first = slot::U16(part.graph);
            s.second = slot::U16(part.selected);
            s.path = assetName(image.path);
            for (int i = 0; i < 3; ++i) s.settings[i] = Byte(image.color[i]);
            s.settings[3] = part.paused;
            bytes += sizeof(s) + 64;
        }
        for (unsigned i = 0; i < sound.size(); ++i) {
            const auto& c = host.sound.channels[i];
            sound[i] = {Byte(c.volume), Byte(c.type), Byte(c.loaded), Byte(c.silent),
                        Byte(c.requested), Byte(c.repeat), c.loaded ? assetName(c.path) : slot::String{}};
        }
        if (host.movie.playing) movie = {1, Byte(host.movie.loop), assetName(host.movie.path)};
        for (const auto& source : host.gaiji.groups) {
            gaiji.emplace_back();
            auto& group = gaiji.back();
            group.name = source.spelling;
            bytes += sizeof(group) + group.name.size()*2;
            for (const auto& g : source.variants) {
                group.images.push_back({unsigned(g.size), assetName(g.path)});
                bytes += sizeof(slot::GlyphSize);
            }
        }
        for (const auto& line : backlog.lines)
            for (const auto& text : line.fields) bytes += text.size();
        for (const auto& f : snow) bytes += f.flakes.size() * (sizeof(Flake)+sizeof(int));
        for (const auto* tracks : {&motion.alpha, &motion.move, &motion.angle, &motion.scale, &motion.depth})
            bytes += tracks->size() * (sizeof(Tween) + 64);
        for (const auto& item : motion.animations)
            bytes += item.second.frames.size() * sizeof(Animation::Frame) + sizeof(Animation) + 64;
    }

    void restoreImages(Host& host) const {
        auto& res = host.resources;
        auto& folder = host.platform.projectFolder;
        auto record = [&]() { host.saves.reloads.push_back(std::exchange(res.last, {})); };
        host.gaiji = {};
        for (const auto& group : gaiji) {
            for (const auto& variant : group.images) {
                host.gaiji.loadVariant(group.name, int(variant.size), variant.path.text(), res, folder);
                record();
            }
        }
        // 0x291D9 skips an absent Graph. It leaves a newer binding in that
        // slot usable. Parts, in contrast, frees an absent sheet (0x2D851).
        if (res.enabled()) host.parts.sheets.clear();
        else for (auto& entry : host.parts.sheets) entry.second.pixels.clear();
        std::uint64_t total = 0;
        for (const auto& [id, image] : host.images)
            if (!graphs.count(id)) total += image.source.empty() ? image.pixels.size()*4 : image.source.size();
        check(total <= (128u << 20), "retained image budget exceeded");
        auto rebuild = [&](Images& bank, int id, const slot::String& saved, const auto& tone) {
            const auto path = saved.text();
            if (res.enabled()) {
                Image image(res.load(path, folder));
                record();
                bank.insert_or_assign(id, std::move(image));
            }
            auto& image = bank.at(id);
            check((image.type == 2) == (&bank == &host.parts.sheets), "wrong saved image type");
            total += image.source.size();
            check(total <= (128u << 20), "restored image budget exceeded");
            image.path = path;
            image.upload();
            if (&bank == &host.images) {
                image.single = graphs.at(id).single != 0;
                host.queueImage(id, image);
            }
            Value args[] = {Value::integer(tone[0]), Value::integer(tone[1]), Value::integer(tone[2])};
            image.tint(args);
            if (&bank == &host.images)
                host.display.queueGraph(GraphAction::Tint, id, host.graphRevisions[id],
                                         {image.width, image.height}, &image.pixels);
        };
        for (const auto& [id, g] : graphs) {
            ++host.graphRevisions.at(id);
            if (g.fromFile) rebuild(host.images, id, g.path, g.tone);
            else {
                total += std::size_t(g.width)*g.height*4;
                check(total <= (128u << 20), "restored image budget exceeded");
                auto& image = host.images.insert_or_assign(id, Image(Size{g.width,g.height})).first->second;
                image.single = g.single != 0;
                host.display.queueGraph(GraphAction::Blank, id, host.graphRevisions[id],
                                        {g.width,g.height}, &image.pixels, {}, image.single);
            }
            host.graphs.set(id);
        }
        auto& parts = host.parts;
        // Only the pause byte is reset on an absent sheet. The previous
        // graph assignment and selected frame survive the load.
        for (auto& slot : parts.slots) slot.paused = false;
        for (const auto& [id, s] : sheets) {
            rebuild(parts.sheets, id, s.path, s.settings);
            parts.slots.at(id) = {s.first, s.second, s.settings[3]!=0};
            parts.paint(host.display, host.images, id, s.second);
        }
        parts.tracks = partTracks;
        parts.free = partOrder;
        parts.used = partCount;
    }
    void restoreText(Host& host) const {
        for (unsigned i = 0; i < text.size(); ++i) {
            const auto& src = text[i];
            auto& t = host.display.text[i];
            auto& b = host.typeset.buffers[i];
            b = {};
            const unsigned revision = t.revision;
            const int printed = t.lastPrintBytes;
            t = {};
            t.revision = revision + 1;
            t.lastPrintBytes = printed;
            if (!src.allocated) continue;
            TextRun::unpack(src.current, t);
            t.allocated = true;
            t.width = src.width;
            t.height = src.height;
            t.speed = Value{Tag::Int,src.speed}.integer();
            t.x = signed16(src.x);
            t.y = signed16(src.y);
            t.suspendChars = src.suspend;
            b.owner = signed8(src.flags[0]);
            t.pending = src.flags[1] != 0;
            t.skip = src.flags[2];
            t.pause = src.flags[3];
            b.words = src.wordCount;
            auto it = src.words.begin();
            for (const auto& style : src.styles) {
                check(it != src.words.end() && *it == 1, "missing saved style marker");
                const auto end = std::find(++it, src.words.end(), 1);
                TextState run;
                TextRun::unpack(style, run);
                b.runs.push_back(TextRun::fromWords(run, {it, end}));
                it = end;
            }
            check(it == src.words.end(), "trailing saved text");
        }
    }
    void restoreMedia(Host& host) const {
        if (movie.active) host.movie.startPath(movie.path.text(), movie.option != 0, host.sound);
        else host.movie.stop();
        for (unsigned i = 0; i < sound.size(); ++i) {
            const auto& s = sound[i];
            auto& c = host.sound.channels[i];
            c.releaseStream();
            c.pcm = {};
            c.requested = c.suppressed = false;
            c.type = s.type;
            c.volume = s.volume;
            c.loaded = s.loaded != 0;
            c.path = s.path.text();
            if (c.loaded) c.silent = true;
            if (c.loaded && s.requested && (s.repeat || (!s.type && !s.silent))) {
                host.sound.play(c, s.repeat != 0, 600, host.resources, host.platform.projectFolder);
                host.saves.reloads.push_back(std::exchange(host.resources.last, {}));
            }
        }
    }
    void apply(Host& host) const {
        host.clock.timers = timers;
        host.clock.suspended = suspended;
        host.display.palette = palette;
        host.backlog = backlog;
        host.display.primitives = primitives;
        restoreImages(host);
        restoreText(host);
        restoreMedia(host);
        host.motion = motion;
        host.lips = lips;
        host.display.camera = camera;
        host.display.exitGroup = exitGroup;
        host.display.snow = snow;
        for (auto& field : host.display.snow)
            field.populate(host.display.presentation.canvas, host.randomState, host.display.devicePrecision);
        host.display.dissolve.kind = 0;
        host.input.mask = mask;
        host.input.visible = cursor;
    }
};
} // namespace fvp
