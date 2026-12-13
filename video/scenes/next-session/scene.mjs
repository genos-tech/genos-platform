// The next session reads it: a decision is said once in Claude Code and lands in Genos; a new
// session, which knows nothing of the first, answers from it. Two real sessions.
import { ring, textBox } from "../../film/look.mjs";
import { ask } from "../../terminal/claude.mjs";
import { APP, AWAY, alone, css, left, off, placed, still } from "../../terminal/look.mjs";
import { decisionNote, indexTeam, join, newSession, onTerminal } from "../../terminal/second.mjs";
import { onStage } from "../../terminal/cut.mjs";
import { newProject, openWorkspace } from "../../terminal/shoot.mjs";

const ROWS = 40;
const T = { note: 2.6, fresh: 5.2, answer: 7.2, end: 10 };
// The note itself, without the bars around it, fills the right half.
const NOTE = placed(APP, [600, 62], [890, 0], 1.06);
const DAY = "January 15";

export default {
    length: 11.8,
    posterAt: 8.6,
    app: APP,
    folder: "shop",
    terminal: { rows: ROWS },

    prepare(ctx) {
        newProject(ctx, "Billing launch", "BL");
    },

    async perform(ctx, claude) {
        await ask(
            claude,
            "ask",
            "We launch billing on January 15, when support is back from the holidays. Save the decision.",
        );
        await openWorkspace(ctx, decisionNote(ctx));
        await ctx.page.mouse.move(5, 740);
        await ctx.page.waitForTimeout(2500);
        ctx.app.points.day = await textBox(ctx.page, DAY);
        claude.mark("note");
        await ctx.app.shot();

        indexTeam(ctx);
        const second = await newSession(ctx, claude);
        await ask(second, "again", "When do we launch billing, and why?");
        join(claude, second);
    },

    edit(take) {
        const m = take.marks;
        // The question and the first lines of the answer.
        const screen = take.lines.slice(-ROWS);
        const first = screen.findIndex((line) => /^●/.test(line) && line.includes(DAY));
        if (first < 0) throw new Error("The answer does not begin with the day");
        const answer = alone(ROWS, Math.min(first + 12, ROWS - 2));
        take.app.points.answer = onTerminal({ ...take, lines: screen }, DAY, answer);
        return {
            cuts: [
                [0, m.ask, 2.1],
                [T.note, m.note - 0.05, 1],
                [T.fresh, m.again, 1.1],
                [T.answer, m.againDone, 1],
            ],
            terminal: [
                [T.note, ...alone(ROWS)],
                [T.note + 0.5, ...left(ROWS)],
                [T.fresh - 0.5, ...left(ROWS)],
                [T.fresh, ...alone(ROWS)],
                [T.answer - 0.02, ...alone(ROWS)],
                [T.answer, ...answer],
            ],
            app: [
                [T.note, ...off(NOTE, 2100)],
                [T.note + 0.5, ...NOTE],
                [T.fresh - 0.5, ...NOTE],
                [T.fresh, ...off(NOTE, 2100)],
            ],
        };
    },

    film({ day, answer }) {
        const box = day && [...onStage(day, NOTE, APP), day[2] * NOTE[2], day[3] * NOTE[2]];
        return {
            // The second ring stands on the dark terminal.
            css: `${css}#ring1 { border-color: #a78bfa; box-shadow: 0 0 0 4px rgba(167, 139, 250, 0.3); }`,
            camera: still,
            cursor: [[0, ...AWAY]],
            rings:
                box && answer
                    ? [
                          ring(box, T.note + 1, T.fresh - 0.6),
                          ring(answer, T.answer + 0.6, T.end + 1, 3),
                      ]
                    : [],
            captions: [
                { at: 0.2, out: T.note, text: "Say it *once.*" },
                { at: T.note + 0.3, out: T.fresh - 0.4, text: "It is saved in *Genos.*" },
                { at: T.fresh + 0.05, out: T.answer - 0.15, text: "A *new* *session.*" },
                { at: T.answer + 0.15, text: "It reads what was *saved.*" },
            ],
            end: { at: T.end, line: "Less to explain again." },
        };
    },
};
