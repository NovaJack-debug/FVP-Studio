#pragma once
#include "slot_state.hpp"

// Convert a virtual slot to a fresh, packed snapshot. No bytes from previous
// files are used. This is a laboratory export for the original-script fixtures.
namespace fvp {
struct SnapshotCodec {
    using U16 = slot::U16;
    using U32 = slot::U32;

    static slot::Cell pack(Value v) { return {U32(v.tag), v.bits}; }
    static void writeTask(slot::Task& dst, const Thread& t) {
        for (unsigned i = 0; i < t.stack.size(); ++i) {
            if (t.isFrame[i]) {
                const auto& f = t.frames[i];
                dst.stack[i] = {U32(f.args) | (U32(f.locals) << 8) | (U32(f.previous) << 16), f.resume};
            } else dst.stack[i] = pack(t.stack[i]);
        }
        dst.result = pack(t.result);
        dst.state = t.state;
        dst.wait = U32(t.wait);
        dst.yielded = t.yielded;
        dst.pc = t.pc;
        dst.sp = t.sp;
        dst.bp = t.bp;
    }
    template<class T, class S> static void writePool(T& to, const S& from) {
        to.used = from.used;
        for (unsigned i = 0; i < to.objects.size(); ++i) {
            check(from.refs[i] < 32768, "reference count outside saved range");
            to.order[i] = U16(from.available[i]);
            to.refs[i] = U16(from.refs[i]);
        }
    }
    static void writeValues(slot::File& f, const Values& v) {
        writePool(f.strings, v.strings);
        writePool(f.tables, v.tables);
        for (unsigned i = 0; i < f.strings.objects.size(); ++i) {
            if (!f.strings.refs[i]) continue;
            const auto& src = v.strings.objects[i];
            auto& bytes = f.strings.objects[i].data;
            bytes.assign(src.begin(), src.end());
            bytes.push_back(0);
        }
        for (unsigned i = 0; i < f.tables.objects.size(); ++i) {
            const auto& t = v.tables.objects[i];
            f.tables.objects[i].probe = t.probe;
            for (const auto& item : t.cells)
                f.tables.objects[i].items.push_back({pack(item.value), U32(item.key)});
        }
        for (unsigned i = 0; i < f.tasks.size(); ++i) {
            f.tasks[i].strings = v.strings.ledger[i];
            f.tasks[i].tables = v.tables.ledger[i];
        }
    }

