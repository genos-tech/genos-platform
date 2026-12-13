// Table or board: the same tasks as a table, then as a board, and one card dragged to Closed.
// Times are seconds on the film, places are page px of the window.
import { inside } from "../../film/look.mjs";

const T = { board: 2.9, shown: 3.25, drag: [5.0, 6.2], done: 6.5 };

export default {
    window: { width: 1600, height: 900 }, // wide: a drag near the edge scrolls the board
    length: 9,
    today: "2026-12-14T09:00:00+09:00",
    posterAt: 4.4,

    async record(cam) {
        const { page } = cam;
        await page.getByText("Tasks", { exact: true }).first().click();
        await page.waitForTimeout(1500);
        // Website Redesign: its row in the sidebar is cut to the tags.
        await page.getByText("+1", { exact: true }).first().click();
        await page.getByText("Website Redesign", { exact: true }).first().waitFor();

        // The chevron of the milestone's row, left of its id.
        const [id, row] = await cam.centre(page.getByText("WR-1", { exact: true }).first());
        await page.mouse.click(id - 61, row);
        await page.getByText("WR-8", { exact: true }).first().waitFor({ timeout: 20_000 });
        await page.waitForTimeout(2500);
        await page.mouse.move(1580, 880);
        await page.waitForTimeout(2500);

        const board = page.getByText("Board", { exact: true }).first();
        const tab = await cam.centre(board);
        await cam.hold(0);
        await board.click();
        // The board's own switch, so that it shows the tasks too and not only the milestone.
        await page.getByText("Show tasks").click();
        await page.mouse.move(1580, 880);
        await page.getByText("Work in progress", { exact: false }).first().waitFor();
        await page.waitForTimeout(2500);
        await cam.hold(T.board, { fade: 0.3 });

        const card = page.getByText("Investigate slow homepage load", { exact: false }).last();
        const from = await cam.centre(card);
        const column = await cam.centre(page.getByText("Closed", { exact: true }).last());
        const to = [column[0] + 20, from[1] + 20]; // left of its middle: further right the board scrolls
        await page.mouse.move(...from);
        await cam.hold(T.drag[0] - 0.2);
        await cam.drag(from, to, T.drag);
        await page.waitForTimeout(3000);
        await page.mouse.move(1580, 880);
        await page.waitForTimeout(1000);
        await cam.hold(T.done, { fade: 0.3 });
        const [x] = await cam.centre(page.getByText("Closed", { exact: true }).last());
        if (Math.abs(x - column[0]) > 5) throw new Error("The board scrolled during the drag");
        return { tab, from, to };
    },

    film({ tab, from, to }) {
        const size = this.window;
        return {
            camera: inside(
                [
                    [0, 800, 300, 1.4],
                    [2.6, 790, 300, 1.45],
                    [3.4, 900, 420, 1.3],
                    [4.6, 910, 420, 1.3],
                    [5.2, (from[0] + to[0]) / 2, from[1] + 60, 1.6],
                    [8.9, (from[0] + to[0]) / 2 + 30, from[1] + 60, 1.68],
                ],
                size,
            ),
            cursor: [
                [0, tab[0] + 330, tab[1] + 260],
                [1.6, tab[0] + 330, tab[1] + 260],
                [2.55, ...tab],
                [3.4, ...tab],
                [4.5, ...from],
                [T.drag[0], ...from],
                [T.drag[1], ...to],
            ],
            presses: [[T.drag[0] - 0.1, T.drag[1]]],
            ripples: [2.75],
            marks: [],
            captions: [
                { at: 0.25, out: 2.6, text: "As a *table.*", chip: true, y: 905 },
                { at: 3.2, out: 4.7, text: "As a *board.*", chip: true, y: 905 },
                { at: 5.0, text: "Same *tasks.*", chip: true, y: 905 },
            ],
            end: { at: 7.0, line: "Same tasks, your view." },
        };
    },
};
