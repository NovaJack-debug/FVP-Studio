#pragma once
#include "inflate.hpp"
#include <filesystem>
#include <fstream>
#include <map>

namespace fvp {
// Only a file explicitly mounted by the caller has an operating-system
// path. All asset names from scripts are lookup keys, including directory
// separators. No automatic fallback to a user's installation or saves.
struct MountedFile {
    std::ifstream stream;
    std::uint64_t length = 0;
    std::vector<Byte> memory;
    explicit MountedFile(std::vector<Byte> data) : length(data.size()), memory(std::move(data)) {
        check(length && length <= (80u << 20), "memory mount size");
    }
    explicit MountedFile(const std::filesystem::path& path)
        : stream(path, std::ios::binary | std::ios::ate) {
        check(bool(stream), "cannot open mounted file");
        const auto n = std::streamoff(stream.tellg());
        check(n > 0 && n <= 0xffffffffLL, "mounted file size");
        length = std::uint64_t(n);
    }
    std::vector<Byte> read(std::uint64_t pos, std::uint64_t n) {
        check(pos <= length && n <= length - pos && n <= (80u << 20), "mounted read range");
        if (!memory.empty())
            return {memory.begin()+std::size_t(pos), memory.begin()+std::size_t(pos+n)};
        std::vector<Byte> result(static_cast<std::size_t>(n));
        stream.seekg(std::streamoff(pos));
        check(bool(stream.read(reinterpret_cast<char*>(result.data()), std::streamsize(n))),
              "short mounted read");
        return result;
    }
};

inline std::string assetKey(std::string_view s) {
    std::string key(s);
    for (auto& ch : key)
        if (ch >= 'A' && ch <= 'Z') ch = char(ch - 'A' + 'a');
    return key;
}

inline unsigned little32(const Byte* p) {
    return unsigned(p[0]) | (unsigned(p[1]) << 8) | (unsigned(p[2]) << 16) | (unsigned(p[3]) << 24);
}

struct Archive {
    struct Entry { unsigned name, start, size; };
    MountedFile* file;
    std::vector<Entry> entries;
    std::string names;
    bool alternate;

    explicit Archive(MountedFile& input, bool other) : file(&input), alternate(other) {
        const auto header = input.read(0, 8);
        const auto n = little32(header.data()), length = little32(header.data()+4);
        check(n > 0 && n <= 300000 && length >= n && length <= (32u << 20), "BIN index limits");
        const auto base = 8 + n*12 + length;
        auto index = input.read(8, n*12);
        auto blob = input.read(8 + n*12, length);
        names.assign(reinterpret_cast<const char*>(blob.data()), length);
        entries.reserve(n);
        const auto end = names.rfind('\0');
        for (unsigned i = 0; i < n; ++i) {
            const auto* p = index.data() + 12*i;
            Entry e{little32(p), little32(p+4), little32(p+8)};
            check(end != std::string::npos && e.name < end, "BIN member name");
            check(e.start >= base && e.start <= file->length && e.size <= file->length - e.start,
                  "BIN member range");
            entries.push_back(e);
        }
    }
    Entry lookup(const std::string& name) const {
        int lo = 0, hi = int(entries.size()) - 1;
        while (lo <= hi) {
            int mid = (lo + hi) / 2;
            const auto entry = entries[unsigned(mid)];
            const int cmp = assetKey(names.c_str() + entry.name).compare(name);
            if (cmp == 0) return entry;
            if (cmp < 0) lo = mid + 1;
            else hi = mid - 1;
        }
        throw std::runtime_error("member absent from mounted BIN");
    }
};

inline std::vector<Byte> unpackAsset(std::vector<Byte> raw) {
    if (raw.size() < 12 || raw[0] != 'h' || raw[1] != 'z' || raw[2] != 'c' || raw[3] != '1')
        return raw;
    const auto expected = little32(raw.data()+4), header = little32(raw.data()+8);
    check(header <= raw.size() - 12 && header <= (1u << 20), "hzc1 header range");
    auto decoded = deflate::decode(raw.data()+12+header, raw.size()-12-header, expected);
    std::vector<Byte> result;
    result.reserve(header + decoded.size());
    result.insert(result.end(), raw.begin()+12, raw.begin()+12+header);
    result.insert(result.end(), decoded.begin(), decoded.end());
    return result;
}

struct Resources {
    using Disk = std::map<std::string, MountedFile>;
    Disk direct, local, fallback;
    std::map<std::string, Archive> cache;
    std::size_t indexBytes = 0;
    unsigned lookups = 0;
    std::array<unsigned, 5> last{}; // kind, offset, packed size, decoded size, cached indices
    bool enabled() const { return !direct.empty() || !local.empty() || !fallback.empty(); }

    void mount(std::string_view option, std::string_view alias, const std::filesystem::path& path) {
        auto& bank = option == "--loose" ? direct : option == "--bin" ? local : fallback;
        check(!alias.empty() && bank.size() < 256, "mount limit or empty alias");
        check(bank.try_emplace(assetKey(alias), path).second, "duplicate resource alias");
    }

    std::vector<Byte> load(std::string_view resource, std::string_view project) {
        ++lookups;
        const auto key = assetKey(resource);
        unsigned offset = 0, kind = 0;
        std::vector<Byte> bytes;
        auto loose = direct.find(key);
        if (loose != direct.end()) bytes = loose->second.read(0, loose->second.length);
        else {
            const auto slash = key.find('/');
            check(slash != std::string::npos && slash > 0, "expected group/member");
            const auto group = key.substr(0, slash);
            const auto alternative = [&]() -> MountedFile& {
                auto alt = fallback.find(assetKey(project) + "/" + group);
                check(alt != fallback.end(), "no matching BIN mount");
                return alt->second;
            };
            if (!cache.count(group)) {
                check(cache.size() < 16, "BIN index cache full");
                auto file = local.find(group);
                if (file != local.end()) cache.try_emplace(group, file->second, false);
                else cache.try_emplace(group, alternative(), true);
                const auto& index = cache.at(group);
                indexBytes += index.names.size() + index.entries.size() * sizeof(Archive::Entry);
                check(indexBytes <= (64u << 20), "BIN index budget exceeded");
            }
            const auto& bin = cache.at(group);
            const auto entry = bin.lookup(key.substr(slash+1));
            offset = entry.start;
            kind = bin.alternate ? 2 : 1;
            // The directory can change after the first lookup. The EXE
            // retains the index but rebuilds the alternate open path.
            bytes = (bin.alternate ? alternative() : *bin.file).read(offset, entry.size);
        }
        const auto size = unsigned(bytes.size());
        auto result = unpackAsset(std::move(bytes));
        last = {kind, offset, size, unsigned(result.size()), unsigned(cache.size())};
        return result;
    }
};
} // namespace fvp
