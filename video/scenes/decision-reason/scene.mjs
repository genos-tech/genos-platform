// The decision and its reason: a task's note, opened weeks later, still says what was decided,
// why, and who said yes. Times are seconds on the film, places are page px of the window.
import { captionBand, inside, textBox } from "../../film/look.mjs";

const T = { open: 1.45, why: 3.3, who: 5.6, end: 8.1 };
const PANEL = 978; // the middle of the panel on the right

export default {
    length: 9.9,
    // The note's dates are counted from the day the demo is made.
    today: new Date().toISOString(),
    posterAt: 4.9,

    async record(cam) {
        const { page } = cam;
        const staged = cam.stage("stage.py");
        const [, project, task, title] = /NOTE (\d+) (\d+) (.+)/.exec(staged) ?? [];
        if (!task) throw new Error(`stage.py failed:\n${staged}`);
        await page.goto(`${cam.web}/workspace/tasks/project/${project}/task/${task}`);
        await page.waitForTimeout(6000);
        await page.mouse.move(PANEL, 400);
        await page.mouse.wheel(0, 5000);
        await page.waitForTimeout(1000);
        await page.getByRole("tab", { name: "Notes" }).last().click();
        await page.waitForTimeout(1500);
        await page.mouse.move(400, 600);
        await page.waitForTimeout(800);
        const row = await textBox(page, title);
        await cam.hold(0);
        await page.mouse.click(row[0] + 60, row[1] + 8);
        await page.mouse.move(400, 400);
        await page.waitForTimeout(4000);
        await cam.hold(T.open, { fade: 0.35 });
        const day = title.replace(/^Decision: launch on /i, "");
        const box = (text) => textBox(page, text);
        const [because] = /Because the legal review ends on \w+ \d+/.exec(
            await page.locator("body").innerText(),
        );
        return {
            row,
            decided: await box(`Launch on ${day}.`),
            why: await box(because),
            claude: await box("Proposed by Claude"),
            yes: await box("approved by Sam Taylor"),
        };
    },

    film({ row, decided, why, claude, yes }) {
        const line = ([x, y, width, height], from, to) => ({
            x,
            y: y + height + 1,
            width,
            in: from,
            out: to,
        });
        return {
            // The marks are good news here, so they are purple.
            css: `${captionBand}.mark { background: #7c3aed; }`,
            camera: inside([
                [0, PANEL, 620, 1.7],
                [1.3, PANEL, 620, 1.8],
                [1.9, PANEL, decided[1] + 40, 2.2],
                [T.why - 0.3, PANEL, decided[1] + 45, 2.25],
                [T.why + 0.5, PANEL, why[1] + 55, 2.35],
                [T.who - 0.2, PANEL, why[1] + 58, 2.4],
                [T.who + 0.7, PANEL, claude[1] + 45, 2.35],
                [T.end + 0.8, PANEL, claude[1] + 47, 2.45],
            ]),
            cursor: [
                [0, row[0] + 190, row[1] - 130],
                [0.35, row[0] + 190, row[1] - 130],
                [1.1, row[0] + 60, row[1] + 8],
                [1.6, row[0] + 60, row[1] + 8],
                [2.6, 1205, decided[1] + 60],
                [T.why, 1205, decided[1] + 60],
                [T.why + 0.8, 1205, why[1] + 90],
                [T.who, 1205, why[1] + 90],
                [T.who + 0.8, 1205, claude[1] + 70],
            ],
            ripples: [1.2],
            marks: [
                line(decided, 2.2, T.why - 0.3),
                line(why, T.why + 0.7, T.who - 0.1),
                line(claude, T.who + 0.8, T.end + 1),
                line(yes, T.who + 1.3, T.end + 1),
            ],
            captions: [
                { at: 0.3, out: T.why - 0.35, text: "What was *decided.*" },
                { at: T.why, out: T.who - 0.35, text: "And *why.*" },
                { at: T.who + 0.1, text: "And who said *yes.*" },
            ],
            end: { at: T.end, line: "The reason stays with the work." },
        };
    },
};
