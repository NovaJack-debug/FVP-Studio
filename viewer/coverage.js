// Alpha-only illustration of a single white 4x4 cell, with zero neighbours.
// The 2x side follows FVP Studio 1.00, native/coverage.h, hd_sample.
function coverage(bits) {
  const stock = Math.floor(bits.reduce((v, b) => v + b, 0) * 255 / 16);
  const weights = [1, 3, 3, 1];
  const sharp = [];
  for (const y of [0, 2]) {
    for (const x of [0, 2]) {
      let sum = 0;
      for (let j = 0; j < 4; ++j) {
        for (let i = 0; i < 4; ++i) {
          const sx = x + i - 1, sy = y + j - 1;
          if (sx >= 0 && sx < 4 && sy >= 0 && sy < 4)
            sum += bits[4 * sy + sx] * weights[i] * weights[j];
        }
      }
      sharp.push(Math.floor((255 * sum + 32) / 64));
    }
  }
  return {stock, sharp};
}