    static void writePrimitive(slot::Block<52>& out, const Primitive& p) {
        // The leading word is an opaque class identifier in the pinned
        // 32-bit layout. It is never interpreted as a pointer by this model.
        out = {0x8c,0xd9,0x45,0, p.kind,p.draw,p.flags,p.alpha,p.blend,p.motionPaused};
        unsigned at = 10;
        for (auto n : {p.parent,p.link0c,p.previous,p.next,p.z,p.x,p.y,p.width,p.height,
                       p.u,p.v,p.opX,p.opY,p.angle,p.scaleX,p.scaleY,p.first,p.last,p.resource,p.tile,p.text}) {
            out.at(at++) = Byte(n);
            out.at(at++) = Byte(U16(n) >> 8);
        }
    }
    template<class T, std::size_t N>
    static void writeTweens(slot::Tracks<T,N>& out, const Motion::Tracks& tracks, bool scale = false) {
        for (const auto& [id,t] : tracks) {
            auto& d = out.entries.at(out.used);
            d.slot = out.used++;
            d.node = U16(id);
            d.resist = t.resistSkip;
            d.elapsed = U32(t.elapsed);
            d.duration = U32(t.duration);
            if constexpr (std::is_same_v<T,slot::AlphaTrack>) {
                d.active = 1;
                d.from = Byte(t.from[0]);
                d.to = Byte(t.to[0]);
                d.mode = t.curve == 6;
            } else {
                d.curve = Byte(t.curve);
                if constexpr (std::is_same_v<T,slot::Movement<2>>)
                    d.values = {U16(t.from[0]), U16(t.to[0])};
                else if (scale)
                    d.values = {U16(t.from[0]), U16(t.to[0]), U16(t.from[1]), U16(t.to[1])};
                else
                    d.values = {U16(t.from[0]), U16(t.from[1]), U16(t.to[0]), U16(t.to[1])};
            }
        }
    }
    static void writeMotion(slot::File& f, const SaveState& s) {
        const auto& m = s.motion;
        writeTweens(f.alpha, m.alpha);
        writeTweens(f.position, m.move);
        writeTweens(f.rotation, m.angle);
        writeTweens(f.scale, m.scale, true);
        writeTweens(f.depth, m.depth);
        for (const auto& [id,a] : m.animations) {
            auto& t = f.frames.entries.at(f.frames.used);
            t.slot = f.frames.used++;
            t.mode = a.loop ? 2 : 1;
            t.count = Byte(a.frames.size());
            t.current = Byte(a.at);
            t.node = U16(id);
            t.left = U16(a.remaining);
            for (unsigned i = 0; i < a.frames.size(); ++i) {
                t.links[i] = U16(a.frames[i].target);
                t.durations[i] = U16(a.frames[i].duration);
            }
        }
        auto& c = f.cameraTrack;
        c.curve = Byte(m.camera.curve);
        c.resist = m.camera.resistSkip;
        c.paused = m.cameraPaused;
        c.duration = U32(m.camera.duration);
        c.elapsed = U32(m.camera.elapsed);
        for (int i = 0; i < 3; ++i) {
            c.from[i] = U16(m.camera.from[i]);
            c.to[i] = U16(m.camera.to[i]);
            c.current[i] = U32(s.camera[i]);
        }
        f.partTracks.used = U16(s.partCount);
        for (unsigned i = 0; i < s.partTracks.size(); ++i) {
            const auto& p = s.partTracks[i];
            f.partTracks.order[i] = U16(s.partOrder[i]);
            if (p.active)
                f.partTracks.entries[i] = {1, U16(i), Byte(p.slot), Byte(p.frame), 0,
                                           U32(p.elapsed), U32(p.duration)};
        }
        f.lips.used = U16(s.lips.count);
        for (unsigned i = 0; i < s.lips.tracks.size(); ++i) {
            const auto& t = s.lips.tracks[i];
            f.lips.order[i] = U16(s.lips.order[i]);
            auto& l = f.lips.entries[i];
            l.state = Byte(t.state);
            l.slot = U16(t.id);
            l.phase = Byte(t.phase);
            l.audio = Byte(t.audio);
            l.node = U16(t.node);
            l.left = U16(t.ticks);
            for (unsigned j = 0; j < 4; ++j) {
                l.links[j] = U16(t.references[j]);
                l.durations[j] = U16(t.durations[j]);
            }
        }
        for (unsigned i = 0; i < 2; ++i) {
            const auto& n = s.snow[i];
            f.snow[i].active = n.running;
            f.snow[i].params = {U32(n.width), U32(n.height), U32(n.graph), U32(n.cellW), U32(n.cellH),
                U32(n.cells), U32(n.nearZ), U32(n.farZ), U32(n.midZ), U32(n.count), U32(n.vy), U32(n.vx),
                U32(n.vz), U32(n.jitter), U32(n.nearAlpha), U32(n.farAlpha), U32(n.midAlpha)};
        }
    }

    static Snapshot encode(const SaveState& s, const std::array<std::string,3>& labels,
                           slot::Bytes preview = {}) {
        check(s.bytes <= (128u << 20), "snapshot working memory budget");
        auto object = std::make_unique<slot::File>();
        auto& f = *object;
        const auto src = SaveHeader::make(labels, s.thumb);
        const auto header = SaveHeader::read(src);
        f.year = U16(header.date[0]);
        std::copy_n(src.begin()+2, 5, f.date.begin());
        for (unsigned i = 0; i < 3; ++i)
            f.labels[i].assign(header.labels[i].begin(), header.labels[i].end());
        if (preview.empty()) f.thumbnail.assign(src.begin()+header.pixels, src.end());
        else {
            check(preview.size() == src.size()-header.pixels, "unexpected preview size");
            for (std::size_t i = 3; i < preview.size(); i += 4) preview[i] = 255;
            f.thumbnail = std::move(preview);
        }
        for (const auto& v : s.globals) f.globals.push_back(pack(v));
        for (unsigned i = 0; i < 32; ++i) writeTask(f.tasks[i], s.threads[i]);
        f.cursor = 32;
        writeValues(f, s.values);
        f.suspended = s.suspended;
        for (unsigned i = 0; i < 16; ++i)
            f.timers[i] = {Byte(s.timers[i].active), U32(s.timers[i].elapsed), U32(s.timers[i].duration)};
        f.palette = s.palette;
        f.historyCount = U32(s.backlog.count);
        f.historyCursor = U32(s.backlog.cursor);
        for (unsigned i = 0; i < f.history.size(); ++i) {
            const auto& line = s.backlog.lines[i];
            f.history[i].first.assign(line.fields[0].begin(), line.fields[0].end());
            f.history[i].second.assign(line.fields[1].begin(), line.fields[1].end());
            f.history[i].number = U32(line.number);
        }
        for (unsigned i = 0; i < 4096; ++i) writePrimitive(f.primitives[i], s.primitives[i]);
        writeMotion(f, s);
        f.exitGroup = U32(s.exitGroup);
        f.gaiji = s.gaiji;
        for (const auto& [id, graph] : s.graphs) f.graphs.at(id) = graph;
        for (const auto& [id, sheet] : s.sheets) f.parts.at(id) = sheet;
        f.sound = s.sound;
        f.text = s.text;
        f.movie = s.movie;
        f.input = {Byte(s.mask), Byte(s.cursor)};
        return {f.encode(s.thumb, unsigned(s.globals.size())), src.size()};
    }

