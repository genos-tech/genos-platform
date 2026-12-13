// A teammate's Claude finds it: you decide in your Claude, it is saved in a project you share, and
// a few minutes later Bob's Claude can say why. Two people, two connections, two real sessions.
import path from "node:path";
import { ring, textBox } from "../../film/look.mjs";
import { askToConnect } from "../../lib/connect.mjs";
import { teammate } from "../../lib/mate.mjs";
import { djangoShell } from "../../lib/stack.mjs";
import { ask } from "../../terminal/claude.mjs";
import { onStage } from "../../terminal/cut.mjs";
import { APP, AWAY, alone, css, left, off, placed, still } from "../../terminal/look.mjs";
import { decisionNote, indexTeam, join, newSession, onTerminal } from "../../terminal/second.mjs";
import { newProject, openWorkspace } from "../../terminal/shoot.mjs";

const ROWS = 40;
const T = { note: 2.6, later: 5, bob: 6.4, answer: 8, end: 10.8 };
const NOTE = placed(APP, [600, 62], [890, 0], 1.06);
const WHY = "one price is easy";

/** Bob's own connection: he signs in, reads Genos's approval page and presses Allow. */
async function connectBob(ctx) {
    const cam = {
        page: ctx.page,
        web: ctx.cfg.web,
        stage: (file) => djangoShell(ctx.cfg, path.join(import.meta.dirname, file)),
    };
    const page = await teammate(cam, ctx.cfg, "Bob");
    const app = await askToConnect(ctx.cfg.api, ctx.cfg.base + 9);
    await page.goto(app.address);
    await page.getByRole("button", { name: "Allow", exact: true }).click();
    await page.getByRole("dialog").locator('input[type="password"]').fill("local-film-only");
    await page.getByRole("button", { name: "Continue" }).click();
    const token = await app.connected;
    await page.context().close();
    return token;
}

export default {
    length: 12.6,
    posterAt: 9.6,
    app: APP,
    folder: "shop",
    terminal: { rows: ROWS },

    async prepare(ctx) {
        const project = newProject(ctx, "Billing launch", "BL");
        ctx.bob = await connectBob(ctx);
        // The project is shared with Bob.
        ctx.django(`from django.core.cache import cache
from origin.models.common.team_models import TeamMaster, TeamMembers
from origin.models.project.prj_models import ProjectMembers
team = TeamMaster.objects.get(owner_id=USER)
bob = TeamMembers.objects.get(team=team, attendee__username__startswith="Bob").attendee
ProjectMembers.objects.create(team=team, project_id=${project}, attendee=bob)
cache.clear()`);
    },

    async perform(ctx, claude) {
        await ask(
            claude,
            "ask",
            "Billing starts with one price, $9, because one price is easy to explain. Save the decision.",
        );
        await openWorkspace(ctx, decisionNote(ctx));
        await ctx.page.mouse.move(5, 740);
        await ctx.page.waitForTimeout(2500);
        ctx.app.points.why = await textBox(ctx.page, WHY);
        claude.mark("note");
        await ctx.app.shot();

        indexTeam(ctx);
        const bob = await newSession(ctx, claude, ctx.bob);
        await ask(bob, "again", "Why is our price $9?");
        join(claude, bob);
    },

    edit(take) {
        const m = take.marks;
        const screen = take.lines.slice(-ROWS);
        const first = screen.findLastIndex((line) => /^●/.test(line));
        if (first < 0) throw new Error("Bob's Claude gave no answer");
        const answer = alone(ROWS, Math.min(first + 12, ROWS - 2));
        const said = screen.map((line, i) => (i < first ? "" : line)); // not his question
        take.app.points.answer = onTerminal({ ...take, lines: said }, WHY, answer);
        return {
            cuts: [
                [0, m.ask, 2.1],
                [T.note, m.note - 0.05, 1],
                [T.later + 0.6, m.again - 0.05, 0],
                [T.bob, m.again, 1.1],
                [T.answer, m.againDone, 1],
            ],
            terminal: [
                [T.note, ...alone(ROWS)],
                [T.note + 0.5, ...left(ROWS)],
                [T.later - 0.1, ...left(ROWS)],
                [T.later + 0.4, ...off(left(ROWS), -420)],
                [T.later + 0.6, ...off(alone(ROWS), 2000)],
                [T.bob - 0.4, ...off(alone(ROWS), 2000)],
                [T.bob, ...alone(ROWS)],
                [T.answer - 0.02, ...alone(ROWS)],
                [T.answer, ...answer],
            ],
            app: [
                [T.note, ...off(NOTE, 2100)],
                [T.note + 0.5, ...NOTE],
                [T.later - 0.1, ...NOTE],
                [T.later + 0.4, ...off(NOTE, 2100)],
            ],
        };
    },

    film({ why, answer }) {
        const box = why && [...onStage(why, NOTE, APP), why[2] * NOTE[2], why[3] * NOTE[2]];
        return {
            // Who speaks: a round badge before the words. Between the two, a clock.
            css: `${css}
#cap0::before, #cap3::before, #cap4::before {
    display: inline-block; width: 92px; height: 92px; margin-right: 28px; border-radius: 50%;
    font-size: 54px; line-height: 92px; letter-spacing: 0; color: #fff; vertical-align: 8px;
}
#cap0::before { content: "S"; background: #7c3aed; }
#cap3::before, #cap4::before { content: "B"; background: #0f766e; }
#cap2 { top: 560px; }
#cap2::before {
    content: ""; position: absolute; left: 50%; top: -270px; width: 220px; height: 220px;
    margin-left: -110px; border: 14px solid #7c3aed; border-radius: 50%;
    background:
        linear-gradient(#1c1330, #1c1330) 50% 34px / 12px 68px no-repeat,
        linear-gradient(#1c1330, #1c1330) 119px 90px / 50px 12px no-repeat, #fff;
}
#ring1 { border-color: #a78bfa; box-shadow: 0 0 0 4px rgba(167, 139, 250, 0.3); }`,
            camera: still,
            cursor: [[0, ...AWAY]],
            rings:
                box && answer
                    ? [
                          ring(box, T.note + 1, T.later - 0.3),
                          ring(answer, T.answer + 0.6, T.end + 1, 5),
                      ]
                    : [],
            captions: [
                { at: 0.2, out: T.note, text: "You *decide.*" },
                { at: T.note + 0.3, out: T.later - 0.2, text: "It is saved in *Genos.*" },
                { at: T.later + 0.3, out: T.bob - 0.45, text: "A few minutes *later.*" },
                { at: T.bob, out: T.answer - 0.15, text: "*Bob* asks Claude." },
                { at: T.answer + 0.15, text: "It can say *why.*" },
            ],
            end: { at: T.end, line: "Less asking around." },
        };
    },
};
