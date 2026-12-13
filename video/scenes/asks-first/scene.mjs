// Genos AI asks first: a request in plain words, the card with the new date, and only after
// "Approve" the task moves. A real answer, so a take is billed (a few calls).
// Times are seconds on the film, places are page px of the window.
import { captionBand, inside, ring } from "../../film/look.mjs";

const T = { type: [0.5, 2.1], enter: 2.35, card: 3.1, approve: 5.2, task: 6.5, end: 8.6 };
const QUESTION = "Move “Draft the announcement” to Friday";

export default {
    ai: true,
    length: 10.4,
    today: new Date().toISOString(),
    posterAt: 4.4,

    async record(cam) {
        const { page } = cam;
        const staged = cam.stage("stage.py");
        const [, project, task] = /TASK (\d+) (\d+)/.exec(staged) ?? [];
        if (!task) throw new Error(`stage.py failed:\n${staged}`);
        await page.goto(`${cam.web}/workspace/genos`);
        await page.waitForTimeout(5000);
        const ask = page.getByPlaceholder(/press Enter to ask/);
        await ask.click();
        await page.mouse.move(800, 620);
        const field = await cam.centre(ask);
        await page.waitForTimeout(800);
        await cam.hold(0);
        await cam.type(QUESTION, T.type);
        await page.keyboard.press("Enter");

        const approve = page.getByRole("button", { name: "Approve", exact: true });
        await approve.waitFor({ timeout: 120_000 });
        await page.waitForTimeout(1200);
        const due = await page
            .getByText(/^Due: /)
            .last()
            .boundingBox();
        const button = await cam.centre(approve);
        await cam.hold(T.card, { fade: 0.35 });
        await approve.click();
        await approve.waitFor({ state: "detached", timeout: 120_000 });
        // The answer after the yes has come when the box can be used again.
        await page.getByPlaceholder(/Ask a follow-up/).waitFor({ timeout: 120_000 });
        await page.mouse.move(800, 600);
        await page.waitForTimeout(1200);
        await cam.hold(T.approve + 0.15, { fade: 0.3 });

        await page.goto(`${cam.web}/workspace/tasks/project/${project}/task/${task}`);
        await page.waitForTimeout(6000);
        await page.mouse.move(400, 600);
        const date = page.locator('input[type="date"]').last();
        await date.scrollIntoViewIfNeeded();
        await page.waitForTimeout(600);
        const r = await date.boundingBox();
        await cam.hold(T.task, { fade: 0.35 });
        return {
            field,
            due: [due.x, due.y, due.width, due.height],
            button,
            date: [r.x, r.y, r.width, r.height],
        };
    },

    film({ field, due, button, date }) {
        return {
            css: captionBand,
            camera: inside([
                [0, 800, field[1] + 60, 1.35],
                [0.5, 800, field[1] + 60, 1.4],
                [2.4, 720, field[1] + 50, 1.75],
                [T.card, 720, field[1] + 50, 1.75],
                [T.card + 0.01, 700, due[1] + 45, 1.9],
                [T.card + 0.8, 660, due[1] + 45, 2.3],
                [T.approve + 0.9, 660, due[1] + 45, 2.4],
                [T.task, 660, due[1] + 45, 2.4],
                [T.task + 0.01, 978, date[1], 1.9],
                [T.end + 0.8, 978, date[1] + 10, 2.2],
            ]),
            cursor: [
                [0, 800, field[1] + 90],
                [3.4, 800, field[1] + 90],
                [T.approve - 0.2, ...button],
                [T.approve + 0.5, ...button],
                [T.task - 0.1, button[0] + 60, button[1] + 60],
                [T.task, date[0] + 60, date[1] + 70],
            ],
            presses: [[T.approve - 0.05, T.approve + 0.1]],
            ripples: [T.approve],
            rings: [
                ring(due, T.card + 0.7, T.approve - 0.3),
                ring(date, T.task + 0.5, T.end + 1, 4),
            ],
            captions: [
                { at: 0.2, out: T.card - 0.35, text: "Ask *Genos* *AI.*" },
                { at: T.card, out: T.approve - 0.5, text: "It shows the *change.*" },
                { at: T.approve - 0.1, text: "You *approve.*" },
            ],
            end: { at: T.end, line: "Genos AI asks first." },
        };
    },
};