    static int int32(U32 n) { return Value{Tag::Int, n}.integer(); }
    static Value unpack(const slot::Cell& v) { return {Tag(Byte(v.tag)), v.bits}; }

    // Only buffers produced by encode in the current VM enter this branch.
    // The public file inspector never executes a saved PC or resolves a name.
    static void readTask(const slot::Task& src, Thread& t, const Program& program) {
        t.state = src.state;
        t.wait = int32(src.wait);
        t.yielded = src.yielded != 0;
        t.pc = src.pc;
        t.sp = src.sp;
        t.bp = src.bp;
        t.entering = !t.state || program.startsFunction(t.pc);
        if (t.state) check(t.pc < program.end && program.boundary[t.pc], "invalid saved PC");
        for (unsigned i = 0; i < t.stack.size(); ++i)
            t.stack[i] = unpack(src.stack[i]);
        if (!t.entering) {
            for (unsigned bp = t.bp; bp;) {
                check(bp <= t.sp, "invalid saved base pointer");
                auto& frame = t.frames[bp-1];
                const auto cell = src.stack[bp-1];
                frame = {Byte(cell.tag), Byte(cell.tag >> 8), U16(cell.tag >> 16), cell.bits};
                t.isFrame.set(bp-1);
                check(frame.previous < bp && frame.locals <= t.sp-bp, "invalid saved frame");
                bp = frame.previous;
            }
        }
        t.result = unpack(src.result);
    }
    template<class T, class S> static void readPool(T& to, const S& from) {
        to.used = from.used;
        for (unsigned i = 0; i < to.objects.size(); ++i) {
            to.refs[i] = from.refs[i];
            to.available[i] = from.order[i];
        }
    }
    static void readValues(const slot::File& f, Values& v) {
        readPool(v.strings, f.strings);
        readPool(v.tables, f.tables);
        for (unsigned i = 0; i < f.strings.objects.size(); ++i)
            v.strings.objects[i] = f.strings.objects[i].text();
        for (unsigned i = 0; i < f.tables.objects.size(); ++i) {
            const auto& t = f.tables.objects[i];
            auto& dest = v.tables.objects[i];
            dest.probe = t.probe;
            for (const auto& cell : t.items)
                dest.cells.push_back({int32(cell.key), unpack(cell.value)});
        }
        for (unsigned i = 0; i < f.tasks.size(); ++i) {
            v.strings.ledger[i] = f.tasks[i].strings;
            v.tables.ledger[i] = f.tasks[i].tables;
        }
    }
    static void readPrimitive(const slot::Block<52>& in, Primitive& p) {
        p.kind = in[4]; p.draw = in[5]; p.flags = in[6];
        p.alpha = in[7]; p.blend = in[8]; p.motionPaused = in[9];
        unsigned at = 10;
        for (auto* n : {&p.parent,&p.link0c,&p.previous,&p.next,&p.z,&p.x,&p.y,&p.width,&p.height,
                        &p.u,&p.v,&p.opX,&p.opY,&p.angle,&p.scaleX,&p.scaleY,&p.first,&p.last,
                        &p.resource,&p.tile,&p.text}) {
            *n = std::int16_t(signed16(in[at] | (unsigned(in[at+1]) << 8)));
            at += 2;
        }
    }
    template<class T, std::size_t N>
    static void readTweens(const slot::Tracks<T,N>& src, Motion::Tracks& tracks, bool scale = false) {
        for (const auto& tr : src.entries) {
            Tween t;
            if constexpr (std::is_same_v<T,slot::AlphaTrack>) {
                if (!tr.active) continue;
                t.from[0] = tr.from;
                t.to[0] = tr.to;
                t.curve = tr.mode ? 6 : 1;
            } else {
                if (!tr.curve) continue;
                t.curve = tr.curve;
                t.from[0] = signed16(tr.values[0]);
                if constexpr (std::is_same_v<T,slot::Movement<2>>)
                    t.to[0] = signed16(tr.values[1]);
                else {
                    t.to[0] = signed16(tr.values[scale ? 1 : 2]);
                    t.from[1] = signed16(tr.values[scale ? 2 : 1]);
                    t.to[1] = signed16(tr.values[3]);
                }
            }
            t.resistSkip = tr.resist != 0;
            t.elapsed = int32(tr.elapsed);
            t.duration = int32(tr.duration);
            tracks.emplace(tr.node, t);
        }
        check(tracks.size() == src.used, "restored motion count");
    }
    static void readMotion(const slot::File& f, SaveState& s) {
        auto& m = s.motion;
        readTweens(f.alpha, m.alpha);
        readTweens(f.position, m.move);
        readTweens(f.rotation, m.angle);
        readTweens(f.scale, m.scale, true);
        readTweens(f.depth, m.depth);
        for (const auto& a : f.frames.entries) {
            if (!a.mode) continue;
            auto& anim = m.animations[a.node];
            anim.loop = a.mode == 2;
            anim.at = a.current;
            anim.remaining = signed16(a.left);
            for (unsigned i = 0; i < a.count; ++i)
                anim.frames.push_back({int(a.links[i]), signed16(a.durations[i])});
        }
        const auto& c = f.cameraTrack;
        m.camera.curve = c.curve;
        m.camera.resistSkip = c.resist != 0;
        m.cameraPaused = c.paused != 0;
        m.camera.duration = int32(c.duration);
        m.camera.elapsed = int32(c.elapsed);
        for (int i = 0; i < 3; ++i) {
            m.camera.from[i] = signed16(c.from[i]);
            m.camera.to[i] = signed16(c.to[i]);
            s.camera[i] = int32(c.current[i]);
        }
        s.partCount = f.partTracks.used;
        for (unsigned i = 0; i < s.partTracks.size(); ++i) {
            const auto& p = f.partTracks.entries[i];
            s.partOrder[i] = f.partTracks.order[i];
            s.partTracks[i] = {p.active != 0, p.part, p.frame, int32(p.elapsed), int32(p.duration)};
        }
        s.lips.count = f.lips.used;
        for (unsigned i = 0; i < s.lips.tracks.size(); ++i) {
            const auto& l = f.lips.entries[i];
            s.lips.order[i] = f.lips.order[i];
            auto& t = s.lips.tracks[i];
            t.state = l.state;
            t.id = l.slot;
            t.phase = l.phase;
            t.audio = l.audio;
            t.node = l.node;
            t.ticks = signed16(l.left);
            for (unsigned j = 0; j < 4; ++j) {
                t.references[j] = signed16(l.links[j]);
                t.durations[j] = signed16(l.durations[j]);
            }
        }
        for (unsigned i = 0; i < 2; ++i) {
            auto& n = s.snow[i];
            n.running = f.snow[i].active != 0;
            unsigned at = 0;
            for (auto* v : {&n.width,&n.height,&n.graph,&n.cellW,&n.cellH,&n.cells,
                            &n.nearZ,&n.farZ,&n.midZ,&n.count,&n.vy,&n.vx,&n.vz,&n.jitter,
                            &n.nearAlpha,&n.farAlpha,&n.midAlpha})
                *v = int32(f.snow[i].params[at++]);
        }
    }

