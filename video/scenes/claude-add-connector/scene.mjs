// Connect claude.ai, cut from a screen recording of a real session on genosai.dev with the sample
// account: copy the address in Genos, add it in Claude, press Allow. The views leave out the
// browser, Claude's sidebar and the marks of the extension that drove part of the take.
import { framed, framedCamera, ring } from "../../film/look.mjs";
import { seen } from "../../lib/recording.mjs";

const COPY = [1222, 1270, 1390];
const CLAUDE = [960, 515, 2050];
const CONSENT = [735, 640, 1960];
const DONE = [750, 636, 2560];
const AWAY = [1500, 800];

const copy = seen([2477, 1368], COPY);
const allow = seen([1917, 1567], CONSENT);
// Claude's "Connected to Genos MCP" note.
const [left, top] = seen([2745, 1958], DONE);
const [right, bottom] = seen([3283, 2045], DONE);

export default {
    length: 13,
    posterAt: 7.3,
    shots: [
        { at: 0, from: 46.5, view: COPY },
        { at: 2.3, from: 62.8, view: CLAUDE, fade: 0.25 },
        { at: 3.1, from: 64.2, to: 66.7, speed: 1.7, view: CLAUDE },
        { at: 4.6, from: 76, to: 77.15, view: CLAUDE },
        { at: 5.8, from: 185, view: CONSENT, fade: 0.25 },
        { at: 7.8, from: 246, view: CONSENT },
        { at: 8.7, from: 253.5, view: DONE, fade: 0.25 },
    ],
    film: () => ({
        css: framed,
        camera: framedCamera,
        cursor: [
            [0.3, 900, 560],
            [1.3, ...copy],
            [2.0, ...copy],
            [2.3, ...AWAY],
            [6.2, ...AWAY],
            [6.21, 1050, 640],
            [7.3, ...allow],
            [7.8, ...allow],
            [7.81, ...AWAY],
        ],
        presses: [
            [1.45, 1.63],
            [7.45, 7.63],
        ],
        ripples: [1.55, 7.55],
        rings: [ring([left, top, right - left, bottom - top], 9.0, 10.4)],
        captions: [
            { at: 0.2, out: 2.05, chip: true, text: "1. Copy the *address*" },
            { at: 2.4, out: 5.5, chip: true, text: "2. Add it in *Claude*" },
            { at: 5.95, out: 8.55, chip: true, text: "3. Press *Allow*" },
            { at: 8.85, out: 9.75, chip: true, text: "*Connected*" },
        ],
        end: { at: 10.2, line: "No key to copy, no code." },
    }),
};
