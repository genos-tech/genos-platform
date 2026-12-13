// Claude writes the record: one plain line in Claude Code, and the milestone with its tasks
// arrives in Genos; a task's Activity carries Claude's mark. A real session.
import { ask } from "../../terminal/claude.mjs";
import { AWAY, WIDE, alone, beside, css, left, off, placed, still } from "../../terminal/look.mjs";
import { newProject, openWorkspace } from "../../terminal/shoot.mjs";
import { onStage } from "../../terminal/cut.mjs";

const ROWS = 40;
const T = { split: 2.4, land: 4.4, open: 5.4, task: 7.2, end: 10 };
const LIST = beside(WIDE, 262, 0.84);
// Where Claude's mark stands in the last shot, in film set px.
const MARK = [690, 440];

export default {
    length: 11.8,
    posterAt: 6.6,
    app: WIDE,
    folder: "shop",
    terminal: { rows: ROWS },

    async prepare(ctx) {
        ctx.project = newProject(ctx, "Billing launch", "BL");
        await openWorkspace(ctx, `/workspace/tasks/project/${ctx.project}`);
    },

    async perform(ctx, claude) {
        const { page, app } = ctx;
        app.roll();
        // The list is open in Genos all the time: the plan arrives by itself.
        const arrives = (async () => {
            const id = page.getByText("BL-1", { exact: true }).first();
            await id.waitFor({ timeout: 400_000 });
            claude.mark("landed");
            await page.waitForTimeout(1500);
            const [x, y] = await app.point("id", id);
            const graph = page.getByRole("button", { name: /^Open task graph$/ }).first();
            const r = await graph.boundingBox();
            app.points.expand = [r.x + r.width + 34, y];
            await page.mouse.click(...app.points.expand);
            claude.mark("opened");
            await page.mouse.move(x, 740);
            await page.waitForTimeout(1500);
        })();
        await Promise.all([
            ask(claude, "ask", "Plan the billing launch. We go live on January 15."),
            arrives,
        ]);
        // One of its tasks: who wrote it.
        await page.getByText("BL-2", { exact: true }).first().click();
        await page.waitForTimeout(5000);
        const tab = page.getByRole("tab", { name: "Activity" }).last();
        await tab.click();
        await page.waitForTimeout(1500);
        const box = await tab.boundingBox();
        await page.mouse.move(box.x - 100, box.y + 60);
        await page.mouse.wheel(0, 3000);
        await page.mouse.move(5, 700);
        await page.waitForTimeout(1500);
        const mark = page.locator('[aria-label*="Claude"]').filter({ visible: true }).last();
        await app.point("mark", mark);
        claude.mark("task");
        await page.waitForTimeout(600);
    },

    edit({ marks: m, app: { points } }) {
        const close = placed(WIDE, points.mark, MARK, 1.8);
        return {
            front: "terminal",
            cuts: [
                [0, m.ask, 1.35],
                [T.split, m.askSent + 1, 1],
                [T.land - 0.8, m.landed - 0.8, 1],
                [T.open, m.opened, 1],
                [T.task, m.task, 1],
            ],
            terminal: [
                [T.split, ...alone(ROWS)],
                [T.split + 0.6, ...left(ROWS)],
                [T.task - 0.2, ...left(ROWS)],
                [T.task + 0.4, ...off(left(ROWS), -420)],
            ],
            app: [
                [T.split, ...off(LIST)],
                [T.split + 0.6, ...LIST],
                [T.task - 0.2, ...LIST],
                [T.task + 0.6, ...close],
            ],
        };
    },

    film({ expand, mark }) {
        const at = expand ? onStage(expand, LIST, WIDE) : AWAY;
        const [x, y] = MARK;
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
            ripples: [T.open],
            rings: mark ? [{ x: x - 23, y: y - 23, width: 46, height: 46, in: T.task + 0.9, out: T.end + 1 }] : [], // prettier-ignore
            captions: [
                { at: 0.2, out: T.split + 0.4, text: "Work as *usual.*" },
                { at: T.split + 0.7, out: T.task - 0.1, text: "Claude writes the *record.*" },
                { at: T.task + 0.2, text: "Open Genos to *see* *it.*" },
            ],
            end: { at: T.end, line: "You work. The record is there." },
        };
    },
};