    static std::unique_ptr<SaveState> decode(const Snapshot& saved, const Program& code, Size size) {
        auto file = slot::File::read(saved.bytes, size, code.globals);
        auto& f = *file;
        check(f.cursor == 32, "save outside sweep boundary");
        auto result = std::make_unique<SaveState>(code);
        auto& s = *result;
        for (const auto& v : f.globals) s.globals.push_back(unpack(v));
        for (unsigned i = 0; i < 32; ++i) readTask(f.tasks[i], s.threads[i], code);
        readValues(f, s.values);
        s.suspended = f.suspended != 0;
        for (unsigned i = 0; i < 16; ++i) {
            const auto& t = f.timers[i];
            s.timers[i] = {t.active != 0, int32(t.ticks), int32(t.limit)};
        }
        s.palette = f.palette;
        s.backlog.count = int32(f.historyCount);
        s.backlog.cursor = int32(f.historyCursor);
        for (unsigned i = 0; i < f.history.size(); ++i) {
            const auto& src = f.history[i];
            auto& line = s.backlog.lines[i];
            line.fields[0].assign(src.first.begin(), src.first.end());
            line.fields[1].assign(src.second.begin(), src.second.end());
            line.number = int32(src.number);
        }
        for (unsigned i = 0; i < 4096; ++i) readPrimitive(f.primitives[i], s.primitives[i]);
        readMotion(f, s);
        s.exitGroup = int32(f.exitGroup);
        s.gaiji = std::move(f.gaiji);
        for (unsigned i = 0; i < f.graphs.size(); ++i)
            if (f.graphs[i].ready) s.graphs.emplace(i, std::move(f.graphs[i]));
        for (unsigned i = 0; i < f.parts.size(); ++i)
            if (f.parts[i].active) s.sheets.emplace(i, std::move(f.parts[i]));
        s.sound = std::move(f.sound);
        s.text = std::move(f.text);
        s.movie = std::move(f.movie);
        s.mask = f.input[0] != 0;
        s.cursor = f.input[1] != 0;
        s.thumb = size;
        return result;
    }
};
} // namespace fvp
