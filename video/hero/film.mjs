// The hero film: 60 s cut from the takes of six scenes, on the beat of its music (120 a minute, so
// every part starts on an even second). Times inside a part count from its own start. `take` is the
// scene it is cut from; `edit` (a Claude Code session) or `frames` (the app) sets its own timing.
import { ring } from "../film/look.mjs";
import { onStage } from "../terminal/cut.mjs";
import { APP, AWAY, WIDE, alone, beside, css as band, left, lineOf, off, placed } from "../terminal/look.mjs"; // prettier-ignore
import { onTerminal } from "../terminal/second.mjs";

const ROWS = 40;
const FLOOR = 861; // film px: below it is the band with the words, the same in every part
const css = `${band}
#stage::after {
    content: "";
    position: absolute;
    inset: ${FLOOR}px 0 0 0;
    background: #faf8ff;
    border-top: 2px solid #e3daf6;
}`;

/** Camera keys given as the place in the middle of the picture above the band: [t, x, y, zoom].
 * The picture never leaves the page; `bottom` is where its useful part ends. */
export const above = (keys, bottom = 720) =>
    keys.map(([t, x, y, zoom, ...turn]) => {
        const [w, up, down] = [640 / zoom, 360 / zoom, (FLOOR - 540) / 1.5 / zoom];
        const keep = (v, low, high) => Math.max(Math.min(v, high), low);
        const middle = y + (540 - FLOOR / 2) / 1.5 / zoom;
        return [t, keep(x, w, 1280 - w), keep(middle, up, bottom - down), zoom, ...turn];
    });
/** For a session: the film set ends at its own band. */
const onSet = (keys) => above(keys, 574);

// Whose window it is: low in the window, on the side where it covers no words.
const CLAUDE = (from, to, right = 100, text = "Claude") => ({ mark: "claude", text, right, y: 776, in: from, out: to }); // prettier-ignore
const GENOS = (from, to, x = 40) => ({ mark: "genos-logo", text: "Genos", x, y: 776, in: from, out: to }); // prettier-ignore
const HALF = 1015; // the terminal on the left half ends here, from the right

/** 0 to 14 s. One line typed in Claude; the plan arrives in Genos. */
const LIST = beside(WIDE, 262, 0.84);
const ALL = placed(WIDE, [262, 48], [72, 18], 1.12);
const records = {
    take: "claude-records",
    length: 14,
    clicks: [2.8, 8],
    edit: ({ marks: m }) => ({
        front: "terminal",
        cuts: [
            [0, m.ask, 1],
            // Claude at work, sped up, until the plan is in Genos.
            [3.9, m.askSent + 1.1, (m.landed - m.askSent - 1.5) / 2.1],
            [6, m.landed, 1],
            [8, m.opened, 1],
            [9, m.opened + 1, 0], // stay on the list
        ],
        terminal: [
            [3.8, ...alone(ROWS)],
            [4.5, ...left(ROWS)],
            [9.8, ...left(ROWS)],
            [10.5, ...off(left(ROWS), -420)],
        ],
        app: [
            [3.8, ...off(LIST)],
            [4.5, ...LIST],
            [9.8, ...LIST],
            [10.6, ...ALL],
        ],
    }),
    film({ expand, id }) {
        const at = onStage(expand, LIST, WIDE);
        const row = onStage(id, LIST, WIDE)[1];
        return {
            camera: onSet([
                [0, 440, 480, 1.5],
                [0.6, 440, 480, 1.5],
                [3.7, 640, 287, 1],
                [10.6, 640, 287, 1],
                [14, 640, 287, 1.03],
            ]),
            cursor: [
                [0, ...AWAY],
                [6.6, ...AWAY],
                [7.8, ...at],
                [8.4, ...at],
                [9.4, at[0] + 190, at[1] + 250],
                [9.9, at[0] + 190, at[1] + 250],
                [10.8, ...AWAY],
            ],
            ripples: [8],
            // The plan has landed.
            rings: [ring([652, row - 12, 570, 24], 6.1, 7.6)],
            badges: [
                CLAUDE(0.4, 4),
                CLAUDE(4.5, 9.7, HALF),
                GENOS(4.5, 9.7, 1000),
                GENOS(10.6, 15),
            ],
            captions: [
                { at: 0.25, out: 3.7, text: "Work with your *AI* as usual." },
                { at: 4.2, text: "It writes the *record.*" },
            ],
        };
    },
};

