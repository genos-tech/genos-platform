// How-to H7, move your tasks in: a made-up 12-row Jira export (jira-export.csv) goes into an empty
// project through the project menu's import.
import path from "node:path";
import { director, howto } from "../../lib/howto.mjs";

export default {
    length: 10,
    today: "2026-12-14T09:00:00+09:00",
    posterAt: 9.5,

    async record(cam) {
        const { page } = cam;
        const d = director(cam);
        // Off camera: the empty project the tasks go into.
        await page.getByText("Tasks", { exact: true }).first().click();
        await d.wait(2500);
        await page.getByText("New Project", { exact: true }).first().click();
        await d.wait(1500);
        await page
            .getByRole("dialog")
            .last()
            .getByPlaceholder("Enter project name...")
            .fill("Spring launch");
        await page.getByRole("button", { name: "Create Project" }).click();
        await d.wait(3000);
        await page.getByText("Spring launch", { exact: true }).first().click();
        await page.mouse.move(640, 500);
        await d.wait(5000);

        await d.look(0, [1280, 0], 1.5);
        await d.hold(0);
        d.step(1, "Choose the file", 0.2, 3.4);
        await d.click(0.9, page.getByRole("button", { name: "More options" }).last());
        await d.click(1.8, page.getByText("Import tasks from CSV…"), { settle: 1500 });
        await d.look(1.9, [1280, 0], 1.5);
        await d.look(2.5, [0, 360], 1.2);
        const chooser = page.waitForEvent("filechooser");
        const choose = page.getByRole("button", { name: "Choose a CSV or Jira JSON file" });
        await d.click(3.1, choose, { shot: false });
        await (await chooser).setFiles(path.join(import.meta.dirname, "jira-export.csv"));
        await d.turn(3.3, { settle: 2500, fade: 0.2 });

        d.step(2, "Check the columns", 3.6, 5.8, { left: true });
        await d.click(5.4, page.getByRole("button", { name: "Next", exact: true }), {
            settle: 2500,
            away: [1000, 600],
        });

        d.step(3, "Import", 6.0, 7.6, { left: true });
        const dialog = page.getByRole("dialog").last();
        await d.click(6.8, dialog.getByRole("button", { name: /^Import/ }), {
            settle: 5000,
            away: [1000, 600],
        });
        // All twelve went in, as the last caption says.
        await dialog.getByText(/^12 created/).waitFor();
        await d.click(7.6, dialog.getByRole("button", { name: /^(Done|Close)$/ }).last(), {
            settle: 3500,
            away: [1000, 600],
        });
        d.tag("12 tasks in", 8.2, 10);
        await d.look(7.6, [0, 360], 1.2);
        await d.look(8.3, [640, 360], 1);
        await d.point(8.6, [1200, 640]);
        return d.track;
    },

    film: howto,
};
