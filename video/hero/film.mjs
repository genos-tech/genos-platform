// The hero film, Claude with Genos: 70 s cut from the takes of six scenes, on the beat of its music
// (120 a minute, so every part starts on an even second). Times inside a part count from its own
// start. `take` is the scene it is cut from; `edit` (a Claude Code session) or `frames` (the app)
// sets its own timing.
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

/** 12 s. One line typed in Claude; the plan arrives in Genos. */
const LIST = beside(WIDE, 262, 0.84);
const ALL = placed(WIDE, [262, 48], [72, 18], 1.12);
const records = {
    take: "claude-records",
    length: 12,
    clicks: [2.8, 8],
    edit: ({ marks: m }) => ({
        front: "terminal",
        cuts: [
            [0, m.ask, 1],
            // Claude at work, sped up, until the plan is in Genos.
            [3.9, m.askSent + 15, (m.landed - m.askSent - 15.4) / 2.1],
            [6, m.landed, 1],
            [8, m.opened, 1],
            [9, m.opened + 1, 0], // stay on the list
        ],
        terminal: [
            [3.8, ...alone(ROWS)],
            [4.5, ...left(ROWS)],
            [9.2, ...left(ROWS)],
            [9.9, ...off(left(ROWS), -420)],
        ],
        app: [
            [3.8, ...off(LIST)],
            [4.5, ...LIST],
            [9.2, ...LIST],
            [10, ...ALL],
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
                [10, 640, 287, 1],
                [12, 640, 287, 1.02],
            ]),
            cursor: [
                [0, ...AWAY],
                [6.6, ...AWAY],
                [7.8, ...at],
                [8.4, ...at],
                [9.4, at[0] + 190, at[1] + 250],
                [10.2, ...AWAY],
            ],
            ripples: [8],
            // The plan has landed.
            rings: [ring([652, row - 12, 570, 24], 6.1, 7.6)],
            badges: [CLAUDE(0.4, 4), CLAUDE(4.5, 9.1, HALF), GENOS(4.5, 9.1, 1000), GENOS(10, 13)],
            captions: [
                { at: 0.25, out: 3.7, text: "Work with your *AI* as usual." },
                { at: 4.2, text: "It writes the *record.*" },
            ],
        };
    },
};