/** 14 to 22 s. A task's history: whose line is whose. */
const PANEL = 978;
const wrote = {
    take: "who-wrote-what",
    length: 8,
    clicks: [1.5],
    frames: ([comments, activity]) => [comments, { ...activity, at: 1.6 }],
    film({ activity, rows }) {
        const middle = (rows[0].text[1] + rows.at(-1).text[1]) / 2 + 9;
        const order = [...rows.filter((r) => r.mark), ...rows.filter((r) => !r.mark)];
        const when = (r) => [3.5, 3.75, 5, 5.25][order.indexOf(r)];
        return {
            camera: above([
                [0, PANEL, 500, 1.5],
                [1.6, PANEL, 500, 1.6],
                [2, PANEL, 500, 1.6],
                [3.2, PANEL + 5, middle, 2.3],
                [8, PANEL + 5, middle, 2.42],
            ]),
            cursor: [
                [0, activity[0] - 190, activity[1] + 120],
                [0.3, activity[0] - 190, activity[1] + 120],
                [1.35, ...activity],
                [1.9, ...activity],
                [3.1, activity[0] + 60, activity[1] - 190],
            ],
            ripples: [1.5],
            rings: rows.filter((r) => r.mark).map((r) => ring(r.mark, when(r), 9)),
            badges: [
                GENOS(0.2, 2.2),
                ...rows.map(({ mark, text: [, y, , height] }) => ({
                    ...(mark ? { mark: "claude", text: "Claude" } : { text: "You" }),
                    world: true,
                    x: 1162,
                    y: y + height / 2 - 11,
                    in: 0,
                    out: 9,
                })),
            ].map((b, i) => (i ? { ...b, in: when(rows[i - 1]) } : b)),
            captions: [{ at: 0.2, text: "See *who* wrote what." }],
        };
    },
};

/** 22 to 32 s. A decision is said once; a new session answers from it. */
const NOTE = placed(APP, [600, 62], [890, 0], 1.06);
const DAY = "January 15";
const session = {
    take: "next-session",
    length: 10,
    clicks: [2.05, 6.9],
    edit(take) {
        const m = take.marks;
        const screen = take.lines.slice(-ROWS);
        const first = screen.findIndex((line) => /^●/.test(line) && line.includes(DAY));
        const answer = alone(ROWS, first + 12);
        take.app.points.answer = onTerminal({ ...take, lines: screen }, DAY, answer);
        return {
            cuts: [
                [0, m.ask, 2.25],
                [2.5, m.note - 0.05, 1],
                [5.2, m.again, 1.25],
                [7, m.againDone, 1],
            ],
            terminal: [
                [2.5, ...alone(ROWS)],
                [3, ...left(ROWS)],
                [4.6, ...left(ROWS)],
                [5.1, ...alone(ROWS)],
                [6.98, ...alone(ROWS)],
                [7, ...answer],
            ],
            app: [
                [2.5, ...off(NOTE, 2100)],
                [3, ...NOTE],
                [4.6, ...NOTE],
                [5.1, ...off(NOTE, 2100)],
            ],
        };
    },
    film({ day, answer }) {
        const note = [...onStage(day, NOTE, APP), day[2] * NOTE[2], day[3] * NOTE[2]];
        return {
            // The second ring stands on the dark terminal.
            css: "#ring1 { border-color: #a78bfa; box-shadow: 0 0 0 4px rgba(167, 139, 250, 0.3); }",
            camera: onSet([
                [0, 560, 480, 1.18],
                [2.3, 640, 287, 1],
                [7, 640, 287, 1],
                [10, 640, 287, 1.03],
            ]),
            cursor: [[0, ...AWAY]],
            rings: [ring(note, 3.5, 4.5), ring(answer, 7.6, 11, 3)],
            badges: [
                CLAUDE(0, 2.35),
                GENOS(3, 4.5, 450),
                CLAUDE(5.1, 11, 100, "Claude, new session"),
            ],
            captions: [
                { at: 0.2, out: 4.6, text: "Say it *once.*" },
                { at: 5.05, text: "The *next* *session* can read it." },
            ],
        };
    },
};

/** 32 to 42 s. One due date is dragged, and everything after it turns red. */
const DRAG = [1.8, 4.3];
const slips = {
    take: "line-map",
    length: 10,
    clicks: [1.6, 4.5],
    frames: ([still, drag, dropped]) => [
        still,
        { ...drag, at: DRAG[0] + 1 / 60 },
        { ...dropped, at: DRAG[1] + 0.2 },
    ],
    film({ dot: [x, y], by, headline: h }) {
        return {
            camera: above([
                [0, x + 150, y + 10, 1.95, -14, 8],
                [1.5, x + 160, y + 15, 1.75, -2, 1],
                [1.9, x + 170, y + 15, 1.72, 0, 0],
                [4, 650, 230, 1.06],
                [5.2, 650, 230, 1.06],
                [6.2, h.x + 265, h.y + 60, 1.95],
                [7.6, h.x + 268, h.y + 60, 2],
                [8.6, 760, 240, 1.22],
                [10, 780, 240, 1.26],
            ]),
            cursor: [
                [0, x + 190, y + 130],
                [0.3, x + 190, y + 130],
                [1.5, x, y],
                [DRAG[0], x, y],
                [DRAG[1], x + by, y],
                [4.6, x + by, y],
                [5.8, x + by + 110, y + 170],
            ],
            presses: [[1.6, 4.5]],
            ripples: [1.6],
            marks: [{ x: h.x, y: h.y + h.height - 1, width: h.width, in: 6, out: 7.6 }],
            badges: [GENOS(0.2, 11)],
            captions: [
                { at: 0.2, out: 2.6, text: "One date *slips.*" },
                { at: 2.9, text: "The rest !follows.!" },
            ],
        };
    },
};

