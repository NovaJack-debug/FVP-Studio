#pragma once
#include "gaiji.hpp"
#include "controls.hpp"
#include "font_catalog.hpp"
#include <deque>

namespace fvp {
// The rasterizer can use deterministic records or Windows GDI. The packed text stream,
// styling, layout, dirty rectangles, timing and waits are engine state.
struct TextRun {
    std::vector<std::uint16_t> words;
    glyph::Style style;
    int margin, reserve, gaiji, delay;
    glyph::Palette palette;
    glyph::Metrics body, rubyFace;
    using Format = std::array<Byte,40>;
    Format format;

    // A run retains all of Text+0x590..0x5b7, including the original
    // font selectors even if the fixture uses deterministic glyphs.
    static Format pack(const TextState& t) {
        Format f{};
        const auto put = [&](int i, std::uint32_t n, int count = 2) {
            for (int j = 0; j < count; ++j) f[i+j] = Byte(n >> (j*8));
        };
        put(0, t.font);
        f[2] = Byte(t.size); f[3] = Byte(t.rubyFont);
        f[4] = Byte(t.rubySize); f[5] = Byte(t.outline);
        f[6] = Byte(t.rubyOutline); f[7] = Byte(t.shadow);
        put(8, t.color, 4); put(12, t.edgeColor, 4); put(16, t.shadowColor, 4);
        f[20] = Byte(t.featureB); f[21] = Byte(t.featureA); f[22] = Byte(t.featureC);
        put(24, t.spaceX); put(26, t.spaceY); put(28, t.field5ac); put(30, t.field5ae);
        put(32, t.field5b0); put(36, t.field5b4);
        return f;
    }
    static void unpack(const Format& f, TextState& t) {
        const auto word = [&](int i) { return signed16(f[i] | (unsigned(f[i+1]) << 8)); };
        t.font = word(0); t.size = f[2]; t.rubyFont = signed8(f[3]); t.rubySize = f[4];
        t.outline = f[5]; t.rubyOutline = f[6]; t.shadow = f[7];
        t.color = little32(f.data()+8); t.edgeColor = little32(f.data()+12);
        t.shadowColor = little32(f.data()+16);
        t.featureB = f[20]; t.featureA = f[21]; t.featureC = f[22];
        t.spaceX = word(24); t.spaceY = word(26);
        t.field5ac = word(28); t.field5ae = word(30);
        t.field5b0 = word(32); t.field5b4 = word(36);
    }

    static TextRun capture(const TextState& t, std::string_view bytes, TextEncoding encoding) {
        auto words = encoding.pack(bytes);
        words.push_back('~');
        return fromWords(t, std::move(words));
    }
    static TextRun fromWords(const TextState& t, std::vector<std::uint16_t> words) {
        return {std::move(words), {t.size, t.rubySize, t.featureB, t.spaceX, t.spaceY,
                t.field5b0, t.field5b4}, t.field5ac, t.field5ae, t.featureA, t.featureC,
                {0, t.color, t.edgeColor, t.shadowColor}, {t.size, t.outline, t.shadow},
                {t.rubySize, t.rubyOutline, t.shadow}, pack(t)};
    }

};

struct Typesetter {
    struct Region { int x, y, w, h, delay; };
    struct Buffer {
        std::vector<TextRun> runs;
        glyph::Target target{};
        // Only keep the doubled rows and the uploaded region on demand.
        std::vector<glyph::Pixel> high, visible, visibleHigh;
        std::deque<Region> queue;
        int owner = -1, cursor = 0, remaining = 0;
        unsigned words = 0;
    };
    std::array<Buffer, 32> buffers{};
    std::unique_ptr<glyph::Font> font;
    Fonts fonts;
    TextEncoding encoding;
    struct Selection {
        std::string face;
        std::unique_ptr<glyph::Font> source;
    };
    std::array<Selection, 2> selection;
    std::vector<std::array<int, 3>> faces;
    bool gdi = false;
    bool includeWords = false;
    bool includePixels = false;
    bool hd = false;
    std::vector<std::array<int, 5>> uploads;

