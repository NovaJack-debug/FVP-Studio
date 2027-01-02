#pragma once
#include "value.hpp"
#include <algorithm>
#include <numeric>

namespace fvp {
// Shared with the script's Rand. Consume values in the order of the original
// CRT calls, including the two extra draws for a nonconstant depth interval.
inline int nextRandom(std::uint32_t& state) {
    state = state * 0x343fdu + 0x269ec3u;
    return int((state >> 16) & 0x7fff);
}

struct Flake {
    int sprite = 0;
    float depth = 0, x = 0, y = 0;
};

struct Snow {
    bool running = false;
    // Standalone VM probes do not create a device. Scene and window paths
    // observe the reduced significand of the original 32-bit D3D9 host.
    bool devicePrecision = false;
    double arithmetic(double x) const {
        return devicePrecision ? double(float(x)) : x;
    }
    int width = 0, height = 0, graph = 0, cellW = 0, cellH = 0, cells = 0;
    int nearZ = 0, farZ = 0, midZ = 0, count = 0;
    int vy = 0, vx = 0, vz = 0, jitter = 0;
    int nearAlpha = 0, farAlpha = 0, midAlpha = 0;
    std::vector<Flake> flakes;
    std::vector<int> order;

    Size area(Size canvas) const {
        return {width ? width : canvas.width, height ? height : canvas.height};
    }

    void sortDepth() {
        if (running)
            std::stable_sort(order.begin(), order.end(), [&](int a, int b) {
                return flakes[a].depth > flakes[b].depth;
            });
    }

    void spawn(Flake& f, Size screen, std::uint32_t& seed) const {
        f.depth = float(nearZ);
        if (farZ > nearZ) {
            f.depth += float(nextRandom(seed) % (farZ - nearZ));
            f.depth += float(nextRandom(seed) & 255) / 256;
        }
        const float scale = 1000.f / f.depth;
        auto coord = [&](int length, int cell) {
            const double extent = arithmetic(cell * 0.5 * scale);
            const float low = float(-extent);
            const float range = float(length + extent) - low;
            return std::fmod(float(nextRandom(seed)), range) + low;
        };
        f.x = coord(screen.width, cellW);
        f.y = coord(screen.height, cellH);
        f.sprite = nextRandom(seed) % cells;
    }

    void configure(const Value* a, Size canvas, std::uint32_t& seed, bool device) {
        constexpr int limits[][2] = {
            {0,4096}, {0,4096}, {0,4095}, {2,64}, {2,64}, {1,16}, {10,10000}, {10,10000},
            {1,1024}, {-4096,4096}, {-4096,4096}, {-4096,4096}, {0,1024}
        };
        for (unsigned i = 0; i < 13; ++i)
            if (!within(a[i+1], limits[i][0], limits[i][1])) return;
        if (a[7].integer() > a[8].integer()) return;
        width = a[1].integer();
        height = a[2].integer();
        graph = a[3].integer();
        cellW = a[4].integer();
        cellH = a[5].integer();
        cells = a[6].integer();
        nearZ = a[7].integer();
        farZ = a[8].integer();
        count = a[9].integer();
        vy = a[10].integer();
        vx = a[11].integer();
        vz = a[12].integer();
        jitter = a[13].integer();
        nearAlpha = within(a[14], 0, 255) ? a[14].integer() : 255;
        farAlpha = within(a[15], 0, 255) ? a[15].integer() : 255;
        midZ = within(a[16], 10, 10000) ? a[16].integer() : nearZ;
        midAlpha = within(a[17], 0, 255) ? a[17].integer() : nearAlpha;
        populate(canvas, seed, device);
    }

    // Load saves the parameters, then seeds fresh particles from the current
    // random stream. Individual positions are not part of a snow record.
    void populate(Size canvas, std::uint32_t& seed, bool device) {
        devicePrecision = device;
        flakes.resize(count);
        order.resize(count);
        std::iota(order.begin(), order.end(), 0);
        for (auto& f : flakes) spawn(f, area(canvas), seed);
        sortDepth();
    }

    // Keep the single-precision stores between the original x87 operations.
    void project(Flake& f, Size screen, float delta) const {
        if (delta == 0) return;
        const float oldScale = 1000.f / f.depth;
        f.depth += delta;
        check(f.depth != 0, "unsupported snow depth crossing");
        const double ratio = arithmetic(double(1000.f / f.depth) / oldScale);
        auto move = [ratio](float n, float center) {
            return center + float((n - center) * ratio);
        };
        f.x = move(f.x, screen.width * 0.5f);
        f.y = move(f.y, screen.height * 0.5f);
    }

    void rewind(Flake& f, Size screen) const {
        if (!vx && !vy && !vz) return;
        // A recycled particle begins just outside the field. The engine
        // backtracks it in 13 ms increments with the unperturbed velocities.
        for (int i = 0; i < 1000000; ++i) {
            project(f, screen, float(-vz * 13.0 / 1000));
            const float scale = 1000.f / f.depth;
            f.x += float(arithmetic(arithmetic(-vx * double(scale)) * 13) / 1000);
            f.y += float(arithmetic(arithmetic(-vy * double(scale)) * 13) / 1000);
            const double w = arithmetic(cellW * 0.5 * scale), h = arithmetic(cellH * 0.5 * scale);
            if (f.x < -w || f.x > arithmetic(screen.width + w) || f.y < -h || f.y > arithmetic(screen.height + h)
                || f.depth < nearZ || f.depth > farZ) return;
        }
        throw std::runtime_error("snow rewind limit");
    }

    void advance(int ticks, Size canvas, std::uint32_t& seed) {
        if (!running) return;
        ticks = std::abs(ticks);
        const auto screen = area(canvas);
        const auto speed = [&](int base) {
            return jitter ? base + nextRandom(seed) % (2*jitter + 1) - jitter : base;
        };
        for (auto& f : flakes) {
            const auto old = f;
            project(f, screen, float(arithmetic(vz * double(ticks)) / 1000));
            const float scale = 1000.f / f.depth;
            const double dt = arithmetic(arithmetic(scale * double(ticks)) / 1000);
            f.x += float(speed(vx) * dt);
            f.y += float(speed(vy) * dt);
            const double w = arithmetic(cellW * 0.5 * scale), h = arithmetic(cellH * 0.5 * scale);
            if ((old.x > f.x && f.x < -w) || (old.x < f.x && f.x > arithmetic(screen.width + w)) ||
                (old.y > f.y && f.y < -h) || (old.y < f.y && f.y > arithmetic(screen.height + h)) ||
                (old.depth > f.depth && f.depth < nearZ) || (old.depth < f.depth && f.depth > farZ)) {
                spawn(f, screen, seed);
                rewind(f, screen);
            }
        }
        sortDepth();
    }
};
} // namespace fvp
