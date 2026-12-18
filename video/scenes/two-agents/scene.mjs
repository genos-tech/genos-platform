// Two agents, one record: two different Claude Code sessions each write a note on the same demo
// task. In Genos the task row shows two small marks, a hover names the two sessions, and the
// task's comments hold both notes in one thread. Two real sessions, filmed on the local stack.
// Nothing is locked and the status is not touched: the chip is a hint (MIP-3284).
import { ask } from "../../terminal/claude.mjs";
import { onStage } from "../../terminal/cut.mjs";
import { AWAY, WIDE, alone, css, off, placed, still } from "../../terminal/look.mjs";
import { join, newSession, otherConnection } from "../../terminal/second.mjs";
import { openWorkspace } from "../../terminal/shoot.mjs";
import { ring } from "../../film/look.mjs";

const ROWS = 22;
// The terminal alone, a little smaller so that the whole answer is in view.
const TERM = alone(ROWS, ROWS, 1.6);
const SESSION = {
    model: "sonnet",
    env: { GENOS_HOOKS: "off", CLAUDE_CODE_ENABLE_PROMPT_SUGGESTION: "false" },
};
const T = { second: 3.6, row: 7.0, tip: 8.9, task: 11.0, end: 14.0 };
const NOTE_ONE = "Added a subject line and an opening.";
const NOTE_TWO = "Checked the tone and fixed two typos.";
// The app fills the stage; its row is zoomed to the chip, its comments to the thread.
// The open task fills the right half.
const PANEL = placed(WIDE, [688, 20], [640, 14], 1.08);
const ROW = (point, scale = 1.2) => placed(WIDE, point, [1000, 286], scale);

export default {
    length: 14.4,
    posterAt: 9.6,
    app: WIDE,
    folder: "launch-site",
    terminal: { rows: ROWS },
    // Sonnet is enough to write one comment, and costs less than Opus.
    // The plugin's own switch: no reminder to comment on a task (it would sit over the notes).
    claude: SESSION,

    prepare(ctx) {
        const printed = ctx.django(`from django.core.cache import cache
from origin.models.task.task_models import TaskMaster
task = TaskMaster.objects.get(assignee_id=USER, project__project_name="Launch plan", title="Draft the announcement")
TaskMaster.objects.filter(pk=task.pk).update(title="Write the launch email", status="Open", due_date=None)
cache.clear()
print("TASK", task.project_id, task.task_id, task.project.code + "-" + str(task.project_task_number))`);
        const [, project, id, display] = /TASK (\d+) (\d+) (\S+)/.exec(printed);
        ctx.task = { project, id, display };
    },

    async perform(ctx, claude) {
        const { page, app, task } = ctx;
        // A second connection first, so that a failure costs no AI call.
        const token = await otherConnection(ctx, claude);
        await ask(claude, "ask", `On ${task.display} add this comment: ${NOTE_ONE}`);
        const second = await newSession(ctx, claude, token, SESSION);
        await ask(second, "again", `On ${task.display} add this comment: ${NOTE_TWO}`);
        join(claude, second);

        // The list is read when the page opens: the chip is there from the sessions' writes.
        await openWorkspace(ctx, `/workspace/tasks/project/${task.project}`);
        app.roll();
        // The task is a child of "Launch readiness": open that row.
        const id = page.getByText("LP-1", { exact: true }).first();
        await id.waitFor();
        const at = await id.boundingBox();
        await page.mouse.click(at.x - 46, at.y + at.height / 2);
        const chip = page.locator("[data-agent-presence]").first();
        await chip.waitFor({ timeout: 30_000 });
        if ((await chip.getAttribute("data-agent-presence")) !== "2")
            throw new Error("The chip does not show two sessions");
        await page.mouse.move(640, 780);
        await page.waitForTimeout(1500);
        claude.mark("row");
        app.points.chip = await chip.boundingBox().then((b) => [b.x, b.y, b.width, b.height]);
        await page.waitForTimeout(600);
        await page.mouse.move(app.points.chip[0] + app.points.chip[2] / 2, app.points.chip[1] + app.points.chip[3] / 2); // prettier-ignore
        await page.waitForTimeout(1200);
        claude.mark("tip");
        await page.waitForTimeout(1800);
        // The id opens the task (the title would edit it in place).
        await page.getByText(task.display, { exact: true }).first().click();
        const comments = page.getByRole("tab", { name: /^Comments/ }).first();
        await comments.waitFor({ timeout: 20_000 });
        await page.waitForTimeout(1500);
        await comments.evaluate((el) => {
            el.scrollIntoView({ block: "start" });
            let box = el.parentElement;
            while (box && box.scrollHeight <= box.clientHeight + 4) box = box.parentElement;
            if (box) box.scrollTop = box.scrollHeight;
        });
        await page.mouse.move(640, 780);
        await page.waitForTimeout(1800);
        claude.mark("task");
        await page.waitForTimeout(1500);
        claude.mark("end");
    },

    edit(take) {
        const m = take.marks;
        const { chip } = take.app.points;
        const at = ROW([chip[0] + chip[2] / 2, chip[1] + chip[3] / 2]);
        return {
            front: "terminal",
            cuts: [
                [0, m.ask, 1.7],
                [2.1, m.askDone - 1.5, 1],
                [T.second, m.again, 1.7],
                [T.second + 2.0, m.againDone - 1.5, 1],
                [T.row, m.row - 0.3, 1],
                [T.tip, m.tip, 1],
                [T.task - 0.4, m.task - 1.4, 1],
            ],
            terminal: [
                [0, ...TERM],
                [T.row - 0.5, ...TERM],
                [T.row, ...off(TERM, -1900)],
            ],
            app: [
                [0, ...off(at)],
                [T.row - 0.5, ...off(at)],
                [T.row, ...at],
                [T.task - 0.4, ...at],
                [T.task, ...PANEL],
            ],
        };
    },

    film({ chip }) {
        const place = chip && ROW([chip[0] + chip[2] / 2, chip[1] + chip[3] / 2]);
        const box = chip && [...onStage(chip, place, WIDE), chip[2] * place[2], chip[3] * place[2]];
        return {
            css,
            camera: still,
            cursor: [[0, ...AWAY]],
            rings: box ? [ring(box, T.row + 0.4, T.task - 1.0, 8)] : [],
            captions: [
                { at: 0.2, out: T.second - 0.3, text: "One agent *writes.*" },
                { at: T.second + 0.2, out: T.row - 0.3, text: "Another *session.*" },
                {
                    at: T.row + 0.2,
                    out: T.task - 0.3,
                    text: "Two marks on the *task.*",
                },
                { at: T.task + 0.2, text: "One *record.*" },
            ],
            end: { at: T.end, line: "Two agents. One record." },
        };
    },
};
