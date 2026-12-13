// How-to H1, your first project: make a project, add a task, say who and when.
import { director, howto } from "../../lib/howto.mjs";

export default {
    length: 12,
    today: "2026-12-14T09:00:00+09:00",
    posterAt: 11.5,

    async record(cam) {
        const { page } = cam;
        const d = director(cam);
        await page.getByText("Tasks", { exact: true }).first().click();
        await page.mouse.move(640, 400);
        await d.wait(3000);

        await d.look(0, [0, 720], 1.45);
        await d.hold(0);
        d.step(1, "New project", 0.2, 3.9, { left: true });
        await d.click(1.0, page.getByText("New Project", { exact: true }).first());
        const dialog = page.getByRole("dialog").last();
        await d.look(1.2, [0, 720], 1.45);
        await d.look(1.7, [640, 360], 1.15);
        const name = dialog.getByPlaceholder("Enter project name...");
        await d.point(1.5, name);
        await name.click();
        await d.type("Autumn campaign", [1.6, 2.5]);
        await d.click(3.0, dialog.getByText("Alice Chen", { exact: true }));
        await d.click(3.7, dialog.getByRole("button", { name: "Create Project" }), {
            settle: 3500,
        });

        d.step(2, "Add a task", 4.2, 7.0, { left: true });
        await d.look(3.9, [640, 360], 1.15);
        await d.look(4.5, [0, 720], 1.45);
        await d.click(4.8, page.getByText("Autumn campaign", { exact: true }).first(), {
            settle: 2500,
        });
        await d.look(5.2, [640, 360], 1);
        await d.click(5.7, page.getByRole("button", { name: "Task", exact: true }).first(), {
            settle: 2500,
        });
        const title = page.getByPlaceholder("Enter task title...");
        await d.look(6.3, [1280, 250], 1.55);
        await title.click();
        await d.point(6.2, title);
        await d.type("Book the venue", [6.3, 7.0]);

        d.step(3, "Who and when", 7.2, 10.0, { left: true });
        const assignee = page.getByPlaceholder("Unassigned");
        await d.click(7.6, assignee, { travel: 0.4 });
        await d.click(8.2, page.getByRole("option", { name: /Alice Chen/ }), { travel: 0.4 });
        const due = page.locator('input[type="date"]').first();
        await d.point(8.8, due);
        await due.fill("2026-12-21");
        await d.turn(8.9, { fade: 0.2 });
        const create = page.getByRole("button", { name: "Create Task" });
        await create.scrollIntoViewIfNeeded();
        await d.wait(600);
        await d.look(8.9, [1280, 250], 1.55);
        await d.look(9.6, [1280, 720], 1.45);
        await d.turn(9.3, { settle: 100 });
        await d.click(10.0, create, { settle: 3500, shot: false });

        // Close the task, so that the project's table is the result.
        await page.mouse.click(1226, 65);
        await page.getByText("Start Task").waitFor({ state: "hidden" });
        await page.mouse.move(1270, 700);
        await d.turn(10.3, { settle: 2500 });
        await d.look(10.3, [640, 360], 1);
        const row = page.getByText("Book the venue", { exact: true }).last();
        await d.look(11.2, row, 1.6);
        await d.point(11.2, [1150, 420]);
        return d.track;
    },

    film: howto,
};
