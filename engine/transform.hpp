#pragma once
#include <cmath>

namespace fvp::render {
// Observed on the 32-bit D3D9 device created with behavior flags 0x24.
// Keep single-precision intermediates even if the compiler can fuse operations.
inline float single(float v) {
    volatile float rounded = v;
    return rounded;
}

struct Rotation {
    float angle, cosine, sine;
    explicit Rotation(int value) {
        // DrawGraph at 0x2B1DE, DrawHistory and DrawMedia use the same
        // double constants. The x87 control word rounds each arithmetic step.
        angle = single(single(float(value)/3600.0f)*3.1415927410125732f);
        cosine = float(std::cos(double(angle)));
        sine = float(std::sin(double(angle)));
    }
};

struct Affine {
    float xx, xy, yx, yy, tx, ty;

    Affine(int angle, float scaleX, float scaleY, float x, float y) : tx(x), ty(y) {
        const Rotation r(angle);
        xx = single(r.cosine*scaleX);
        xy = single(r.sine*scaleY);
        yx = single(-r.sine*scaleX);
        yy = single(r.cosine*scaleY);
    }
    static float projected(int position, int eye, int scale, float factor, int center) {
        const float offset = single(single(float(eye)*1000.f)/float(scale));
        return single(single(single(float(position)-offset)*factor)+float(center));
    }
    static float axis(float x, float y, float a, float b, float t) {
        // The 32-bit D3DXVec2Transform adds the translation to the X term
        // first. The 64-bit library adds the two products first.
        return single(single(single(x*a)+t)+single(y*b));
    }
    float x(float dx, float dy) const { return axis(dx,dy,xx,yx,tx); }
    float y(float dx, float dy) const { return axis(dx,dy,xy,yy,ty); }
};
} // namespace fvp::render
