// Workload: who carries too much, against an even share, and by when it is due.
// Times are seconds on the finished film, places are page px of the 1280x720 window.
import { captionBand, inside } from "../../film/look.mjs";
import { openGraph } from "../../lib/graph.mjs";

const T = { even: 2.4, window: 4.6, end: 6.6 };

export default {
    length: 8.2,
    today: "2026-12-14T09:00:00+09:00",
    posterAt: 3.6,

    async record(cam) {
        const { page } = cam;
        const graph = await openGraph(cam, "Workload", "../runway/stage.py", "stage.py");
        // One line per person: fold the task lists that start open.
        // The event is sent straight to the row: Playwright's own click waits for it to stand still.
        const open = graph.locator('[aria-expanded="true"]');
        for (let n = await open.count(); n > 0; n--) {
            await open.first().dispatchEvent("click");
            await page.waitForTimeout(500);
        }
        await page.mouse.move(5, 5);
        await page.waitForTimeout(1500);
        const tab = graph.getByText("By due window", { exact: true });
        const toWindow = await cam.centre(tab);
        const sentence = await graph
            .getByText(/carries too much/)
            .first()
            .boundingBox();
        await cam.hold(0);
        await page.mouse.click(...toWindow);
        await page.mouse.move(640, 640);
        await page.waitForTimeout(2000);
        await cam.hold(T.window + 0.15, { fade: 0.35 });
        return { sentence, toWindow };
    },

    film({ sentence, toWindow: [x, y] }) {
        return {
            css: captionBand,
            camera: inside([
                [0, 390, 270, 1.75],
                [T.even - 0.5, 400, 280, 1.8],
                [T.even + 0.3, 640, 390, 1.05],
                [T.window - 0.5, 640, 390, 1.06],
                [T.window + 0.5, 640, 395, 1.05],
                [T.end + 0.8, 640, 395, 1.06],
            ]),
            cursor: [
                [0, 720, 520],
                [T.window - 0.9, 620, 440],
                [T.window - 0.15, x, y],
                [T.window + 0.5, x, y],
                [T.end, x + 120, y + 80],
            ],
            presses: [[T.window - 0.08, T.window + 0.1]],
            ripples: [T.window],
            marks: [
                {
                    x: sentence.x,
                    y: sentence.y + sentence.height - 1,
                    width: sentence.width,
                    in: 0.9,
                    out: T.even - 0.5,
                },
            ],
            captions: [
                { at: 0.25, out: T.even - 0.25, text: "Who has *too* *much?*" },
                { at: T.even + 0.2, out: T.window - 0.25, text: "Compare with an *even* *share.*" },
                { at: T.window + 0.25, text: "See what is *due* *when.*" },
            ],
            end: { at: T.end, line: "See who carries what." },
        };
    },
};
