// The home page's main film (MIP-4202): three questions the viewer knows, then Genos answering the
// same three. Cut from one take of `three-questions` and the windows of `three-questions-before`:
// `npm run hero -- <music.mp3> --film three-questions`. Film times are seconds; `m.*` are moments of
// the take. A new take words things its own way: look at the terminal rows and the places in the app
// again.
import fs from "node:fs";
import path from "node:path";
import { config } from "../lib/stack.mjs";
import { onStage } from "../terminal/cut.mjs";
import { AWAY, css as band, placed, still, strip } from "../terminal/look.mjs";

const ROWS = 30;
const css = `${band}
#stage::after {
    content: "";
    position: absolute;
    inset: 861px 0 0 0;
    background: #faf8ff;
    border-top: 2px solid #e3daf6;
}
.cap { font-size: 92px; }
.cap:has(br) { top: 872px; font-size: 84px; }
.panel { font-weight: 600; letter-spacing: -0.035em; color: #1c1330; }
#panel0, #panel1, #panel2 { left: 290px; font-size: 104px; }
#panel0 { top: 130px; }
#panel1 { top: 350px; }
#panel2 { top: 570px; }
#panel3 { left: 170px; right: 170px; top: 84px; padding: 26px 60px 30px; background: #fff; border: 3px solid #cfc9da; border-radius: 10px; color: #8a8497; font-size: 78px; font-weight: 450; letter-spacing: -0.02em; }
#panel3 p { display: flex; justify-content: space-between; align-items: center; padding: 34px 0; border-bottom: 3px solid #e6e2ee; }
#panel3 p:last-child { border: 0; }
`;

// When each shot starts.
const T = {
    jobs: 0,
    questions: 4.6,
    board: 10,
    connect: 14.6,
    done: 19.6,
    waiting: 28.4,
    click: 33.6,
    go: 36.2,
    sent: 38,
    why: 39.6,
    asked: 41.2,
    note: 46.6,
    tickets: 51,
    end: 56,
};
const END = {
    length: 6.5,
    title: "Your work organizes itself.",
    line: "Genos helps keep your tasks, progress and decisions organized.",
    button: "Start free",
    address: "genosai.dev",
    note: "Tested most with Claude Code and the Genos plugin. Real sessions on demo data, shortened.",
    credit: "Music: “Inspired” Kevin MacLeod (incompetech.com), CC BY 4.0",
};

/** Places that change at once (a cut), and drift where two keys of one place differ. */
const hold = (...parts) =>
    parts.flatMap(([from, to, place, end = place]) => [
        [from, ...place],
        [to - 0.01, ...end],
    ]);
const GONE = [0, 0, 1, 0, 0, 0];

// Three small windows, one under the other.
const ORDER_IN_SHOT = ["bug", "launch", "suppliers"];
const SPOTS = [[590, 102], [640, 288], [690, 474]]; // prettier-ignore
const INPUT = [[26.1, 27.45], 7]; // the line being typed, between its two rules, and the air around it
const small = ([lines, air], spot, scale = 2.5) => strip(ROWS, lines, spot, scale, air);
/**
 * The three windows while the person types, then while Claude works on all of them. `work` says
 * where that is in each window: seconds after sending, and the line the job stands on by then.
 */
function threeWindows(windows, from, to, work) {
    const shown = {};
    ORDER_IN_SHOT.forEach((name, i) => {
        const tape = windows[name];
        const [after, line] = work[name];
        const working = small([[line, line + 2], 5], SPOTS[i]);
        const typed = from + 2.4 + i * 0.25;
        const typing = tape.marks[`${name}Sent`] - tape.marks[name] - 0.1;
        shown[name] = {
            tape,
            cuts: [
                [from, tape.marks[name], typing / (typed - from)],
                [typed, tape.marks[`${name}Sent`] + after, 1],
            ],
            place: [
                [0, ...GONE],
                [Math.max(from - 0.01, 0.001), ...GONE],
                [Math.max(from, 0.002), ...small(INPUT, SPOTS[i])],
                [typed - 0.01, ...small(INPUT, SPOTS[i])],
                [typed, ...working],
                [to - 0.01, ...working],
                [to, ...GONE],
            ],
        };
    });
    return shown;
}

const ALONE = { bug: [5.6, 9], launch: [11, 6], suppliers: [5.7, 6] };
const WITH_GENOS = { bug: [9, 9], launch: [2, 9], suppliers: [5.2, 9] };

/** The app, large enough to read on a phone: its page px `[x, y]` in the middle of the picture. */
const view = (x, y, scale) => placed({ width: 1200, height: 760 }, [x, y], [640, 287], scale);
const LIST = view(736, 210, 3);
/** All of the list, from its first row to its last. */
const ROLL = [view(736, 215, 2.6), view(736, 385, 2.6)];