    void beginEvents() {
        uploads.clear();
        faces.clear();
    }

    glyph::Font* choose(int slot, bool ruby, int id) {
        if (!fonts.catalog) return font.get();
        const auto& name = fonts.resolve(id);
        faces.push_back({slot, int(ruby), fonts.label(name)});
        if (!gdi) return nullptr;
        auto& active = selection[ruby];
        if (!active.source || active.face != name) {
            active.source = glyph::systemFontBytes(name);
            active.face = name;
        }
        return active.source.get();
    }

    void clear(int slot, Display& display, bool history) {
        auto& t = display.text[slot];
        display.queueText(GraphAction::TextClear, slot);
        auto& b = buffers[slot];
        if (history) {
            b.runs.clear();
            b.words = 0;
        }
        t.x = t.field5ac;
        t.y = t.waitMode = 0;
        t.fast = t.pending = false;
        b.queue.clear();
        b.target = {t.width, t.height, t.x, t.y, {t.width,t.height,0,0}, {}};
        b.target.pixels.resize(std::size_t(t.width) * t.height);
        b.high.clear();
        b.visible.clear();
        b.visibleHigh.clear();
    }

    static void flush(Buffer& b, int delay = 0) {
        auto& r = b.target.dirty;
        if (b.queue.empty()) b.cursor = r.left;
        if (r.right > r.left && r.bottom > r.top)
            b.queue.push_back({r.left, r.top, r.right-r.left, r.bottom-r.top, delay});
        r = {b.target.width,b.target.height,0,0};
    }

    static bool line(Buffer& b, const TextRun& run) {
        flush(b);
        const auto& s = run.style;
        b.target.x = run.margin;
        b.target.y = signed16(unsigned(b.target.y + s.body + s.bodyBottom +
                                      (s.mode == 2 ? s.ruby + s.rubyBottom : 0)));
        return b.target.y >= b.target.height;
    }

