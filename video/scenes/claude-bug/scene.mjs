// A bug report becomes a task: the bug is typed in plain words; Claude files it in Genos, fixes
// it and writes what it did. A real session on a small repository with one real bug.
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { ask } from "../../terminal/claude.mjs";
import {
    AWAY,
    WIDE,
    alone,
    beside,
    css,
    left,
    lineOf,
    off,
    placed,
    still,
} from "../../terminal/look.mjs";
import { newProject, openWorkspace } from "../../terminal/shoot.mjs";

const ROWS = 40;
const T = { split: 3.3, land: 4.9, steps: 6.3, comment: 8.9, end: 11.6 };
const LIST = beside(WIDE, 262, 0.84);
// The open task fills the right half; a little closer for its last shot.
const PANEL = placed(WIDE, [688, 20], [640, 14], 1.08);

export default {
    length: 13.4,
    posterAt: 7.8,
    app: WIDE,
    folder: "newsletter-site",
    terminal: { rows: ROWS },

    async prepare(ctx) {
        const { project } = ctx.set;
        fs.cpSync(path.join(import.meta.dirname, "repo"), project, { recursive: true });
        const git = (...a) => execFileSync("git", ["-C", project, "-c", "user.name=Sam Taylor", "-c", "user.email=sam@example.com", ...a]); // prettier-ignore
        git("init", "-q", "-b", "main");
        git("add", "-A");
        git("commit", "-qm", "Signup form");
        ctx.project = newProject(ctx, "Newsletter site", "NS");
        await openWorkspace(ctx, `/workspace/tasks/project/${ctx.project}`);
    },

    async perform(ctx, claude) {
        const { page, app } = ctx;
        const scrollTo = (locator, above) =>
            locator.evaluate((el, px) => {
                el.scrollIntoView({ block: "start" });
                let box = el.parentElement;
                while (box && box.scrollHeight <= box.clientHeight + 4) box = box.parentElement;
                box?.scrollBy(0, -px);
            }, above);
        app.roll();
        // The list is open in Genos all the time: the task arrives by itself.
        const arrives = (async () => {
            const id = page.getByText("NS-1", { exact: true }).first();
            await id.waitFor({ timeout: 90_000 });
            claude.mark("landed");
            await page.waitForTimeout(1200);
            await app.point("id", id);
            await id.click();
            const body = page.getByText(/^description$/i).last();
            await body.waitFor({ timeout: 20_000 });
            await page.waitForTimeout(1500);
            await scrollTo(body, 16);
            await page.mouse.move(5, 400);
            await page.waitForTimeout(1500);
            claude.mark("steps");
        })();
        await Promise.all([
            ask(
                claude,
                "ask",
                "Bug: the signup form takes an email with no @ sign. Please fix it."
            ),
            arrives,
        ]);
        await page.waitForTimeout(1500);
        await scrollTo(page.getByRole("tab", { name: /^Comments/ }).first(), 30);
        await page.waitForTimeout(1500);
        claude.mark("comment");
        await page.waitForTimeout(600);
    },

    edit(take) {
        const m = take.marks;
        // Claude's last lines say where it wrote the task down.
        const said = left(ROWS, Math.min(lineOf(take, /Genos as/) + 9, ROWS - 2));
        return {
            front: "terminal",
            cuts: [
                [0, m.ask, 1.25],
                [T.split, m.askSent + 1, 1],
                [T.land - 0.8, m.landed - 0.8, 1],
                [T.steps, m.steps - 0.1, 0],
                [T.comment, m.comment, 1],
            ],
            terminal: [
                [T.split, ...alone(ROWS)],
                [T.split + 0.6, ...left(ROWS)],
                [T.land - 0.81, ...left(ROWS)],
                [T.land - 0.8, ...said],
            ],
            app: [
                [T.split, ...off(LIST)],
                [T.split + 0.6, ...LIST],
                [T.steps - 0.4, ...LIST],
                [T.steps + 0.2, ...PANEL],
            ],
        };
    },

    film() {
        return {
            css,
            camera: still,
            cursor: [[0, ...AWAY]],
            captions: [
                { at: 0.2, out: T.split + 0.4, text: "Report it as *usual.*" },
                { at: T.split + 0.7, out: T.comment - 0.2, text: "Claude files the *task.*" },
                { at: T.comment + 0.1, text: "It says what it *did.*" },
            ],
            end: { at: T.end, line: "No ticket to write." },
        };
    },
};
