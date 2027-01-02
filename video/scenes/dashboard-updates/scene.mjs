// A dashboard that updates itself: the saved page of a project, "Run now", the same page with the
// new numbers. A plain page, no AI. Times are seconds on the film, places are page px.
import { inside } from "../../film/look.mjs";


const T = { run: 2.6, fresh: 3.6, hover: 6.1 };

async function openPage(page) {
    await page.getByText("Notes", { exact: true }).first().click();
    await page.waitForTimeout(2500);
    // Through the filter, whatever folders are open.
    await page.getByPlaceholder("Filter notes").fill("dashboard");
    await page.waitForTimeout(3000);
    await page.getByText(/^Project dashboard/).first().click({ force: true });
    await page.getByText("HTML page").first().waitFor();
    await page.waitForTimeout(6000);
}

export default {
    length: 9,
    today: new Date().toISOString(),
    posterAt: 5,

    async record(cam) {
        const { page } = cam;
        console.log(cam.stage("stage.py"));
        await page.reload();
        await page.waitForTimeout(6000);
        await openPage(page);
        await page.mouse.move(1270, 700);
        await page.waitForTimeout(5000);
        // Settings is in the menu behind your picture: the pointer goes there.
        const you = page.getByRole("button", { name: "Your menu" });
        const cog = await cam.centre(you);
        await cam.hold(0);

        await you.click();
        await page.getByRole("menuitem", { name: "Settings" }).click();
        await page.waitForTimeout(1500);
        await page.getByRole("dialog").getByText("Genos", { exact: true }).first().click({ force: true });
        await page.waitForTimeout(1500);
        await page.mouse.move(700, 500);
        await page.mouse.wheel(0, 800);
        await page.waitForTimeout(1500);
        // A schedule that ran a moment ago refuses to run again: wait that out.
        await page.waitForTimeout(45_000);
        const run = page.getByText("Run now").first();
        const now = await cam.centre(run);
        await page.mouse.move(1270, 700);
        await cam.hold(T.run - 1, { fade: 0.3 });
        console.log(cam.stage("close.py"));
        const [answer] = await Promise.all([
            page.waitForResponse((r) => /\/schedules\/.*\/run\//.test(r.url())),
            run.click({ force: true }),
        ]);
        if (!answer.ok()) throw new Error(`STAGE Run now: ${answer.status()} ${await answer.text()}`);
        await page.waitForTimeout(20_000);
        await page.reload();
        await page.waitForTimeout(6000);
        await openPage(page);
        await page.mouse.move(1270, 700);
        await page.waitForTimeout(8000);
        await cam.hold(T.fresh, { fade: 0.4 });
        // The bar of this week's closed tasks, read by resting on it.
        const bar = [772, 668];
        await page.mouse.move(...bar);
        await page.waitForTimeout(1500);
        await cam.hold(T.hover, { fade: 0.2 });
        return { cog, now, bar };
    },

    film({ cog, now, bar }) {
        return {
            camera: inside([
                [0, 830, 290, 1.45],
                [0.9, 830, 290, 1.45],
                [1.8, now[0] + 40, now[1] - 40, 1.6],
                [2.8, now[0] + 40, now[1] - 40, 1.6],
                [3.7, 700, 270, 1.6],
                [5.2, 700, 280, 1.65],
                [6.0, bar[0] + 100, bar[1] - 130, 1.6],
                [8.9, bar[0] + 90, bar[1] - 130, 1.68],
            ]),
            cursor: [
                [0, cog[0] + 260, cog[1] - 90],
                [0.3, cog[0] + 260, cog[1] - 90],
                [1.0, ...cog],
                [1.3, ...cog],
                [2.3, ...now],
                [2.9, ...now],
                [3.6, 1100, 560],
                [5.3, 1100, 560],
                [6.0, ...bar],
            ],
            presses: [],
            ripples: [1.15, 2.55],
            marks: [],
            captions: [
                { at: 0.25, out: 2.7, text: "One *page.*", chip: true, y: 905 },
                { at: 3.5, out: 5.7, text: "New numbers *every* *run.*", chip: true, y: 905 },
                { at: 6.2, text: "Rest on it to *read.*", chip: true, y: 905 },
            ],
            end: { at: 7.0, line: "It updates itself." },
        };
    },
};
