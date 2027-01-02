// A thread becomes a task: two teammates reply under a message, the thread's menu makes it a
// task, and the task's card stays in the thread. Every message is sent through the app by a
// second signed-in person. Times are seconds on the film, places are page px of the window.
import { teammate } from "../../lib/mate.mjs";
import { config } from "../../lib/stack.mjs";

const T = { reply1: 0.9, reply2: 1.85, menu: 3.0, item: 3.75, title: [4.3, 5.2], form: 5.5, create: 6.0 };
const TITLE = "Speed up the signup page";
const PARENT = "The signup page is slow on phones.";
// Short talk before it, so that the screen is not the demo's long messages.
const BEFORE = [
    "Standup moved to 10:00.",
    "New icons are in the folder.",
    "Lunch at noon?",
    "Release notes are ready.",
    "The demo room is booked.",
];

async function send(page, text) {
    await page.locator('[contenteditable="true"]').last().click();
    await page.keyboard.type(text);
    await page.waitForTimeout(300);
    await page.getByText("Send", { exact: true }).last().click();
    await page.waitForTimeout(1200);
}

async function openGeneral(page) {
    await page.getByText("Chats", { exact: true }).first().click();
    await page.getByRole("button", { name: "Group Messages" }).click();
    await page.getByText(/^general · /).first().click();
    await page.waitForTimeout(2500);
}

async function replyInThread(page) {
    await page.getByText(PARENT).last().hover();
    await page.getByRole("button", { name: "More options" }).last().click();
    await page.getByRole("menuitem", { name: "Reply in thread" }).click();
    await page.waitForTimeout(2000);
}

export default {
    length: 10,
    // Chat stamps come from the server's clock, so the app's day is the day of the take.
    today: new Date().toISOString(),
    posterAt: 7.4,

    async record(cam) {
        const { page } = cam;
        const cfg = config();
        await openGeneral(page);
        const bob = await teammate(cam, cfg, "Bob");
        const alice = await teammate(cam, cfg, "Alice");
        await openGeneral(bob);
        await openGeneral(alice);
        for (const [i, text] of BEFORE.entries()) await send(i % 2 ? bob : alice, text);
        await send(bob, PARENT);
        await page.waitForTimeout(1500);
        await replyInThread(page);
        await replyInThread(alice);
        await replyInThread(bob);
        await page.mouse.move(700, 600);
        await page.waitForTimeout(2500);

        await cam.hold(0);
        await send(alice, "Photos are too big.");
        await page.waitForTimeout(800);
        await cam.hold(T.reply1, { fade: 0.25 });
        await send(bob, "Who can fix this?");
        await page.waitForTimeout(800);
        await cam.hold(T.reply2, { fade: 0.25 });

        // The thread's own "…" is the last one in the header row.
        const more = page.getByRole("button", { name: "More options" });
        const tops = await more.evaluateAll((all) =>
            all.map((e) => e.getBoundingClientRect()).map((r) => [r.x + r.width / 2, r.y + r.height / 2])
        );
        const dots = tops.filter(([, y]) => y < 60).sort((a, b) => b[0] - a[0])[0];
        await page.mouse.click(...dots);
        await page.waitForTimeout(800);
        const item = page.getByRole("menuitem", { name: "Make a task" });
        const entry = await cam.centre(item);
        await cam.hold(T.menu, { fade: 0.15 });

        await item.click();
        await page.waitForTimeout(3500);
        const title = page.getByPlaceholder("Enter task title...");
        await title.click();
        const field = await cam.centre(title);
        await page.mouse.move(700, 600);
        await cam.hold(T.item + 0.1, { fade: 0.3 });
        await cam.type(TITLE, T.title);

        const create = page.getByRole("button", { name: "Create Task" });
        await create.scrollIntoViewIfNeeded();
        await page.waitForTimeout(600);
        const button = await cam.centre(create);
        await cam.hold(T.form, { fade: 0.3 });
        await create.click();
        await page.mouse.move(700, 600);
        await page.waitForTimeout(4500);
        await cam.hold(T.create + 0.15, { fade: 0.35 });
        const card = await page.getByText(TITLE).filter({ visible: true }).evaluateAll((all) =>
            all.map((e) => e.getBoundingClientRect()).map((r) => [r.x, r.y, r.width, r.height])
        );
        return { dots, entry, field, button, card };
    },

    film({ dots, entry, field, button, card }) {
        const { width } = this.window ?? { width: 1280 };
        // The middle of a frame that touches the window's right edge at this zoom.
        const right = (zoom) => width - width / 2 / zoom;
        // The card in the thread is the lowest of the places the new title shows.
        const [x, y, w] = [...card].sort((a, b) => b[1] - a[1])[0];
        return {
            camera: [
                [0, right(2.3), 240, 2.3],
                [2.3, right(2.2), 245, 2.2],
                [2.9, right(2.2), 170, 2.2],
                [3.65, right(2.2), 170, 2.2],
                [4.3, right(2), field[1] + 85, 2],
                [5.1, right(2), field[1] + 85, 2],
                [5.5, right(2), button[1] - 150, 2],
                [6.0, right(2), button[1] - 150, 2],
                [6.7, right(1.55), 290, 1.55],
                [9.9, right(1.62), 285, 1.62],
            ],
            cursor: [
                [0, dots[0] - 170, dots[1] + 230],
                [2.1, dots[0] - 170, dots[1] + 230],
                [2.85, ...dots],
                [3.1, ...dots],
                [3.65, ...entry],
                [3.85, ...entry],
                [4.25, field[0] + 120, field[1] + 30],
                [5.25, field[0] + 120, field[1] + 30],
                [5.85, ...button],
                [6.2, ...button],
                [7.0, x + w + 40, y + 70],
            ],
            presses: [],
            ripples: [2.9, T.item, 5.9],
            marks: [],
            captions: [
                { at: 0.25, out: 2.65, text: "Someone should do *this.*", chip: true },
                { at: 3.0, out: 5.8, text: "Make it a *task.*", chip: true },
                // Under the card in the thread, which is the point of the last shot.
                { at: 6.3, text: "The link *stays.*", chip: true, y: 905 },
            ],
            end: { at: 8.0, line: "Chat that turns into work." },
        };
    },
};
