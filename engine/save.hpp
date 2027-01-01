#pragma once
#include "graph.hpp"
#include "system.hpp"
#include <bitset>
#include <memory>
#include <set>

namespace fvp {
// Copies share only the packed bytes and header extent. No VM, pending
// renderer, object pool or CPU-side texture survives in the directory.
struct Snapshot {
    std::vector<Byte> bytes;
    std::size_t prefix;
};

struct SaveHeader {
    std::array<int, 6> date{};
    std::array<std::string, 3> labels{};
    std::size_t pixels = 0;

    static SaveHeader read(const std::vector<Byte>& data) {
        SaveHeader h;
        check(data.size() >= 7, "short slot date");
        h.date[0] = data[0] | (data[1] << 8);
        for (unsigned i = 1; i < 6; ++i) h.date[i] = data[i+1];
        auto& p = h.pixels;
        p = 7;
        for (auto& label : h.labels) {
            check(p + 2 <= data.size(), "short slot label length");
            const unsigned len = data[p] | (data[p+1] << 8);
            p += 2;
            check(len <= 32767 && len <= data.size() - p, "invalid slot label length");
            label.assign(reinterpret_cast<const char*>(data.data() + p), len);
            p += len;
        }
        return h;
    }

    // Fixed local time and a test pattern replace the clock and the read-only
    // thumbnail surface. Source X is discarded. This is not a screenshot.
    static std::vector<Byte> make(const std::array<std::string, 3>& labels, Size size) {
        std::vector<Byte> bytes{0xd4, 7, 2, 29, 0, 16, 37}; // 2004-02-29, Sunday
        for (const auto& label : labels) {
            check(label.size() <= 32767, "slot label exceeds signed 16-bit length");
            bytes.push_back(Byte(label.size()));
            bytes.push_back(Byte(label.size() >> 8));
            bytes.insert(bytes.end(), label.begin(), label.end());
        }
        check(size.width >= 20 && size.width <= 200 && size.height >= 15 && size.height <= 150,
              "invalid thumbnail size");
        bytes.reserve(bytes.size() + std::size_t(size.width) * size.height * 4);
        for (int y = 0; y < size.height; ++y)
            for (int x = 0; x < size.width; ++x) {
                bytes.push_back(Byte(x * 5 + y));
                bytes.push_back(Byte(y * 7));
                bytes.push_back(Byte(x ^ y));
                bytes.push_back(255);
            }
        return bytes;
    }
};

struct Saves {
    using Entry = std::shared_ptr<const Snapshot>;
    std::map<int, Entry> files, cache;
    std::vector<std::array<unsigned,5>> reloads;
    std::vector<Byte> previewPixels; // optional hardware readback, tightly packed BGRA
    Entry buffer;
    std::array<std::string, 3> labels{};
    bool create = false, write = false, load = false, resume = false;
    int slot = 0, lastGraph = -1;
    unsigned writes = 0, loads = 0;
    Size lastSize{};
    std::uint32_t lastPixels = 0;

    void capture(Snapshot snapshot) {
        std::set<const Snapshot*> seen;
        std::size_t total = snapshot.bytes.size();
        for (const auto* slots : {&files, &cache})
            for (const auto& item : *slots)
                if (seen.insert(item.second.get()).second)
                    total += item.second->bytes.size();
        check(total <= (128u << 20), "virtual save memory budget exceeded");
        buffer = std::make_shared<Snapshot>(std::move(snapshot));
        create = false;
    }

    void flush() {
        if (write && buffer) {
            files[slot] = buffer;
            cache[slot] = buffer;
            write = false;
            ++writes;
        }
    }

    Entry restore() {
        auto p = files.find(slot);
        check(p != files.end(), "Load has no synthetic snapshot");
        buffer = p->second;
        const auto header = SaveHeader::read(buffer->bytes);
        for (unsigned i = 0; i < 3; ++i)
            if (!header.labels[i].empty()) labels[i] = header.labels[i];
        load = false;
        resume = true;
        ++loads;
        return buffer;
    }

    // 0x438860 reads the file, even if a newer header is cached by SaveWrite.
    void thumbnail(int index, int id, Size size, Images& images, std::bitset<4096>& graphs,
                   std::array<unsigned, 4096>& revisions, Display* display = nullptr) {
        auto it = files.find(index);
        if (it == files.end()) return;
        const auto& data = it->second->bytes;
        const auto p = SaveHeader::read(data).pixels;
        const auto length = std::size_t(size.width) * size.height * 4;
        check(it->second->prefix - p >= length, "short thumbnail at current size");
        images.insert_or_assign(id, Image(size, data.data() + p));
        graphs.set(id);
        ++revisions[id];
        if (display) display->queueGraph(GraphAction::Thumbnail, id, revisions[id], size,
                                         &images.at(id).pixels, {}, true);
        lastGraph = id;
        lastSize = size;
        lastPixels = 0;
        unsigned n = 0;
        for (auto c : images.at(id).pixels) lastPixels += ++n * c;
    }

    Value request(Api api, const Value* a, Values& values, bool& pause, Display& display, Images& images,
                  std::bitset<4096>& graphs, std::array<unsigned, 4096>& revisions) {
        if (api == Api::SaveCreate) {
            if (within(a[0], 0, 2) && a[1].text()) labels[a[0].bits] = values.text(a[1]);
            if (within(a[0], 3, 3)) {
                create = true; // successful preview path
                if (within(a[1], 0, 999)) {
                    slot = a[1].integer();
                    write = true;
                }
            }
            return {};
        }
        if (api == Api::Load || api == Api::SaveWrite) {
            if (!within(a[0], 0, 999)) return {};
            slot = a[0].integer();
            if (api == Api::Load) {
                load = pause = true;
            } else {
                write = true;
                if (buffer) cache[slot] = buffer;
            }
            return {};
        }
        if (!within(a[0], 0, 13)) return {};
        const auto op = a[0].integer();
        if (!op) {
            cache = files;
            return {};
        }
        if (!within(a[1], 0, 999)) return {};
        const int index = a[1].integer();
        if (op == 2) {
            cache.erase(index);
            files.erase(index);
        } else if (op == 3 && within(a[2], 0, 999)) {
            const auto dst = a[2].integer();
            // Destination is removed first, including a copy onto itself.
            cache.erase(dst);
            files.erase(dst);
            auto p = files.find(index);
            if (cache.count(index) && p != files.end()) cache[dst] = files[dst] = p->second;
        } else {
            auto it = cache.find(index);
            if (op == 1) return Value::boolean(it != cache.end());
            if (op >= 4 && op <= 12) {
                if (op >= 7 && it == cache.end()) return Value::integer(-1);
                if (it == cache.end()) return values.makeString({});
                const auto h = SaveHeader::read(it->second->bytes);
                if (op < 7) return values.makeString(h.labels[op-4]);
                return Value::integer(h.date[op-7]);
            }
            if (op == 13 && it != cache.end() && within(a[2], 0, 4095))
                thumbnail(index, a[2].integer(), display.thumbnail, images, graphs, revisions, &display);
        }
        return {};
    }
};
} // namespace fvp
