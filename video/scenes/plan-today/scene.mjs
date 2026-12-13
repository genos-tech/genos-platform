// Plan today: the To-Do list opens over the page, today's list is started, lines are written and
// one is ticked. Times are seconds on the film, places are page px of the window.
import { inside } from "../../film/look.mjs";

const T = { open: 0.9, start: 2.2, first: [3.1, 4.0], second: [4.2, 5.0], tick: 5.7 };

export default {
    length: 9,
    today: "2026-12-14T09:00:00+09:00",
    posterAt: 6.2,

    async record(cam) {
        const { page } = cam;
        cam.stage("stage.py");
        await page.reload();
        await page.waitForTimeout(6000);

        const nav = page.getByText("To-Do", { exact: true }).first();
        const open = await cam.centre(nav);
        await cam.hold(0);
        await nav.click();
        await page.mouse.move(1270, 700);
        const begin = page.getByText("Start today", { exact: true }).first();
        await begin.waitFor();
        await page.waitForTimeout(2500);
        const start = await cam.centre(begin);
        await cam.hold(T.open, { fade: 0.25 });

        await begin.click();
        // Today's list starts with one empty line: the first to-do is written there.
        const empty = page.getByText("Untitled to-do").first();
        await empty.waitFor();
        await page.waitForTimeout(1500);
        // "All", so that a ticked line stays in sight (the list opens on the unfinished ones).
        await page.getByText(/^All \(\d+\)$/).click({ force: true }); // the chip never stops moving
        await page.waitForTimeout(800);
        const head = await cam.centre(page.getByText("(Today)").first());
        await cam.hold(T.start, { fade: 0.25 });
        await empty.click();
        await page.waitForTimeout(500);
        const first = await cam.centre(page.locator("input:focus, textarea:focus, [contenteditable=true]:focus").first());
        await page.keyboard.press("Control+a");
        await cam.type("Read chapter 4", T.first);
        await page.keyboard.press("Enter");
        await page.waitForTimeout(1500);
        const add = page.getByPlaceholder(/Add item/i).first();
        await add.click();
        await page.waitForTimeout(500);
        await cam.hold(T.first[1] + 0.1, { fade: 0.15 });
        await cam.type("Finish the lab report", T.second);
        await page.keyboard.press("Enter");
        await page.waitForTimeout(1500);
        await page.mouse.move(1270, 700);
        await page.mouse.click(1100, 640); // inside the list, to leave the input
        await page.waitForTimeout(800);
        const box = page.getByRole("checkbox").first();
        const tick = await cam.centre(box);
        await cam.hold(T.second[1] + 0.15, { fade: 0.2 });
        await box.click();
        await page.mouse.move(1270, 700);
        await page.waitForTimeout(2000);
        if (!(await box.isChecked())) throw new Error("The first line is not ticked");
        await cam.hold(T.tick + 0.1, { fade: 0.2 });
        return { open, start, head, first, tick };
    },

    film({ open, start, head, first, tick }) {
        // From the box's left edge, so that the lines' first words are always in the frame.
        const near = [tick[0] + 300, tick[1] + 10];
        return {
            camera: inside([
                [0, 420, 360, 1.15],
                [0.8, 420, 360, 1.15],
                [1.6, 760, start[1] + 190, 1.25],
                [2.3, 760, start[1] + 190, 1.25],
                [3.1, ...near, 1.75],
                [8.9, ...near, 1.85],
            ]),
            cursor: [
                [0, open[0] + 300, open[1] - 100],
                [0.2, open[0] + 300, open[1] - 100],
                [0.75, ...open],
                [1.0, ...open],
                [1.9, ...start],
                [2.3, ...start],
                [3.0, first[0] + 120, first[1] + 12],
                [5.1, first[0] + 120, first[1] + 90],
                [5.6, ...tick],
            ],
            presses: [],
            ripples: [0.8, 2.1, 5.65],
            marks: [],
            captions: [
                { at: 0.25, out: 2.7, text: "Plan *today.*", chip: true, y: 905 },
                { at: 3.0, out: 5.2, text: "Write it *down.*", chip: true, y: 905 },
                { at: 5.6, text: "Tick it *off.*", chip: true, y: 905 },
            ],
            end: { at: 7.0, line: "Today, on one list." },
        };
    },
};