// The Inbox and the note were photographed in a window 600 px wide: they stand large here.
const NARROW = { width: 600, height: 760 };
const narrow = (y, scale = 2.13) => placed(NARROW, [300, y], [640, 287], scale);
const INBOX = narrow(226);
const NOTE = narrow(197);
/** One window alone: the line being typed, then the lines from it on, large. */
const TYPING = strip(ROWS, INPUT[0], [640, 287], 2.7, INPUT[1]);
const GO = strip(ROWS, [17, 20], [640, 287], 2.7);
const ANSWER = strip(ROWS, [9, 17], [640, 287], 2.65, 2);

// Whose window it is.
const CLAUDE = (from, to, text = "Claude Code") => ({ mark: "claude", text, right: 48, y: 26, in: from, out: to }); // prettier-ignore
const GENOS = (from, to, text = "Genos") => ({ mark: "genos-logo", text, right: 48, y: 765, in: from, out: to }); // prettier-ignore

const OVER_LIST = (from, to) => ({ mark: "genos-logo", text: "Genos", x: 48, y: 117, in: from, out: to }); // prettier-ignore

const QUESTIONS = ["What got done?", "What\u2019s waiting for me?", "Why did we do it that way?"];
const BOARD = [
    ["Sign-up page", "In progress?"],
    ["Launch ideas", "No owner"],
    ["Supplier list", "No date"],
]
    .map(([task, state]) => `<p><span>${task}</span><span>${state}</span></p>`)
    .join("");

/** The moment the list first says `what` about a row. */
const when = (rows, what) => {
    const found = rows.find(([, text]) => what.test(text));
    if (!found) throw new Error(`The list never said ${what}`);
    return found[0];
};

const story = {
    take: "three-questions",
    length: T.end,
    clicks: [T.click],
    edit(take) {
        const { marks: m, windows } = take;
        const file = path.join(config().work, "three-questions-before", "session.json");
        const before = JSON.parse(fs.readFileSync(file, "utf8")).windows;
        const named = (prefix, shown) =>
            Object.fromEntries(Object.entries(shown).map(([name, w]) => [prefix + name, w]));
        const { rows } = take.data;
        const first = when(rows, /FERN-1\b/);
        return {
            cuts: [
                [0, 0, 0],
                // The empty list fills: about a minute and a half of work.
                [T.done, first - 0.15, 1],
                [T.done + 2, first + 1.85, (m.list - first - 1.85) / 5],
                [T.done + 7, m.list, 0], // stop here: the next thing the take does is open the Inbox
                [T.waiting, m.inbox600, 0],
                [T.click - 1, m.choose600, 0],
                [T.click + 0.05, m.saved600, 0],
                [T.note, m.note600, 0],
                [T.tickets, m.end, 0],
                [T.tickets + 1.6, m.open, 0],
            ],
            terminal: [[0, ...GONE]],
            app: hold(
                [0, T.done, GONE],
                [T.done, T.waiting, LIST],
                [T.waiting, T.go, INBOX],
                [T.go, T.note, GONE],
                [T.note, T.tickets, NOTE],
                [T.tickets, T.tickets + 1.6, LIST],
                // The last row is in view before the end card comes.
                [T.tickets + 1.6, T.end - 0.5, ...ROLL],
                [T.end - 0.5, T.end + 2, ROLL[1]],
            ),
            windows: {
                ...named("before-", threeWindows(before, T.jobs, T.questions - 0.1, ALONE)),
                ...named("with-", threeWindows(windows, T.connect, T.done, WITH_GENOS)),
                go: {
                    tape: windows.launch,
                    cuts: [
                        [0, 0, 0],
                        [T.go, windows.launch.marks.go, 1.7],
                        [T.sent, windows.launch.marks.goSent + 5.28, 0.15],
                    ],
                    place: hold([0, T.go, GONE], [T.go, T.sent, TYPING], [T.sent, T.why, GO], [T.why, T.end, GONE]), // prettier-ignore
                },
                why: {
                    tape: windows.why,
                    cuts: [
                        [0, 0, 0],
                        [T.why, windows.why.marks.why, 1.25],
                        [T.asked, windows.why.marks.whyDone - 0.5, 0],
                    ],
                    place: hold([0, T.why, GONE], [T.why, T.asked, TYPING], [T.asked, T.note, ANSWER], [T.note, T.end, GONE]), // prettier-ignore
                },
            },
        };
    },
    film(points) {
        const at = onStage(points.option600, INBOX, NARROW);
        return {
            camera: still,
            cursor: [
                [0, ...AWAY],
                [T.click - 2.2, ...AWAY],
                [T.click - 0.4, ...at],
                [T.click + 0.6, ...at],
                [T.click + 1.6, ...AWAY],
            ],
            presses: [[T.click - 0.05, T.click + 0.1]],
            ripples: [T.click],
            panels: [
                ...QUESTIONS.map((html, i) => ({ html, in: T.questions + 0.2 + i * 0.8, out: T.board - 0.3 })), // prettier-ignore
                { html: BOARD, in: T.board, out: T.connect - 0.3 },
            ],
            rings: [],
            badges: [
                CLAUDE(0.2, T.questions - 0.4),
                { ...GENOS(T.connect + 0.3, T.done - 0.2, "Genos connected"), y: 26 },
                // Over the list's empty header: at the bottom it would hide a row.
                OVER_LIST(T.done + 0.2, T.waiting - 0.1),
                GENOS(T.waiting + 0.1, T.go - 0.2),
                CLAUDE(T.go + 0.2, T.why - 0.1),
                CLAUDE(T.why + 0.1, T.note - 0.1, "Claude Code, new session"),
                GENOS(T.note + 0.2, T.tickets - 0.1),
                OVER_LIST(T.tickets + 0.1, T.tickets + 1.5),
            ],
            captions: [
                { at: 0.2, out: T.questions - 0.3, text: "Claude does more and more of *your* *work.*" }, // prettier-ignore
                { at: T.questions + 1.9, out: T.board - 0.3, text: "A week later, *can* *you* *answer* *these?*" }, // prettier-ignore
                { at: T.board + 0.1, out: T.connect - 0.3, text: "You could keep a board up to date.\n*Who* *does?*" }, // prettier-ignore
                { at: T.connect + 0.1, out: T.done - 0.3, text: "Connect Genos once. *Work* *as* *usual.*" }, // prettier-ignore
                { at: T.done + 0.1, out: T.waiting - 0.3, text: "What got done? *It\u2019s* *on* *the* *board.*" }, // prettier-ignore
                { at: T.waiting + 0.1, out: T.why - 0.3, text: "What\u2019s waiting for me?\n*One* *question.* You decide." }, // prettier-ignore
                { at: T.why + 0.1, out: T.tickets - 0.3, text: "Why did we do it that way? *Just* *ask.*" }, // prettier-ignore
                { at: T.tickets + 0.1, text: "You didn\u2019t write *a* *single* *ticket.*" }, // prettier-ignore
            ],
        };
    },
};

