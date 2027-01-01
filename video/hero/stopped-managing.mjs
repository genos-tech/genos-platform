// "One job, from start to finish" (MIP-4202), 53 s, cut from one take of `stopped-managing`:
// `npm run hero -- <music.mp3> --film stopped-managing`. In posts its title is "I stopped managing my
// tasks". Film times are seconds of the film; `m.*` are the moments of the take. A new take words
// things its own way: look at the terminal rows and the places in the app again.
import { ring } from "../film/look.mjs";
import { onStage } from "../terminal/cut.mjs";
import { AWAY, alone, css as band, off, placed, still } from "../terminal/look.mjs";

const ROWS = 36;
const LENGTH = 46; // until the end card
const css = `${band}
#stage::after {
    content: "";
    position: absolute;
    inset: 861px 0 0 0;
    background: #faf8ff;
    border-top: 2px solid #e3daf6;
}
.cap { font-size: 92px; }
`;

/** The app, large enough to read on a phone: its page px `[x, y]` in the middle of the picture. */
const view = (size, x, y, scale) => placed(size, [x, y], [640, 287], scale);
/** Typing: the input line, at the bottom of the terminal. */
const INPUT = alone(ROWS, ROWS - 1, 2.2);
/** The new session's answer, high on its screen; the header above stays out of the picture. */
const ANSWER = alone(ROWS, 19, 2.1);

/** Places that change at once (a cut), and drift where two keys of one place differ. */
const hold = (...parts) =>
    parts.flatMap(([from, to, place, end = place]) => [
        [from, ...place],
        [to - 0.01, ...end],
    ]);

// Whose window: over the terminal's empty top right, under the app's bottom right.
const CLAUDE = (from, to, text = "Claude Code") => ({ mark: "claude", text, right: 60, y: 32, in: from, out: to }); // prettier-ignore
const GENOS = (from, to) => ({ mark: "genos-logo", text: "Genos", right: 60, y: 765, in: from, out: to }); // prettier-ignore

const story = {
    take: "stopped-managing",
    length: LENGTH,
    clicks: [34.1],
    edit({ marks: m, app }) {
        const size = app.size;
        // When the row changed from WIP to Pending.
        const flip = m.pending ?? m.askSent + 46.8; // the take of 2027-01-01 has no mark
        const list = view(size, 720, 165, 1.75);
        const away = off(list, 2600);
        const gone = off(INPUT, -1800);
        return {
            front: "terminal",
            cuts: [
                [0, m.ask + 0.2, (m.askSent - m.ask) / 5.3],
                [5.6, m.askSent + 0.3, 1],
                [6.2, m.askSent + 5.6, 1],
                [7, m.landed - 1, 1],
                [9.5, m.landed + 2, 0],
                [13, flip - 1.2, 1],
                [15.5, flip + 1.5, 0],
                [17, m.comments, 0],
                [21, m.note, 0],
                [27, m.inbox, 0],
                [32.8, m.choose, 0],
                [34.15, m.saved, 0],
                [39, m.again + 0.1, 1.4],
                [40.6, m.againSent + 3, 2.6],
                [42, m.againSent + 6.4, 1.5],
            ],
            terminal: hold([0, 7, INPUT], [7, 39, gone], [39, 40.6, INPUT], [40.6, 55, ANSWER]),
            app: hold(
                [0, 7, away],
                [7, 17, list],
                [17, 21, view(size, 854, 390, 1.85), view(size, 854, 560, 1.85)],
                [21, 27, view(size, 888, 250, 2.05), view(size, 888, 315, 2.05)],
                [27, 34.3, view(size, 375, 255, 2.03)],
                // Wider after the click, so that the whole "Saved" line is read.
                [35, 39, view(size, 420, 255, 1.83)],
                [39, 55, away],
            ),
        };
    },
    film({ size, option }) {
        const window = { width: 1200, height: 760 }; // the app's page px, as the scene films it
        const LIST = view(window, 720, 165, 1.75);
        const INBOX = view(window, 375, 255, 2.03);
        const SAVED = view(window, 420, 255, 1.83);
        const box = (place, [x, y, width, height]) => [...onStage([x, y], place, window), width * place[2], height * place[2]]; // prettier-ignore
        const at = onStage(option, INBOX, window);
        return {
            camera: still,
            cursor: [
                [0, ...AWAY],
                [31, ...AWAY],
                [32.9, ...at],
                [34.9, ...at],
                [36.5, ...AWAY],
            ],
            presses: [[34.05, 34.2]],
            ripples: [34.1],
            rings: [
                ring(box(LIST, [540, 170, 92, 26]), 14.4, 16.8),
                ring(box(SAVED, [132, 286, 610, 28]), 35.2, 38.6, 3),
            ],
            badges: [
                CLAUDE(0.3, 6.9),
                GENOS(7.2, 38.8),
                CLAUDE(39.2, 46.5, "Claude Code, new session"),
            ],
            captions: [
                { at: 0.4, out: 6.7, text: "One job, from *start* to *finish.*" },
                { at: 7.4, out: 12.6, text: "The task *appears.*" },
                { at: 13.2, out: 20.6, text: "So does the *progress.*" },
                { at: 21.2, out: 26.6, text: "And *why* it was done that way." },
                { at: 27.2, out: 32.4, text: "What needs *me* waits for me." },
                { at: 32.9, out: 38.6, text: "*One* *click* to answer." },
                { at: 39.2, text: "Still by hand: tell Claude to *go* *on.*" },
            ],
        };
    },
};

const END = {
    length: 7,
    title: "Your work organizes itself.",
    line: "Genos helps keep your tasks, progress and decisions organized.",
    button: "Start free",
    address: "genosai.dev",
    note: "Tested most with Claude Code and the Genos plugin. Real sessions on demo data, shortened.",
    credit: "Music: “Inspired” Kevin MacLeod (incompetech.com), CC BY 4.0",
};

export const ORDER = ["story"];

export function film() {
    const length = story.length + END.length;
    const spec = (points) => {
        const made = story.film(points);
        return { ...made, end: { ...END, at: story.length }, length, css };
    };
    const part = { ...story, id: "story", start: 0, length, film: spec };
    return { parts: [part], length, clicks: story.clicks };
}

/** The question in the Inbox. */
export const POSTER = 30;
/** For the top of the home page, film time: the job is typed, the task appears. */
export const LOOP = [
    [1, 6],
    [7.4, 12.4],
];
