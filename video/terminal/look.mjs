// What the terminal scenes share: where the two windows stand, and the words under them.

/** The app's window in page px. */
export const APP = { width: 900, height: 760 };
/** Wide enough for the task list beside an open task. */
export const WIDE = { width: 1280, height: 800 };

/** Below this line (film set px) is the band with the words. */
export const FLOOR = 574;

const LINE = 20.675; // the height of a terminal line at scale 1
const HEAD = 34; // the frame above the first line
const FOOT = 16;

/**
 * The terminal, with line `to` (from 0) standing on the floor; if left out, the frame under
 * the line being typed. Claude
 * Code fills the whole window and keeps no scrollback, so a long answer is filmed in a tall
 * terminal and the window moves.
 */
function terminalAt(x, scale, rows, to = rows - 2) {
    const height = HEAD + rows * LINE + FOOT;
    const below = FOOT + (rows - 1 - to) * LINE - LINE / 2;
    return [x, FLOOR - (height / 2 - below) * scale, scale, 1];
}
/**
 * A small window that shows only the terminal's lines `from` to `to`, its middle at `[x, y]`: the
 * picture is cut above and below them (the last two numbers, in the window's own px).
 */
export function strip(rows, [from, to], [x, y], scale, air = 9) {
    const height = HEAD + rows * LINE + FOOT;
    const middle = HEAD + ((from + to + 1) / 2) * LINE - height / 2;
    const above = HEAD + from * LINE - air;
    return [x, y - middle * scale, scale, 1, above, height - (HEAD + (to + 1) * LINE + air)];
}
/** How far a line's lower edge is from the window's top, and its upper edge from the bottom. */
export const lineEdges = (rows, line) => ({
    bottom: HEAD + (line + 1) * LINE,
    top: FOOT + (rows - line) * LINE,
});
/** The middle of a terminal line (from 0) in film set px, when the terminal stands at `place`. */
export const lineY = (rows, line, [, y, scale]) =>
    y + (HEAD + (line + 0.5) * LINE - (HEAD + rows * LINE + FOOT) / 2) * scale;
/** Alone and large: 14 lines in view. */
export const alone = (rows = 26, to, scale = 1.95) => terminalAt(640, scale, rows, to);
/** On the left half. */
export const left = (rows = 26, to, scale = 1.02, x = 310) => terminalAt(x, scale, rows, to);
/** The line of the final screen that matches `what`. */
export function lineOf({ lines, terminal }, what) {
    const at = lines.slice(-terminal.rows).findLastIndex((l) => what.test(l));
    if (at < 0) throw new Error(`No line matches ${what}`);
    return at;
}
/** The app on the right half. */
export const right = (scale = 0.68, x = 950, { height } = APP) => [
    x,
    FLOOR - (height * scale) / 2,
    scale,
    1,
];
/** The app with its page px `[px, py]` at `[x, y]` of the film set. */
export const placed = ({ width, height }, [px, py], [x, y], scale) => [
    x + (width / 2 - px) * scale,
    y + (height / 2 - py) * scale,
    scale,
    1,
];
/** The app behind the terminal's right edge, from its page px `from` on. */
export const beside = (window, from, scale) => placed(window, [from, 0], [640, 18], scale);
/** A window waiting beside the picture. */
export const off = ([, y, scale], x = 1900) => [x, y, scale, 1];

/** Captions stand in a light band under the windows. */
export const css = `
#root { background: #faf8ff; }
#ui { border-radius: 0; }
.cap { left: 0; right: 0; top: 896px; text-align: center; font-size: 96px; }
`;

/** The drawn cursor, waiting outside the picture. */
export const AWAY = [1400, 820];
/** The camera rests: the windows move instead. */
export const still = [[0, 640, 360, 1]];
