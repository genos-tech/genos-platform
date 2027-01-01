// The edit of "Connect Claude": sign-up, the plugin (with the paste that fails and the way out),
// sign-in, setup, the project made by hand, one job and its first record.
import { END_CARD, storyboard } from "../../terminal/beats.mjs";
import { css } from "../../terminal/look.mjs";
import { onTerminal } from "../../terminal/second.mjs";

const APP = { width: 900, height: 700 };
const term = (to) => ["term", 1.95, to];
const app = (x, y, scale) => ["app", x, y, scale];
const FULL = app(450, 350, 0.82);
/** A page of the app as it stood just after the mark: the picture is taken after its mark. */
const page = (mark, len, view, cap, more) => ({ mark, off: 0.6, len, view, cap, rate: 0, ...more });
/** The terminal as it stood at the mark. */
const still = (mark, len, to, cap, more) => ({ mark, len, view: term(to), cap, rate: 0, ...more });
/** A circle on `text`, which stands in row `row` of the terminal at this moment. */
const on = (row, text) => (take, _app, place) => {
    const lines = Array(take.terminal.rows).fill("");
    lines[row] = text;
    const [x, y, width, height] = onTerminal({ ...take, lines }, text.trim(), place);
    return [{ x: x - 8, y, width: width + 16, height }];
};

export const edit = (take) =>
    storyboard(
        take,
        { app: APP, css, end: { ...END_CARD, credit: `Demo data. ${END_CARD.credit}` } },
        [
            { len: 4.5, view: ["title", "Connect Claude", "Claude Code: from sign-up to the first record."] },

            // The account.
            { mark: "signup", until: "signupFilled", untilOff: 0.6, len: 6, view: FULL, cap: "Make an account.", click: "create" }, // prettier-ignore
            page("inbox", 3.5, FULL, "Confirm your email."),
            page("signin", 3.5, FULL, "Sign in.", { click: "signin" }),
            page("where", 4.5, app(450, 330, 1), "Say where you use Claude.", { click: "inCode" }),

            // The plugin.
            page("connect", 5, app(450, 330, 1.1), "Copy the two plugin commands.", { click: "copyPlugin" }), // prettier-ignore
            page("copied", 1.5, app(450, 330, 1.1), undefined),
            { mark: "paste", until: "pasteEnter", len: 4, view: term(43), cap: "Both lines, pasted at once…" }, // prettier-ignore
            still("refused", 6, 39, "…do not work. This is the way out:"),
            { mark: "one", until: "one", untilOff: 0.8, len: 3.5, view: term(43), cap: "Press Esc. Paste the first line only." }, // prettier-ignore
            still("added", 3.5, 22, "The plugin's source is added."),
            { mark: "two", until: "two", untilOff: 0.8, len: 3.5, view: term(43), cap: "Then paste the second line." }, // prettier-ignore
            still("scope", 5, 43, "Keep “for you” and press Enter."),
            still("installed", 3.5, 25, "The plugin is installed."),

            // The sign-in.
            { mark: "mcp", until: "waiting", untilOff: 0.1, len: 5, view: term(43), cap: "Sign in: /mcp, then Authenticate." }, // prettier-ignore
            page("consentShot", 6, app(450, 420, 1), "Your browser asks. Press Allow.", { click: "allow" }), // prettier-ignore
            page("connected", 4.5, FULL, "The page sees it by itself."),

            // The rules.
            page("copiedSetup", 4, FULL, "Copy the setup command."),
            { mark: "setup", until: "setupSent", untilOff: -0.05, len: 3.5, view: term(43), cap: "Paste it in Claude Code." }, // prettier-ignore
            still("setupAsks1", 5, 43, "Claude asks a few questions."),
            still("setupAsks3", 4.5, 43, "One is where the rules go."),
            still("setupDone", 7, 36, "Read the rules, then say yes. This is yours.", {
                rings: on(36, "  Write this to ~/.claude/rules/genos.md? (yes/no)"),
            }),
            { mark: "reply1", until: "reply1Done", len: 4, view: term(38), cap: "Set up." },

            // The one thing made by hand.
            page("tasks", 5, app(330, 440, 1.15), "By hand: a project for your work.", { click: "newProject" }), // prettier-ignore
            page("dialog", 3, app(450, 350, 1), undefined),
            page("named", 3.5, app(450, 350, 1), undefined, { click: "createProject" }),
            page("project", 3, FULL, "Claude does not make projects. You do."),

            // The job.
            page("jobAgain", 5, app(450, 300, 1.05), "Copy a real job.", { click: "copyJob" }),
            { mark: "fresh", until: "fresh", untilOff: 1.4, len: 3, view: term(13), cap: "A new session, so the rules apply." }, // prettier-ignore
            { mark: "jobPaste", until: "jobSent", untilOff: 0.1, len: 3.5, view: term(43), cap: "Paste the job. No word about Genos." }, // prettier-ignore
            { mark: "jobSent", until: "record", len: 10, view: term(22), cap: "Claude plans it and records it in Genos." }, // prettier-ignore
            { mark: "record", until: "jobDone", len: 3, view: term(38) },
            still("jobDone", 7, 38, "What only you can choose, it asks."),

            // The first record.
            page("wroteTop", 8, app(450, 310, 1), "Your first record.", { click: "open" }),
            page("opened", 8, app(520, 300, 1.05), "Open it: the plan is in Genos."),
            { len: 5.5, view: ["title", "Some things stay yours.", "Read the rules. Make a project. Choose."], cap: "" }, // prettier-ignore
        ]
    );
export const film = (points) => points.film;
