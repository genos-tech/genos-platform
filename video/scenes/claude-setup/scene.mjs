// What /genos:setup does: the rules are shown in full, and written only after a yes. A real
// session, for one project: the personal memory of the person who films is never opened.
import fs from "node:fs";
import { ask } from "../../terminal/claude.mjs";
import { APP, AWAY, alone, css, lineOf, off, right, still } from "../../terminal/look.mjs";

const ROWS = 96;
const T = { rules: 2.5, question: 6.3, yes: 7.5, written: 8.5, end: 10.4 };

export default {
    length: 12,
    posterAt: 6.9,
    app: APP,
    terminal: { rows: ROWS },
    claude: {
        // The plugin's own switch: no reminder to comment on a task, there is no task here.
        env: { GENOS_HOOKS: "off" },
        args: [
            "--disallowedTools", "Read(~/.claude/**)", "Edit(~/.claude/**)", "Write(~/.claude/**)",
        ], // prettier-ignore
    },

    async perform(ctx, claude) {
        await ask(claude, "ask", "/genos:setup in this project only", { ms: 60 });
        const shown = claude.screen().split("\n");
        await ask(claude, "yes", "yes", { ms: 140 });
        ctx.data = { shown, files: fs.readdirSync(ctx.set.project, { recursive: true }) };
    },

    edit(take) {
        const m = take.marks;
        const last = alone(ROWS); // the line being typed
        const yes = lineOf(take, /^❯ yes/);
        return {
            cuts: [
                [0, m.ask, 1.15],
                [T.rules, m.askDone - 0.05, 0],
                [T.yes, m.yes, 1],
                [T.written, m.yesDone, 1],
            ],
            terminal: [
                [T.rules - 0.02, ...last],
                [T.rules, ...alone(ROWS, 18)],
                [T.rules + 0.5, ...alone(ROWS, 18)],
                [T.question, ...last],
                [T.written - 0.02, ...last],
                [T.written, ...alone(ROWS, yes + 16)],
            ],
            app: [[0, ...off(right())]],
        };
    },

    film() {
        return {
            css,
            camera: still,
            cursor: [[0, ...AWAY]],
            captions: [
                { at: 0.2, out: T.rules - 0.1, text: "1. Run *setup*" },
                { at: T.rules + 0.1, out: T.yes - 0.25, text: "2. Read the *rules*" },
                { at: T.yes, text: "3. Say *yes*" },
            ],
            end: { at: T.end, line: "" },
        };
    },
};
