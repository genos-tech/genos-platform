// The Line map: one due date is dragged a week, the chain turns red, Undo brings it back.
// Times are seconds on the finished film, places are page px of the 1280x720 window.
const T = { press: 1.05, dragFrom: 1.25, dragTo: 3.75, drop: 3.95, undo: 6.6 };
const DRAG_DAYS = 7;

export default {
    length: 10,
    today: "2026-12-14T09:00:00+09:00",
    posterAt: 3.6,

    async record(cam) {
        const { page } = cam;
        const staged = cam.stage("stage.py");
        const [, project, task] = /ROOT (\d+) (\d+)/.exec(staged) ?? [];
        if (!task) throw new Error(`stage.py failed:\n${staged}`);
        await page.goto(`${cam.web}/workspace/tasks/project/${project}/task/${task}`);
        await page.waitForTimeout(7000);
        // The task graph button of the opened milestone (the table has one too, further left).
        await page
            .getByRole("button", { name: /^Open task graph/ })
            .last()
            .click();
        const graph = page.getByRole("dialog").filter({ visible: true }).last();
        await graph.getByText("Line map", { exact: true }).first().click();
        await page.mouse.move(5, 5);
        await page.waitForTimeout(2500);

        const dot = (title) =>
            cam.centre(graph.locator(`svg [aria-label^="${title}, "] circle`).first());
        const plans = await dot("QR-11");
        const payments = await dot("QR-12");
        // The two dots are due 5 days apart, which gives the px of one day.
        const by = ((payments[0] - plans[0]) / 5) * DRAG_DAYS;

        await cam.hold(0);
        await cam.drag(plans, [plans[0] + by, plans[1]], [T.dragFrom, T.dragTo]);
        await page.mouse.move(400, 560);
        await page.waitForTimeout(900);
        await cam.hold(T.drop, { fade: 0.3 });

        const headline = await graph
            .getByText(/^Finishes /)
            .first()
            .boundingBox();
        const button = page.getByRole("button", { name: /undo/i }).first();
        const undo = await cam.centre(button);
        await button.click();
        await page.mouse.move(400, 560);
        await page.waitForTimeout(1200);
        await cam.hold(T.undo + 0.1, { fade: 0.4 });
        return { dot: plans, by, undo, headline };
    },

    film({ dot: [x, y], by, undo: [ux, uy], headline }) {
        const end = x + by;
        return {
            // [time, x and y in the middle of the frame, zoom (1 = the window fills it), turn, tilt]
            camera: [
                [0, x + 141, y + 26, 1.95, -15, 9],
                [1.15, x + 151, y + 34, 1.72, -3, 2],
                [1.5, x + 154, y + 35, 1.7, -1, 0.5],
                [3.1, 640, 360, 1],
                [4.15, 640, 360, 1],
                [4.95, headline.x + 254, headline.y + 80, 1.95],
                [5.6, headline.x + 260, headline.y + 81, 1.98],
                [6.4, 640, 360, 1],
                [8.7, 640, 354, 1.04],
            ],
            cursor: [
                [0, 520, 420],
                [1.0, x, y],
                [T.dragFrom, x, y],
                [T.dragTo, end, y],
                [T.drop, end, y],
                [4.9, end + 70, y + 140],
                [5.4, end + 70, y + 140],
                [6.45, ux, uy],
                [6.95, ux, uy],
                [7.9, ux + 90, uy + 40],
            ],
            presses: [
                [T.press, T.drop],
                [T.undo - 0.08, T.undo + 0.1],
            ],
            ripples: [T.press, T.undo],
            marks: [
                {
                    x: headline.x,
                    y: headline.y + headline.height - 1,
                    width: headline.width,
                    in: 4.7,
                    out: 5.65,
                },
            ],
            captions: [
                { at: 0.25, out: 1.75, text: "One date *slips.*" },
                { at: 2.05, out: 3.75, text: "The rest !follows.!" },
                { at: 6.75, text: "One click *back.*" },
            ],
            end: { at: 7.95, line: "See what one date moves." },
        };
    },
};
