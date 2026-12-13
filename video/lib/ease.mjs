/** Cubic ease in and out, 0..1. The recorder's mouse and the drawn cursor both move by it. */
export const ease = (p) =>
    p <= 0 ? 0 : p >= 1 ? 1 : p < 0.5 ? 4 * p * p * p : 1 - (-2 * p + 2) ** 3 / 2;
