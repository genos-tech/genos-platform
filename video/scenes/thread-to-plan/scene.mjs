// From a thread to a plan: people talk, Genos AI drafts a milestone with its tasks on one card,
// and one "Approve" makes them. Filmed on the public demo: one summary and one question, billed.
// Times are seconds on the film, places are page px of the window.
import { captionBand, inside } from "../../film/look.mjs";
import { openTask } from "../../lib/visitor.mjs";

const T = { ask: 2.0, type: [2.6, 3.7], card: 4.3, button: 6.1, approve: 6.8, plan: 7.5, end: 9.6 };
const QUESTION = "Make a plan from this thread";
const PARENT = /^Separate topic before we wrap/;

export default {
    public: "https://genosai.dev",
    ai: true,
    length: 11.4,
    posterAt: 5.4,

    async record(cam) {
        const { page } = cam;
        await page.waitForTimeout(40_000); // the demo's content is being built
        await page.goto(`${cam.web}/workspace/chats`);
        await page.waitForTimeout(5000);
        await page.getByRole("button", { name: "Group Messages" }).click();
        await page
            .getByText(/^general · /)
            .first()
            .click();
        await page.waitForTimeout(2500);
        await page.getByText(PARENT).last().hover();
        await page.getByRole("button", { name: "More options" }).last().click();
        await page.getByRole("menuitem", { name: "Reply in thread" }).click();
        await page.waitForTimeout(2500);
        await page.mouse.move(250, 500);
        await page.waitForTimeout(600);
        const open = page.getByRole("button", { name: "Ask AI about this thread" }).last();
        const spark = await cam.centre(open);
        await cam.hold(0);

        await open.click();
        const box = page.getByPlaceholder("Ask anything about this thread…");
        await box.waitFor({ timeout: 60_000 });
        // The summary above the box is written by Genos AI too: wait until it stands.
        await page.getByText("updated just now").waitFor({ timeout: 120_000 });
        await box.click();
        await page.mouse.move(100, 690);
        await page.waitForTimeout(800);
        const field = await cam.centre(box);
        await cam.hold(T.ask + 0.1, { fade: 0.3 });
        await cam.type(QUESTION, T.type);
        await page.keyboard.press("Enter");

        const approve = page.getByRole("button", { name: "Approve", exact: true });
        await approve.waitFor({ timeout: 180_000 });
        await page.waitForTimeout(1500);
        const title = page.getByText(/Approval required/i).last();
        await title.evaluate((e) => e.scrollIntoView({ block: "start" }));
        await page.waitForTimeout(600);
        const card = await title.boundingBox();
        // The milestone's name stands before the words "New milestone".
        const milestone = await page
            .getByText("New milestone", { exact: true })
            .last()
            .evaluate((e) => e.previousElementSibling.textContent.trim());
        console.log(`Milestone: ${milestone}`);
        await cam.hold(T.card, { fade: 0.35 });
        await approve.scrollIntoViewIfNeeded();
        await page.waitForTimeout(600);
        const yes = await cam.centre(approve);
        await cam.hold(T.button, { fade: 0.3 });
        await approve.click();
        await approve.waitFor({ state: "detached", timeout: 120_000 });
        await page.waitForTimeout(6000);

        await page.goto(`${cam.web}/workspace/tasks`);
        await openTask(page, "Website Redesign", milestone);
        const list = page.getByText(/tasks in this milestone/i).last();
        await list.evaluate((e) => e.scrollIntoView({ block: "start" }));
        await page.mouse.move(100, 690);
        await cam.hold(T.plan, { fade: 0.4 });
        return { spark, field, card: [card.x, card.y], yes };
    },

    film({ spark, field, card, yes }) {
        return {
            css: captionBand,
            camera: inside([
                [0, 1060, 240, 1.9],
                [1.3, 1060, 200, 2.1],
                [T.ask + 0.1, 1060, 200, 2.1],
                [T.ask + 0.11, 600, field[1] + 20, 1.5],
                [T.type[1], 570, field[1] + 20, 1.6],
                [T.card, 570, field[1] + 20, 1.6],
                [T.card + 0.01, 575, card[1] + 130, 1.65],
                [T.button, 575, card[1] + 150, 1.65],
                [T.button + 0.01, 575, yes[1] - 30, 1.65],
                [T.plan, 575, yes[1] - 30, 1.65],
                [T.plan + 0.01, 940, 260, 1.5],
                [T.plan + 1, 978, 190, 2.1],
                [T.end + 0.8, 978, 192, 2.2],
            ]),
            cursor: [
                [0, spark[0] - 90, spark[1] + 220],
                [0.9, spark[0] - 90, spark[1] + 220],
                [T.ask - 0.2, ...spark],
                [T.ask + 0.1, ...spark],
                [T.ask + 0.6, field[0] + 60, field[1] + 60],
                [T.button, yes[0] + 120, yes[1] + 60],
                [T.approve - 0.15, ...yes],
                [T.plan, ...yes],
                [T.plan + 0.8, 900, 560],
            ],
            ripples: [T.ask - 0.1, T.approve],
            captions: [
                { at: 0.2, out: 2.2, text: "Start from a *thread.*" },
                { at: 2.6, out: T.button - 0.1, text: "Genos AI drafts the *plan.*" },
                { at: T.button + 0.2, text: "You approve it *once.*" },
            ],
            end: { at: T.end, line: "Talk becomes a plan." },
        };
    },
};