    void layout(int slot, TextState& t, const Gaiji& external) {
        auto& b = buffers[slot];
        glyph::Font* selected[2]{};
        auto& dst = b.target;
        dst.x = t.x;
        dst.y = t.y;
        std::vector<std::uint16_t> stream;
        stream.reserve(b.words);
        for (const auto& run : b.runs) {
            stream.push_back(1);
            stream.insert(stream.end(), run.words.begin(), run.words.end());
        }
        unsigned index = 0;
        const TextRun* active = nullptr;
        for (std::size_t pos = 0; pos < stream.size();) {
            const auto ch = stream[pos++];
            if (ch == 1) {
                check(index < b.runs.size(), "unexpected text format marker");
                active = &b.runs[index++];
                const auto& f = active->format;
                selected[0] = choose(slot, false, signed16(f[0] | (unsigned(f[1]) << 8)));
                selected[1] = active->style.mode == 2 ? choose(slot, true, signed8(f[3])) : selected[0];
                dst.dirty = {dst.width,dst.height,0,0};
                continue;
            }
            check(active != nullptr, "missing text format");
            const auto& run = *active;
            const auto& style = run.style;
            auto wrap = [&](int width, int test) {
                const auto& list = t.suspendChars;
                const bool allowed = std::find(list.begin(), list.end(), test) != list.end();
                return dst.x + width > dst.width - (allowed ? 0 : run.reserve) && line(b, run);
            };
            auto measure = [&](unsigned value, bool ruby = false) {
                const auto& m = ruby ? run.rubyFace : run.body;
                if (!selected[ruby]) return m.width(value);
                return glyph::logicalWidth(selected[ruby]->read(m.request(), value, false).advance, m);
            };
            auto put = [&](unsigned value, bool ruby = false) {
                const auto& m = ruby ? run.rubyFace : run.body;
                const auto g = glyph::raster(value, m, run.palette, selected[ruby], hd);
                glyph::compose(dst, style, g, ruby, hd ? &b.high : nullptr);
            };
            if (ch == '[' && style.mode) {
                const auto rubyFirst = pos;
                int rubyWidth = 0, bodyWidth = 0;
                while (pos < stream.size() && stream[pos] != '|')
                    rubyWidth += measure(stream[pos++], true) + style.rubySpacing;
                if (pos == stream.size() || ++pos == stream.size()) break;
                if (rubyWidth) rubyWidth -= style.rubySpacing;
                const auto bodyFirst = pos;
                while (pos < stream.size() && stream[pos] != ']')
                    bodyWidth += measure(stream[pos++]) + style.bodySpacing;
                if (pos == stream.size() || ++pos == stream.size()) break;
                if (bodyWidth) bodyWidth -= style.bodySpacing;
                if (style.mode == 2) {
                    if (dst.x + bodyWidth > dst.width - run.reserve && line(b, run)) break;
                    const int saved = dst.x;
                    dst.x = signed16(unsigned(saved + (bodyWidth - rubyWidth)/2));
                    for (auto j = rubyFirst; j + 1 < bodyFirst; ++j) put(stream[j], true);
                    dst.x = saved;
                }
                for (auto j = bodyFirst; j + 1 < pos; ++j) {
                    if (style.mode == 1 && wrap(measure(stream[j]), '[')) break;
                    put(stream[j]);
                }
            } else if (ch == '{' && run.delay) {
                std::uint32_t amount = 0;
                while (pos < stream.size() && stream[pos] != '}') {
                    auto digit = stream[pos++];
                    if (digit >= '0' && digit <= '9') amount = amount*10 + digit - '0';
                }
                if (pos == stream.size() || ++pos == stream.size()) break;
                if (run.delay == 2) {
                    amount *= 100;
                    flush(b, amount ? Value{Tag::Int,amount}.integer() : -1);
                }
            } else if (ch == '<' && run.gaiji) {
                std::vector<std::uint16_t> key;
                while (pos < stream.size() && stream[pos] != '>') key.push_back(stream[pos++]);
                if (pos == stream.size() || ++pos == stream.size()) break;
                glyph::compose(dst, style, external.raster(key, style.body, run.palette, hd),
                               false, hd ? &b.high : nullptr);
            } else if (ch == '~') {
                if (line(b, run)) break;
            } else {
                if (wrap(measure(ch), ch)) break;
                put(ch);
            }
        }
        if (!stream.empty()) flush(b);
        t.x = dst.x;
        t.y = dst.y;
    }

    void publish(int slot, Display& display, int x, int y, int width, int height) {
        uploads.push_back({slot,x,y,width,height});
        if (!hd && display.graphCapture == GraphCapture::Off) return;
        auto& b = buffers[slot];
        const auto& g = b.target;
        const int right = std::min(g.width,x+width), bottom = std::min(g.height,y+height);
        x = std::max(0,x);
        y = std::max(0,y);
        if (x >= right || y >= bottom) return;
        if (display.graphCapture != GraphCapture::Off) {
            // Graph::UploadTextRect reads the source at dispatch time. A later
            // print, clear or reallocation can change it in the same sweep.
            GraphPixels patch;
            const int scale = hd ? 2 : 1;
            if (display.graphCapture != GraphCapture::Layout) {
                const auto& src = hd ? b.high : g.pixels;
                const int span = (right-x)*scale;
                patch.resize(std::size_t(span)*(bottom-y)*scale);
                for (int j = y*scale; j < bottom*scale; ++j) {
                    const auto begin = std::size_t(j)*g.width*scale+x*scale;
                    if (begin < src.size())
                        std::copy_n(src.begin()+begin, std::min<std::size_t>(src.size()-begin, span),
                                    patch.begin()+std::size_t(j-y*scale)*span);
                }
            }
            display.queueText(GraphAction::TextPublish, slot, &patch, {x,y,right,bottom});
        }
        if (!hd) return;
        const auto pixels = std::size_t(bottom)*g.width;
        if (pixels > b.visible.size()) {
            b.visible.resize(pixels);
            b.visibleHigh.resize(4*pixels);
        }
        for (int j = y; j < bottom; ++j) {
            const int offset = j*g.width+x;
            std::copy_n(g.pixels.begin()+offset, right-x, b.visible.begin()+offset);
            for (int sub = 0; sub < 2; ++sub) {
                const auto i = std::size_t((j*2+sub)*g.width+x)*2;
                const int n = 2*(right-x);
                if (i < b.high.size()) std::copy_n(b.high.begin()+i, n, b.visibleHigh.begin()+i);
                else std::fill_n(b.visibleHigh.begin()+i, n, 0u);
            }
        }
    }

