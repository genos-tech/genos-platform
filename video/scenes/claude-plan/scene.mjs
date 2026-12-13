// Plan a project, side by side: one sentence in Claude Code, and the milestone with its tasks
// appears in Genos; then its Line map. A real session: the plan is different in every take.
import { onStage } from "../../terminal/cut.mjs";
import { ask } from "../../terminal/claude.mjs";
import {
    AWAY,
    WIDE,
    alone,
    beside,
    css,
    left,
    off,
    placed,
    right,
    still,
} from "../../terminal/look.mjs";
import { newProject, openWorkspace } from "../../terminal/shoot.mjs";

const ROWS = 40;
const T = { split: 2.3, pick: 3.9, land: 5.3, open: 6.1, map: 7.6, end: 10.4 };
const LIST = beside(WIDE, 262, 0.84);
const MAP = right(0.72, 640, WIDE);
const CLOSE = placed(WIDE, [640, 36], [640, 8], 1.06);

export default {
    length: 12,
    posterAt: 7.1,
    app: WIDE,
    terminal: { rows: ROWS },

    async prepare(ctx) {
        ctx.project = newProject(ctx, "Newsletter", "NL");
        await openWorkspace(ctx, `/workspace/tasks/project/${ctx.project}`);
    },

    async perform(ctx, claude) {
        const { page, app } = ctx;
        app.roll();
        // The list is open in Genos all the time: the milestone arrives by itself.
        const arrives = (async () => {
            const id = page.getByText("NL-1", { exact: true }).first();
            await id.waitFor({ timeout: 400_000 });
            claude.mark("landed");
            await page.waitForTimeout(1500);
            const [x, y] = await app.point("id", id);
            const r = await page.getByRole("button", { name: /^Open task graph$/ }).first().boundingBox(); // prettier-ignore
            app.points.expand = [r.x + r.width + 34, y];
            await page.mouse.click(...app.points.expand);
            claude.mark("opened");
            await page.mouse.move(x, 740);
            await page.waitForTimeout(1500);
            claude.mark("listed");
        })();
        await Promise.all([
            ask(claude, "ask", "/genos:plan-project Launch the newsletter"),
            arrives,
        ]);
        await app.stop();
        await page.getByRole("button", { name: /^Open task graph$/ }).first().click(); // prettier-ignore
        const graph = page.getByRole("dialog").filter({ visible: true }).last();
        await graph.getByText("Line map", { exact: true }).first().click();
        await page.mouse.move(5, 5);
        await page.waitForTimeout(3000);
        claude.mark("map");
        await app.shot();
    },

    edit({ marks: m }) {
        return {
            front: "terminal",
            cuts: [
                [0, m.ask, 1.35],
                [T.split, m.askAsks1, 1],
                [T.pick, m.askPicks1, 1],
                [T.land - 0.7, m.landed - 0.7, 1],
                [T.open, m.opened, 1],
                [T.map - 0.1, m.map + 0.5, 1],
            ],
            terminal: [
                [T.split, ...alone(ROWS)],
                [T.split + 0.6, ...left(ROWS)],
                [T.map, ...left(ROWS)],
                [T.map + 0.5, ...off(left(ROWS), -420)],
            ],
            app: [
                [T.split, ...off(LIST)],
                [T.split + 0.6, ...LIST],
                [T.map, ...LIST],
                [T.map + 0.5, ...MAP],
                [T.map + 1, ...MAP],
                [T.map + 1.7, ...CLOSE],
            ],
        };
    },

    film({ expand }) {
        const at = expand ? onStage(expand, LIST, WIDE) : AWAY;
        return {
            css,
            camera: still,
            cursor: [
                [0, ...AWAY],
                [T.land + 0.1, ...AWAY],
                [T.open - 0.1, ...at],
                [T.open + 0.3, ...at],
                [T.open + 1, ...AWAY],
            ],
            presses: [[T.open - 0.08, T.open + 0.08]],
            ripples: [T.open],
            captions: [
                { at: 0.2, out: T.split + 0.4, text: "Say the *goal.*" },
                { at: T.split + 0.7, out: T.map - 0.1, text: "The plan lands in *Genos.*" },
                { at: T.map + 0.15, text: "See the *order.*" },
            ],
            end: { at: T.end, line: "A plan, without the typing." },
        };
    },
};
