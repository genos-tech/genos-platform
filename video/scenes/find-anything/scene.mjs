// Find it from anywhere: Ctrl K over a page, a word, results from chats, tasks and notes, and a
// press on one opens it over the page. No AI: the local index matches by keywords.
// Times are seconds on the film, places are page px of the window.
import { inside } from "../../film/look.mjs";

// The search engine is off unless a scene asks for it.
process.env.COMPOSE_PROFILES = "search";

const T = { open: 1.1, type: [1.8, 2.7], results: 3.1, press: 5.0 };

export default {
    length: 9,
    today: "2026-12-14T09:00:00+09:00",
    posterAt: 4.2,

    async record(cam) {
        const { page } = cam;
        console.log(cam.stage("../../film-set/search.py"));
        await page.getByText("Chats", { exact: true }).first().click();
        await page.getByRole("button", { name: "Group Messages" }).click();
        await page.getByText(/^general · /).first().click();
        await page.waitForTimeout(3000);
        await page.mouse.move(1270, 700);
        await page.waitForTimeout(1000);
        await cam.hold(0);
        await page.keyboard.press("Control+k");
        const box = page.getByPlaceholder(/press Enter to ask Genos|Search chats/).last();
        await box.waitFor();
        await page.waitForTimeout(1500);
        const field = await cam.centre(box);
        await cam.hold(T.open, { fade: 0.2 });
        await cam.type("framer", T.type);
        const task = page.getByText(/WR-2$/).first(); // the spike task in the results
        await task.waitFor({ timeout: 30_000 });
        await page.waitForTimeout(2500);
        const row = await cam.centre(task);
        await cam.hold(T.results, { fade: 0.25 });
        await task.click();
        await page.mouse.move(1270, 700);
        await page.waitForTimeout(5000);
        await cam.hold(T.press + 0.15, { fade: 0.35 });
        return { field, row };
    },

    film({ field, row }) {
        return {
            camera: inside([
                [0, 640, 360, 1.05],
                [1.0, 640, 360, 1.08],
                [1.8, 640, field[1] + 110, 1.48],
                [3.0, 640, field[1] + 110, 1.48],
                [3.8, 640, field[1] + 170, 1.48],
                [4.9, 640, field[1] + 170, 1.5],
                [5.7, 640, 390, 1.05],
                [8.9, 640, 390, 1.08],
            ]),
            cursor: [
                [0, -200, -200],
                [3.3, -200, -200],
                [3.4, row[0] + 260, row[1] + 130],
                [4.6, row[0] + 30, row[1]],
            ],
            presses: [],
            ripples: [4.9],
            marks: [],
            captions: [
                { at: 0.25, out: 1.5, text: "Press *Cmd* *K.*", chip: true, y: 905 },
                { at: 2.0, out: 4.5, text: "Chats, tasks, *notes.*", chip: true, y: 905 },
                { at: 5.4, text: "Keep your *place.*", chip: true, y: 925 },
            ],
            end: { at: 7.0, line: "One box for everything you can open." },
        };
    },
};
