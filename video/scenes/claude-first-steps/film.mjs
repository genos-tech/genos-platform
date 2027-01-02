// The edit of "Connect Claude": sign-up, the two plugin commands, sign-in, setup, one job and its
// first record.
import { END_CARD, storyboard } from "../../terminal/beats.mjs";
import { css } from "../../terminal/look.mjs";
import { onTerminal } from "../../terminal/second.mjs";

const APP = { width: 900, height: 700 };
const term = (to) => ["term", 1.95, to];
const app = (x, y, scale) => ["app", x, y, scale];
const FULL = app(450, 350, 0.82);
/** A page of the app as it stood at the mark: the picture is taken right after its mark. */
const page = (mark, len, view, cap, more) => ({ mark, off: 0.15, len, view, cap, rate: 0, ...more });
/** The terminal as it stood at the mark. */
const still = (mark, len, to, cap, more) => ({ mark, len, view: term(to), cap, rate: 0, ...more });
/** The row of a screen that the take kept (`take.data`) and that matches `what`. */
const rowOf = (screen, what) => {
    const row = screen.split("\n").findLastIndex((line) => what.test(line));
    if (row < 0) throw new Error(`No row of the take matches ${what}`);
    return row;
};
/** A circle on the words of `screen` that match `what`. */
const on = (screen, what) => (take, _app, place) => {
    const row = rowOf(screen, what);
    const line = screen.split("\n")[row];
    const text = what.exec(line)[0];
    const lines = Array(take.terminal.rows).fill("");
    lines[row] = line;
    const [x, y, width, height] = onTerminal({ ...take, lines }, text, place);
    return [{ x: x - 8, y, width: width + 16, height }];
};

/**
 * Setup's questions and the yes. Claude Code asks them either in its own picker (marks
 * `setupAsks<n>`) or as plain text that is answered by typing (marks `ask<n>`, `reply<n>`).
 */
function setupBeats(take, yes, ask) {
    const typed = Object.keys(take.marks).filter((name) => /^reply\d+$/.test(name)).length;
    const read = (mark, to) =>
        still(mark, 7.5, to, "Read the rules, then say yes. This is yours.", {
            rings: on(yes, ask),
        });
    /** The typing of answer `n`, then Claude at work on it. */
    const answer = (n, len, cap) => ({ mark: `ask${n}`, until: `reply${n}`, len, view: term(43), cap }); // prettier-ignore
    const written = (n) => [
        { mark: `reply${n}`, until: `reply${n}Done`, len: 3.5, view: term(38), cap: "Claude writes them." }, // prettier-ignore
        still(`reply${n}Done`, 3.5, 38, "Set up."),
    ];
    const row = rowOf(yes, ask) + 2;
    if (take.marks.setupAsks1 !== undefined)
        return [
            still("setupAsks1", 4.5, 43, "Claude asks a few questions."),
            still("setupAsks3", 4.5, 43, "One is where the rules go."),
            read("setupDone", row),
            ...written(typed),
        ];
    // The last answer is the yes; the two before it are the agents and the place for the rules.
    return [
        // Smaller than the rest: the question and its whole list are read together.
        still("setupDone", 4.5, 37, "Claude asks a few questions.", { view: ["term", 1.7, 37] }),
        answer(1, 2.5, "You answer in a few words."),
        still(`reply${typed - 2}Done`, 4.5, 38, "One is where the rules go."),
        answer(typed - 1, 2, undefined),
        read(`reply${typed - 1}Done`, row),
        answer(typed, 2, undefined),
        ...written(typed),
    ];
}

export const edit = (take) => {
    const { yes, job } = take.data;
    const ASK = /Yes or no\.?|\(yes\s*\/\s*no\)|Write (this|it)[^?]*\?/i;
    return storyboard(
        take,
        { app: APP, css, end: { ...END_CARD, credit: `Demo data. ${END_CARD.credit}` } },
        [
            { len: 4, view: ["title", "Connect Claude", "Claude Code: from sign-up to the first record."] },

            // The account.
            { mark: "signup", until: "signupFilled", untilOff: 0.15, len: 5.5, view: FULL, cap: "Make an account.", click: "create" }, // prettier-ignore
            page("inbox", 3, FULL, "Confirm your email."),
            page("signin", 3, FULL, "Sign in.", { click: "signin" }),
            page("where", 5, app(450, 330, 1), "Say where you use Claude.", { click: "inCode" }),

            // The plugin: one command per button.
            page("copyOne", 4, app(450, 330, 1.1), "Copy the first command.", { click: "copyOne" }),
            page("copyOneDone", 1.2, app(450, 330, 1.1), undefined),
            { mark: "one", until: "oneSent", untilOff: -0.1, len: 3, view: term(43), cap: "Paste it in Claude Code. Press Enter." }, // prettier-ignore
            still("added", 3, 22, "The plugin's source is added."),
            page("copyTwo", 3.5, app(450, 360, 1.1), "Copy the second command.", { click: "copyTwo" }), // prettier-ignore
            { mark: "two", until: "twoSent", untilOff: -0.1, len: 2.5, view: term(43), cap: "Paste it. Press Enter." }, // prettier-ignore
            still("scope", 5, 43, "Keep “for you” and press Enter."),
            still("installed", 3, 25, "The plugin is installed."),

            // The sign-in.
            { mark: "mcp", until: "waiting", untilOff: 0.1, len: 4.5, view: term(43), cap: "Sign in: /mcp, then Authenticate." }, // prettier-ignore
            page("consentShot", 6, app(450, 420, 1), "Your browser asks. Press Allow.", { click: "allow" }), // prettier-ignore
            page("connected", 4.5, app(450, 470, 1.3), "The page sees it by itself."),

            // The rules.
            page("copiedSetup", 3, app(450, 470, 1.3), "Copy the setup command."),
            { mark: "setup", until: "setupSent", untilOff: -0.05, len: 3, view: term(43), cap: "Paste it in Claude Code." }, // prettier-ignore
            ...setupBeats(take, yes, ASK),

            // The job.
            page("jobShot", 5, app(450, 300, 1.05), "Copy a real job.", { click: "copyJob" }),
            { mark: "fresh", until: "fresh", untilOff: 1.4, len: 3, view: term(13), cap: "A new session, so the rules apply." }, // prettier-ignore
            { mark: "jobPaste", until: "jobSent", untilOff: -0.1, len: 3.5, view: term(43), cap: "Paste the job. No word about Genos." }, // prettier-ignore
            { mark: "jobSent", until: "record", len: 9, view: term(20), cap: "Claude plans it and writes it down." }, // prettier-ignore
            { mark: "record", until: "jobDone", len: 2.5, view: term(18) },
            still("jobDone", 7, rowOf(job, /saved/i) + 13, "No project yet, so it keeps a note."),
            still("jobDone", 6, 38, "What is yours to choose, it asks."),

            // The first record.
            page("wroteTop", 8, app(450, 310, 1), "Your first record.", { click: "open" }),
            page("opened", 8, app(520, 300, 1.05), "Open it: the whole plan, in Genos."),
            { len: 5.5, view: ["title", "Some things stay yours.", "Read the rules. Choose. Make a project for tasks."], cap: "" }, // prettier-ignore
        ]
    );
};
export const film = (points) => points.film;