export const ORDER = ["story"];

export function film() {
    const length = story.length + END.length;
    const spec = (points) => ({ ...story.film(points), end: { ...END, at: story.length }, length, css }); // prettier-ignore
    return { parts: [{ ...story, id: "story", start: 0, length, film: spec }], length, clicks: story.clicks }; // prettier-ignore
}

/** The question in the Inbox. */
export const POSTER = T.waiting + 3;

/** The silent loop at the top of the home page: the question, the Inbox, the click. */
const L = { inbox: 2.8, click: 6.1, length: 8.4 };
export const loopPart = {
    id: "loop",
    take: "three-questions",
    start: 0,
    length: L.length,
    posterAt: L.inbox + 1.5,
    edit: ({ marks: m }) => ({
        cuts: [
            [0, 0, 0],
            [L.inbox, m.inbox600, 0],
            [L.click - 1, m.choose600, 0],
            [L.click + 0.05, m.saved600, 0],
        ],
        terminal: [[0, ...GONE]],
        app: hold([0, L.inbox, GONE], [L.inbox, L.length + 1, INBOX]),
    }),
    film(points) {
        const at = onStage(points.option600, INBOX, NARROW);
        return {
            length: L.length,
            css: `${css}#panel0 { top: 330px; left: 0; right: 0; text-align: center; font-size: 128px; }`,
            camera: still,
            cursor: [
                [0, ...AWAY],
                [L.click - 1.7, ...AWAY],
                [L.click - 0.3, ...at],
                [L.length, ...at],
            ],
            presses: [[L.click - 0.05, L.click + 0.1]],
            ripples: [L.click],
            panels: [{ html: QUESTIONS[1], in: 0.05, out: L.inbox - 0.3 }],
            badges: [GENOS(L.inbox + 0.1, L.length + 1)],
            captions: [
                {
                    at: 0.1,
                    out: L.inbox - 0.3,
                    text: "Your AI *did* *a* *lot* *today.*",
                },
                { at: L.inbox + 0.05, out: L.click - 0.2, text: "Genos shows you *what* *needs* *you.*" }, // prettier-ignore
                { at: L.click + 0.1, text: "One click to *answer* *it.*" },
            ],
        };
    },
};