    void upload(int slot, Display& display, int speed, int ticks, bool forced) {
        auto& t = display.text[slot];
        auto& b = buffers[slot];
        while (!b.queue.empty()) {
            const auto q = b.queue.front();
            const int from = speed ? b.cursor : q.x;
            int amount = q.x + q.w - from;
            if (speed) {
                int advance = std::max(1, int(std::int64_t(ticks)*1000/speed));
                if (advance < amount) {
                    publish(slot,display,from,q.y,advance,q.h);
                    b.cursor += advance;
                    return;
                }
            }
            publish(slot,display,from,q.y,amount,q.h);
            b.queue.pop_front();
            if (!b.queue.empty()) b.cursor = b.queue.front().x;
            else if (speed) b.cursor = 0;
            if (!speed) continue;
            if (!forced && !b.queue.empty() && q.delay) {
                t.waitMode = q.delay == -1 ? 2 : 1;
                if (t.waitMode == 1) b.remaining = q.delay;
                t.fast = false;
            }
            break;
        }
        if (b.queue.empty()) t.pending = false;
    }

    void print(int slot, Display& display, const Gaiji& external, std::string_view text,
               int owner, int speed, bool forced) {
        auto& t = display.text[slot];
        check(t.allocated && t.width && t.height, "TextPrint requires a text buffer");
        auto& b = buffers[slot];
        auto run = TextRun::capture(t, text, encoding);
        b.words += unsigned(run.words.size()+1);
        check(b.words <= 16384, "text history budget exceeded");
        b.runs.push_back(std::move(run));
        layout(slot, t, external);
        if (!speed || forced || t.fast) {
            upload(slot, display, 0, 0, forced);
            t.pending = false;
        } else {
            t.pending = true;
            b.owner = owner;
        }
    }

    void repaint(int slot, Display& display, const Gaiji& external, int speed, bool forced) {
        auto& t = display.text[slot];
        clear(slot, display, false);
        layout(slot, t, external);
        if (!speed || forced) upload(slot, display, 0, 0, forced);
        publish(slot,display,0,0,t.width,t.height);
        buffers[slot].queue.clear();
        ++t.redraws;
    }

    int advance(int slot, Display& display, int speed, int ticks, const Input& input, bool forced) {
        auto& t = display.text[slot];
        if (!t.pending || t.pause) return -1;
        auto& b = buffers[slot];
        const unsigned skip = ((t.skip & 1) ? 0x90 : 0) | ((t.skip & 2) ? 0x60 : 0);
        if (input.down & skip) t.fast = true;
        if (forced) t.waitMode = 0;
        if (t.waitMode == 1) {
            if (ticks >= b.remaining) t.waitMode = 0;
            else b.remaining -= ticks;
            if (t.fast) t.waitMode = 0;
        } else if (t.waitMode == 2 && t.fast) {
            t.waitMode = 0;
            t.fast = false;
        }
        if (t.waitMode) return -1;
        upload(slot, display, t.fast || forced ? 0 : speed, ticks, forced);
        return t.pending ? -1 : b.owner;
    }
};
} // namespace fvp