/** 6 s. A task's history: whose line is whose. */
const PANEL = 978;
const wrote = {
    take: "who-wrote-what",
    length: 6,
    clicks: [1.1],
    frames: ([comments, activity]) => [comments, { ...activity, at: 1.2 }],
    film({ activity, rows }) {
        const middle = (rows[0].text[1] + rows.at(-1).text[1]) / 2 + 9;
        const order = [...rows.filter((r) => r.mark), ...rows.filter((r) => !r.mark)];
        const when = (r) => [2.6, 2.8, 3.8, 4][order.indexOf(r)];
        return {
            camera: above([
                [0, PANEL, 500, 1.5],
                [1.2, PANEL, 500, 1.6],
                [1.5, PANEL, 500, 1.6],
                [2.5, PANEL + 5, middle, 2.3],
                [6, PANEL + 5, middle, 2.4],
            ]),
            cursor: [
                [0, activity[0] - 190, activity[1] + 120],
                [0.2, activity[0] - 190, activity[1] + 120],
                [1, ...activity],
                [1.4, ...activity],
                [2.4, activity[0] + 60, activity[1] - 190],
            ],
            ripples: [1.1],
            rings: rows.filter((r) => r.mark).map((r) => ring(r.mark, when(r), 9)),
            badges: [
                GENOS(0.2, 1.7),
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

/** The lines of a screen that was kept during the session (`ctx.data.screens`). */
const lineAt = ({ data }, name, what) => {
    const at = data.screens[name].split("\n").findIndex((line) => what.test(line));
    if (at < 0) throw new Error(`No line of ${name} matches ${what}`);
    return at;
};

/** 12 s. Claude draws the plan as an HTML page. Its diagram lies wide in Genos on the laptop, and
 * stacks on the phone. */
const LAPTOP = placed(WIDE, [0, 0], [32, 12], 0.95);
const DOWN = 576; // px: here the whole diagram is in the window
const DIAGRAM = placed(WIDE, [827, 420], [640, 284], 1.14);
const ASIDE = placed(WIDE, [407, 420], [22, 284], 0.97);
const PHONE = [1080, 288, 0.665, 1];
const page = {
    take: "claude-page",
    length: 12,
    clicks: [],
    edit({ marks: m, app, phone }) {
        // When a page stood this many px down: one picture for every step of the scroll.
        const laptop = (px) => m.note + ((m.noteRead - m.note) * px) / ((app.shots.length - 1) * 6);
        const hand = (px) =>
            m.phone + ((m.phoneRead - m.phone) * px) / ((phone.shots.length - 1) * 7);
        const diagram = laptop(DOWN);
        // The laptop stays on the diagram while the phone shows the same one.
        app.shots = app.shots.filter(([at]) => at <= diagram);
        return {
            front: "terminal",
            cuts: [
                [0, m.page, (m.pageSent - m.page) / 2.4],
                [2.6, m.pageSent + 15, (m.pageDone - m.pageSent - 15.5) / 1.1],
                [3.7, m.note, 0],
                [4.6, m.note, diagram - m.note],
                [5.6, diagram, 0],
                [7.5, hand(290), 0],
                [8.9, hand(290), (hand(650) - hand(290)) / 2.1],
                [11, hand(650), 0],
            ],
            terminal: [
                [3.5, ...alone(ROWS)],
                [4.1, ...off(alone(ROWS), -1300)],
            ],
            app: [
                [3.5, ...off(LAPTOP, 2000)],
                [4.2, ...LAPTOP],
                [4.7, ...LAPTOP],
                [5.7, ...DIAGRAM],
                [7.5, ...DIAGRAM],
                [8.3, ...ASIDE],
            ],
            phone: [
                [7.6, PHONE[0], 1100, ...PHONE.slice(2)],
                [8.5, ...PHONE],
            ],
        };
    },
    film: () => ({
        camera: onSet([
            [0, 520, 480, 1.25],
            [2.4, 640, 287, 1],
            [5.7, 640, 287, 1],
            [7.5, 640, 287, 1.03],
            [8.3, 640, 287, 1],
            [12, 640, 287, 1.02],
        ]),
        cursor: [[0, ...AWAY]],
        badges: [CLAUDE(0, 3.5), GENOS(4.1, 13)],
        captions: [
            { at: 0.2, out: 3.4, text: "Claude *draws* the plan." },
            { at: 3.7, out: 7.5, text: "Open it in *Genos.*" },
            { at: 7.8, text: "Or on your *phone.*" },
        ],
    }),
};

/** 12 s. A skill that comes with Genos, then one that the team wrote, both run by Claude. */
const PAGE = placed(WIDE, [722, 385], [640, 290], 1.7);
const skills = {
    take: "claude-day",
    length: 12,
    clicks: [6.4],
    edit(take) {
        const m = take.marks;
        const answer = alone(ROWS, lineAt(take, "catchup", /^ *Next:/) + 5);
        const draft = alone(ROWS, lineAt(take, "own", /posted!/) + 3);
        return {
            front: "terminal",
            cuts: [
                [0, m.menu + 0.1, 1.5],
                [1.2, m.catchup, 1],
                [1.5, m.catchup + 0.3, 0], // what the menu says about it
                [2.2, m.catchup + 0.3, 1.5],
                [3, m.catchupDone, 0],
                [4.7, m.skills, 0],
                [6.5, m.steps, 0],
                [8, m.own, 1.3],
                [10, m.ownDone, 0],
            ],
            terminal: [
                [2.98, ...alone(ROWS)],
                [3, ...answer],
                [4.7, ...answer],
                [5.2, ...off(answer, -1300)],
                [7.6, ...off(alone(ROWS), -1300)],
                [8.1, ...alone(ROWS)],
                [9.98, ...alone(ROWS)],
                [10, ...draft],
            ],
            app: [
                [4.7, ...off(PAGE, 2400)],
                [5.3, ...PAGE],
                [7.6, ...PAGE],
                [8.1, ...off(PAGE, 2400)],
            ],
        };
    },
    film({ skill }) {
        const at = onStage(skill, PAGE, WIDE);
        return {
            camera: onSet([
                [0, 440, 480, 1.35],
                [2, 440, 480, 1.35],
                [2.9, 640, 287, 1],
                [12, 640, 287, 1],
            ]),
            cursor: [
                [0, ...AWAY],
                [5.3, ...AWAY],
                [6.2, ...at],
                [6.6, ...at],
                [7.4, ...AWAY],
            ],
            ripples: [6.4],
            badges: [CLAUDE(0, 4.7), GENOS(5.3, 7.6), CLAUDE(8.1, 13)],
            captions: [
                { at: 0.2, out: 4.6, text: "Genos brings *skills.*" },
                { at: 4.9, out: 7.8, text: "Add your *own.*" },
                { at: 8.1, text: "Claude *runs* them." },
            ],
        };
    },
};

/** 6 s. Genos AI shows the change and waits for a yes. */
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

/** 8 s. What Claude did: how much, and on which tasks. */
const SEEN = 480; // how far the page has moved when Claude's number stands in the middle
const TOP = placed(WIDE, [766, 84], [640, 12], 1.24);
const activity = {
    take: "claude-day",
    length: 8,
    clicks: [1.2],
    edit({ marks: m, app }) {
        // One picture for every 6 px of scrolling, at an even pace.
        const moved = (app.shots.filter(([at]) => at > m.activity).length - 1) * 6;
        const seen = m.activity + ((m.activityRead - m.activity) * SEEN) / moved;
        return {
            cuts: [
                [0, m.home, 0],
                [1.25, m.activity, 0],
                [1.9, m.activity, (seen - m.activity) / 0.9],
                [2.8, seen, 0],
                [4.6, seen, (m.activityRead - seen) / 1.2],
                [5.8, m.activityRead, 0],
            ],
            terminal: [[0, ...off(left(ROWS), -1300)]],
            app: [[0, ...TOP]],
        };
    },
    film({ tab, tile: [x, y, width, height] }) {
        const click = onStage(tab, TOP, WIDE);
        const [left, top] = onStage([x - 10, y - SEEN - 12], TOP, WIDE);
        const card = [left, top, (width + 20) * TOP[2], (height + 46) * TOP[2]];
        return {
            camera: onSet([
                [0, 640, 287, 1],
                [2, 640, 287, 1],
                [3, 480, 250, 1.35],
                [4.4, 480, 250, 1.38],
                [5.8, 560, 260, 1.12],
                [8, 560, 260, 1.16],
            ]),
            cursor: [
                [0, click[0] + 120, click[1] + 190],
                [1, ...click],
                [1.5, ...click],
                [2.3, ...AWAY],
            ],
            ripples: [1.2],
            rings: [ring(card, 3, 4.5, 2)],
            badges: [GENOS(0.2, 9)],
            captions: [
                { at: 0.2, out: 4.7, text: "See what your AI *did.*" },
                { at: 5, text: "Task by *task.*" },
            ],
        };
    },
};

/** 8 s. A decision is said once; a new session answers from it. */
const NOTE = placed(APP, [600, 62], [890, 0], 1.06);
const DAY = "January 15";
const session = {
    take: "next-session",
    length: 8,
    clicks: [],
    edit(take) {
        const m = take.marks;
        const screen = take.lines.slice(-ROWS);
        const first = screen.findIndex((line) => /^●/.test(line) && line.includes(DAY));
        const answer = alone(ROWS, first + 12);
        take.app.points.answer = onTerminal({ ...take, lines: screen }, DAY, answer);
        return {
            cuts: [
                [0, m.ask, 2.6],
                [2, m.note - 0.05, 1],
                [4.1, m.again, 1.5],
                [5.6, m.againDone, 1],
            ],
            terminal: [
                [2, ...alone(ROWS)],
                [2.5, ...left(ROWS)],
                [3.7, ...left(ROWS)],
                [4.1, ...alone(ROWS)],
                [5.58, ...alone(ROWS)],
                [5.6, ...answer],
            ],
            app: [
                [2, ...off(NOTE, 2100)],
                [2.5, ...NOTE],
                [3.7, ...NOTE],
                [4.1, ...off(NOTE, 2100)],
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
                [1.8, 640, 287, 1],
                [5.6, 640, 287, 1],
                [8, 640, 287, 1.03],
            ]),
            cursor: [[0, ...AWAY]],
            rings: [ring(note, 2.7, 3.6), ring(answer, 6, 9, 3)],
            badges: [
                CLAUDE(0, 1.9),
                GENOS(2.5, 3.6, 450),
                CLAUDE(4.1, 9, 100, "Claude, new session"),
            ],
            captions: [
                { at: 0.2, out: 3.8, text: "Say it *once.*" },
                { at: 4.1, text: "The *next* *session* can read it." },
            ],
        };
    },
};

/** 6 s, after the last part. */
const END = {
    length: 6,
    line: "Let AI do the work. Keep the record in your hands.",
    button: "Try the demo",
    address: "genosai.dev",
    credit: "Music: “Inspired” Kevin MacLeod (incompetech.com), CC BY 4.0",
};

const PARTS = { records, wrote, page, skills, asks, activity, session };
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
/** The plan on the laptop and on the phone. */
export const POSTER = 28.6;
/** The loop for the top of the home page, film time: the plan lands, then Claude draws it. */
export const LOOP = [
    [0, 9],
    [22.6, 29.6],
];