/** 42 to 48 s. Genos AI shows the change and waits for a yes. */
const asks = {
    take: "asks-first",
    length: 6,
    clicks: [1.8, 4],
    frames: ([still, typed, card, done]) => [
        still,
        { ...typed, at: 0.1 },
        { ...card, at: 2, fade: 0.25 },
        { ...done, at: 4.15, fade: 0.18 },
    ],
    film: ({ field, due, button }) => ({
        camera: above([
            [0, 790, field[1], 1.35],
            [1.9, 730, field[1], 1.65],
            [2, 730, field[1], 1.65],
            [2.01, 710, due[1] + 10, 1.85],
            [2.8, 690, due[1] + 10, 2.1],
            [6, 690, due[1] + 14, 2.16],
        ]),
        cursor: [
            [0, 800, field[1] + 70],
            [2.6, 760, due[1] + 90],
            [3.7, ...button],
            [4.4, ...button],
            [5.2, button[0] + 130, button[1] + 60],
        ],
        presses: [[3.95, 4.1]],
        ripples: [4],
        rings: [ring(due, 2.7, 3.85)],
        badges: [GENOS(0.2, 7)],
        captions: [{ at: 0.2, text: "Genos AI *asks* *first.*" }],
    }),
};

/** 48 to 54 s. The day in one answer, then the task it names. */
const TALL = 60;
const TASK = placed(APP, [486, 16], [640, 14], 1.55);
const day = {
    take: "claude-catchup",
    length: 6,
    clicks: [1.85],
    edit(take) {
        const m = take.marks;
        const top = lineOf(take, /^ +Needs you/) - 1;
        return {
            front: "terminal",
            cuts: [
                [0, m.ask, 1.2],
                [2, m.askDone, 1],
                [4, m.open + 1, 1],
            ],
            terminal: [
                [1.98, ...alone(TALL)],
                [2, ...alone(TALL, top + 13)],
                [4, ...alone(TALL, top + 13)],
                [4.6, ...left(TALL, top + 25)],
            ],
            app: [
                [4, ...off(TASK)],
                [4.6, ...TASK],
            ],
        };
    },
    film: () => ({
        camera: onSet([
            [0, 520, 480, 1.25],
            [1.8, 640, 287, 1],
            [2, 640, 287, 1],
            [2.01, 640, 200, 1.05],
            [3.9, 640, 287, 1],
        ]),
        cursor: [[0, ...AWAY]],
        badges: [CLAUDE(0, 4), CLAUDE(4.6, 7, HALF), { ...GENOS(4.6, 7), x: undefined, right: 70 }],
        captions: [{ at: 0.2, text: "Your day, *ready.*" }],
    }),
};

/** 54 to 60 s, over the last part. */
const END = {
    length: 6,
    line: "Let AI do the work. Keep the record in your hands.",
    button: "Try the demo",
    address: "genosai.dev",
    credit: "Music: “Inspired” Kevin MacLeod (incompetech.com), CC BY 4.0",
};

const PARTS = { records, wrote, session, slips, asks, day };
export const ORDER = Object.keys(PARTS);

/** The film with its parts in this order: every part with its start, and the end card on the last.
 * `id` names the rendered part. */
export function film(order = ORDER) {
    let at = 0;
    const parts = order.map((name, i) => {
        const part = PARTS[name];
        const start = at;
        const last = i === order.length - 1;
        const length = part.length + (last ? END.length : 0);
        at += length;
        const spec = (points) => {
            const made = part.film(points);
            const end = last && { end: { ...END, at: part.length } };
            return { ...made, ...end, length, css: css + (made.css ?? "") };
        };
        return { ...part, id: last ? `${name}-end` : name, start, length, film: spec };
    });
    const clicks = parts.flatMap((p) => p.clicks.map((t) => p.start + t));
    return { parts, length: at, clicks };
}
export const POSTER = 9.2;
/** The loop for the top of the home page, film time: the plan lands, then one date slips. */
export const LOOP = [
    [0, 9],
    [32, 39],
];
