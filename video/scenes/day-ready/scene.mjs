// Your day, ready: the "Morning plan" schedule is added and run, and the report arrives in the
// Inbox. A plain report, no AI. Times are seconds on the film, places are page px of the window.
import { inside } from "../../film/look.mjs";
const T = { added: 1.4, inbox: 3.55, task: 6.15 };

export default {
    length: 9.5,
    today: new Date().toISOString(),
    posterAt: 4.8,

    async record(cam) {
        const { page } = cam;
        // Settings is in the menu behind your picture.
        await page.getByRole("button", { name: "Your menu" }).click();
        await page.getByRole("menuitem", { name: "Settings" }).click();
        await page.waitForTimeout(1500);
        await page.getByRole("dialog").getByText("Genos", { exact: true }).first().click({ force: true });
        await page.waitForTimeout(1500);
        await page.mouse.move(700, 500);
        await page.mouse.wheel(0, 800);
        await page.waitForTimeout(1500);
        console.log(cam.stage("stage.py"));
        const add = page.getByRole("button", { name: /Add/ }).first();
        const offer = await cam.centre(add);
        await page.mouse.move(1270, 700);
        await cam.hold(0);
        await add.click({ force: true });
        const run = page.getByText("Run now").first();
        await run.waitFor();
        await page.waitForTimeout(2500);
        const now = await cam.centre(run);
        await page.mouse.move(1270, 700);
        await cam.hold(T.added, { fade: 0.3 });
        await run.click({ force: true });
        await page.waitForTimeout(5000);
        await page.keyboard.press("Escape");
        await page.waitForTimeout(1000);
        const nav = page.getByText("Inbox", { exact: true }).first();
        const inbox = await cam.centre(nav);
        await nav.click();
        await page.mouse.move(1270, 700);
        await page.waitForTimeout(12_000); // the pop-up leaves
        const first = page.getByText("Investigate slow homepage load on mobile Safari").first();
        const task = await cam.centre(first);
        const title = await cam.centre(page.getByText(/^What to do today, /).first());
        const box = await page.getByText(/^What to do today, /).first().boundingBox();
        await cam.hold(T.inbox, { fade: 0.4 });
        await first.click();
        await page.mouse.move(1270, 700);
        await page.waitForTimeout(6000);
        await cam.hold(T.task, { fade: 0.35 });
        return { offer, now, inbox, task, title, left: box.x };
    },

    film({ offer, now, inbox, task, left, title }) {
        return {
            camera: inside([
                [0, offer[0] - 200, offer[1] + 30, 1.5],
                [1.2, offer[0] - 200, offer[1] + 30, 1.5],
                [1.9, now[0] + 40, now[1] - 40, 1.6],
                [2.6, now[0] + 40, now[1] - 40, 1.6],
                [3.6, left + 260, title[1] + 90, 1.65],
                [5.0, left + 260, title[1] + 90, 1.65],
                [5.7, task[0], task[1] - 10, 1.75],
                [6.3, task[0], task[1] - 10, 1.75],
                [7.0, 640, 360, 1.05],
                [8.9, 640, 360, 1.08],
            ]),
            cursor: [
                [0, offer[0] - 260, offer[1] + 120],
                [0.3, offer[0] - 260, offer[1] + 120],
                [1.1, ...offer],
                [1.5, ...offer],
                [2.3, ...now],
                [2.7, ...now],
                [3.4, ...inbox],
                [4.8, ...inbox],
                [5.7, ...task],
                [6.3, ...task],
                [7.2, 1240, 690],
            ],
            presses: [],
            ripples: [1.2, 2.45, 3.45, 5.95],
            marks: [],
            captions: [
                { at: 0.25, out: 2.7, text: "Pick a *time.*", chip: true, y: 905 },
                { at: 3.6, out: 5.5, text: "Your day, in your *Inbox.*", chip: true, y: 905 },
                { at: 5.9, text: "Start with *this.*", chip: true, y: 925 },
            ],
            end: { at: 7.3, line: "Your day, ready." },
        };
    },
};
