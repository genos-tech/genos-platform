// All milestones: the project's Runway says which milestone is late, and one press opens it.
// Times are seconds on the finished film, places are page px of the 1280x720 window.
import { captionBand, inside } from "../../film/look.mjs";

const T = { runway: 0.9, close: 2.6, open: 5.2, end: 6.8 };

export default {
    length: 8.4,
    today: "2026-12-14T09:00:00+09:00",
    posterAt: 3.8,

    async record(cam) {
        const { page } = cam;
        const staged = cam.stage("stage.py");
        const [, project, task] = /PROJECT (\d+) (\d+)/.exec(staged) ?? [];
        if (!task) throw new Error(`stage.py failed:\n${staged}`);
        await page.goto(`${cam.web}/workspace/tasks/project/${project}/task/${task}`);
        await page.waitForTimeout(7000);
        await page.getByTestId("milestone-graph-button").first().click();
        const graph = page.getByRole("dialog").filter({ visible: true }).last();
        await page.mouse.move(5, 5);
        await page.waitForTimeout(3000);
        const tab = graph.getByText("Runway", { exact: true }).first();
        const runway = await cam.centre(tab);
        await cam.hold(0);
        await page.mouse.click(...runway);
        await page.mouse.move(640, 640);
        await page.waitForTimeout(2500);
        await cam.hold(T.runway + 0.1, { fade: 0.3 });
        // The row's title is a button; the card of the Graph view is still in the page, hidden.
        const title = graph.getByRole("button", { name: /^Open the task graph of .*Billing/ });
        const risk = await cam.centre(title);
        await page.mouse.click(...risk);
        await page.mouse.move(640, 640);
        await page.waitForTimeout(3000);
        await cam.hold(T.open + 0.15, { fade: 0.4 });
        return { runway, risk };
    },

    film({ runway: [rx, ry], risk: [x, y] }) {
        return {
            css: captionBand,
            camera: inside([
                [0, 640, 400, 1.07],
                [T.close - 0.3, 640, 400, 1.09],
                [T.close + 0.6, 515, 575, 1.35],
                [4.4, 515, 576, 1.38],
                [5.0, 500, 550, 1.4],
                [5.8, 640, 395, 1.07],
                [T.end + 0.8, 640, 395, 1.09],
            ]),
            cursor: [
                [0, rx - 140, ry + 160],
                [T.runway - 0.15, rx, ry],
                [T.runway + 0.4, rx, ry],
                [2.4, 940, 560],
                [4.3, 940, 560],
                [T.open - 0.15, x, y],
                [T.open + 0.4, x, y],
                [T.end, x + 160, y + 120],
            ],
            presses: [
                [T.runway - 0.08, T.runway + 0.1],
                [T.open - 0.08, T.open + 0.1],
            ],
            ripples: [T.runway, T.open],
            captions: [
                { at: 0.2, out: T.close - 0.25, text: "Every *milestone.*" },
                { at: T.close + 0.3, out: 4.35, text: "*On* *track,* or !late.!" },
                { at: 4.7, text: "Open the one *at* *risk.*" },
            ],
            end: { at: T.end, line: "One look at the whole project." },
        };
    },
};
