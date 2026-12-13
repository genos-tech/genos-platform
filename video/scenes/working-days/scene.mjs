// Working days: from the task graph's header to the project's week, and Saturday turns into a day
// that Genos counts. Times are seconds on the finished film, places are page px of the 1280x720
// window.
import { captionBand, inside } from "../../film/look.mjs";
import { openGraph } from "../../lib/graph.mjs";

const T = { chip: 1.6, saturday: 3.6, close: 4.8, end: 6.7 };

export default {
    length: 8.3,
    today: "2026-12-14T09:00:00+09:00",
    posterAt: 3.9,

    async record(cam) {
        const { page } = cam;
        await openGraph(cam, "Line map", "../runway/stage.py", "stage.py");
        const button = page.getByTestId("working-days-chip").filter({ visible: true }).last();
        const chip = await cam.centre(button);
        await cam.hold(0);
        await button.click();
        await page.mouse.move(1150, 600);
        await page.waitForTimeout(3000);
        await cam.hold(T.chip + 0.15, { fade: 0.3 });
        const profile = page.getByRole("dialog").filter({ visible: true }).last();
        const day = profile.getByRole("button", { name: "Saturday", exact: true });
        const saturday = await cam.centre(day);
        await day.click();
        await page.mouse.move(1150, 600);
        await page.waitForTimeout(2000);
        await cam.hold(T.saturday + 0.15, { fade: 0.25 });
        const cross = profile.getByRole("button", { name: /^Close/ }).first();
        const close = await cam.centre(cross);
        await cross.click();
        await page.mouse.move(1150, 650);
        // The toast of the save leaves by itself.
        await page.waitForTimeout(8000);
        await cam.hold(T.close + 0.15, { fade: 0.4 });
        const headline = await page
            .getByText(/^Finishes /)
            .filter({ visible: true })
            .first()
            .boundingBox();
        return { chip, saturday, close, headline };
    },

    film({ chip, saturday, close, headline }) {
        return {
            css: captionBand,
            camera: inside([
                [0, 640, 395, 1.07],
                [T.chip - 0.4, 645, 392, 1.1],
                [T.chip + 0.5, 625, 420, 2.3],
                [T.saturday + 0.5, 627, 421, 2.36],
                [T.close - 0.2, 660, 390, 1.9],
                [T.close + 0.7, 480, 300, 1.4],
                [T.end + 0.8, 484, 302, 1.45],
            ]),
            cursor: [
                [0, chip[0] - 180, chip[1] + 150],
                [T.chip - 0.2, ...chip],
                [T.chip + 0.5, ...chip],
                [T.saturday - 0.2, ...saturday],
                [T.saturday + 0.4, ...saturday],
                [T.close - 0.1, ...close],
                [T.close + 0.4, ...close],
                [T.end, close[0] - 120, close[1] + 220],
            ],
            presses: [
                [T.chip - 0.08, T.chip + 0.1],
                [T.saturday - 0.08, T.saturday + 0.1],
                [T.close - 0.08, T.close + 0.1],
            ],
            ripples: [T.chip, T.saturday, T.close],
            marks: [
                {
                    x: headline.x,
                    y: headline.y + headline.height - 1,
                    width: headline.width,
                    in: T.close + 0.9,
                    out: T.end + 1,
                },
            ],
            captions: [
                { at: 0.2, out: T.chip + 0.2, text: "Not *Monday* to *Friday?*" },
                { at: T.chip + 0.55, out: T.close - 0.35, text: "Pick your *working* *days.*" },
                { at: T.close + 0.4, text: "The estimates *follow.*" },
            ],
            end: { at: T.end, line: "Your week, your days." },
        };
    },
};
