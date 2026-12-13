// How-to H5, link tasks on the Line map: rest on the task that must finish first, drag its small
// handle onto the task that waits for it.
import { director, howto } from "../../lib/howto.mjs";

export default {
    length: 9,
    today: "2026-12-14T09:00:00+09:00",
    posterAt: 7.6,

    async record(cam) {
        const { page } = cam;
        const staged = cam.stage("stage.py");
        const [, project, task] = /ROOT (\d+) (\d+)/.exec(staged) ?? [];
        if (!task) throw new Error(`stage.py failed:\n${staged}`);
        const d = director(cam);
        await page.goto(`${cam.web}/workspace/tasks/project/${project}/task/${task}`);
        await d.wait(7000);
        await page
            .getByRole("button", { name: /^Open task graph/ })
            .last()
            .click();
        const graph = page.getByRole("dialog").filter({ visible: true }).last();
        await graph.getByText("Line map", { exact: true }).first().click();
        await page.mouse.move(5, 5);
        await d.wait(2500);

        // A stop's accessible name is "<task id>, <title>[, what it waits for]".
        const dot = async (title) => {
            const stops = graph.locator("svg g[data-stop]");
            const labels = await stops.evaluateAll((all) => all.map((e) => e.ariaLabel));
            const i = labels.findIndex((l) => l.split(", ")[1] === title);
            if (i < 0) throw new Error(`No stop "${title}" among ${labels.join(" | ")}`);
            return cam.centre(stops.nth(i).locator("circle").first());
        };
        const from = await dot("Count usage");
        const to = await dot("Receipt emails");
        const middle = [(from[0] + to[0]) / 2, (from[1] + to[1]) / 2];

        await d.look(0, [640, 360], 1);
        await d.hold(0);
        d.step(1, "Rest on a task", 0.3, 2.6, { left: true });
        await d.point(0.3, [760, 600]);
        await d.look(0.6, [640, 360], 1);
        await d.look(1.6, middle, 1.7);
        await d.point(1.5, from);
        await page.mouse.move(...from);
        await d.wait(1200);
        await d.hold(1.7, 0.2);

        const handle = await cam.centre(graph.locator("[data-link-handle]").first());
        d.step(2, "Drag the handle", 2.8, 5.8, { left: true });
        await d.point(2.6, from);
        await d.point(3.2, handle);
        await page.mouse.move(...handle);
        await d.wait(500);
        await d.hold(3.3, 0.15);
        // The drawn cursor moves with the drag: the same two places and times, so the same easing.
        await d.point(3.6, handle);
        d.track.presses.push([3.55, 5.6]);
        d.track.ripples.push(3.55);
        await cam.drag(handle, to, [3.6, 5.4]);
        d.track.cursor.push([5.4, ...to]);
        await page.mouse.move(1270, 700);
        await d.turn(5.7, { settle: 3000, fade: 0.3 });

        d.tag("Linked", 6.1, 9, { left: true });
        await d.look(6.0, middle, 1.7);
        await d.look(7.2, [640, 420], 1.25);
        await d.point(5.8, to);
        await d.point(6.8, [to[0] + 160, to[1] + 130]);
        return d.track;
    },

    film: howto,
};
