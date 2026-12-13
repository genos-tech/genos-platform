// A message comes back: a message's menu, "Remind me", tomorrow morning, and the reminder in the
// Inbox when the time comes. Times are seconds on the film, places are page px of the window.
import { inside } from "../../film/look.mjs";

const TEXT = "Send the room list to Alice.";
const T = { menu: 1.3, dialog: 2.4, set: 3.6, inbox: 5.3 };

export default {
    length: 9,
    // Chat stamps come from the server's clock, so the app's day is the day of the take.
    today: new Date().toISOString(),
    posterAt: 6.4,

    async record(cam) {
        const { page } = cam;
        await page.getByText("Chats", { exact: true }).first().click();
        await page.getByRole("button", { name: "Group Messages" }).click();
        await page.getByText(/^general · /).first().click();
        await page.waitForTimeout(2500);
        await page.locator('[contenteditable="true"]').last().click();
        await page.keyboard.type(TEXT);
        await page.waitForTimeout(300);
        await page.getByText("Send", { exact: true }).last().click();
        await page.waitForTimeout(2000);

        const message = page.getByText(TEXT).last();
        await message.hover();
        const at = await cam.centre(message);
        const more = page.getByRole("button", { name: "More options" }).last();
        await page.waitForTimeout(800);
        const dots = await cam.centre(more);
        await cam.hold(0);
        await more.click();
        const item = page.getByRole("menuitem", { name: /Remind me/ });
        await item.waitFor();
        await page.waitForTimeout(800);
        const entry = await cam.centre(item);
        await cam.hold(T.menu, { fade: 0.15 });
        await item.click();
        const preset = page.getByText("Tomorrow morning").first();
        await preset.waitFor();
        await page.waitForTimeout(1200);
        const choice = await cam.centre(preset);
        await cam.hold(T.dialog, { fade: 0.25 });
        await preset.click();
        await page.waitForTimeout(2500);
        await page.mouse.move(700, 600);
        await cam.hold(T.set, { fade: 0.3 });

        const nav = page.getByText("Inbox", { exact: true }).first();
        console.log(cam.stage("fire.py"));
        await nav.click();
        await page.mouse.move(1270, 700);
        const card = page.getByText(/^Reminder for /).first();
        await card.waitFor();
        // Long enough for the pop-up to leave; a tooltip of the message left behind goes too.
        await page.waitForTimeout(9000);
        await page.evaluate(() => document.querySelectorAll("[role=tooltip]").forEach((e) => e.remove()));
        // The title's box is as wide as the row: take its left end, where the words are.
        const title = await card.boundingBox();
        const back = [title.x, title.y + title.height / 2];
        await cam.hold(T.inbox, { fade: 0.4 });
        return { at, dots, entry, choice, back, inbox: await cam.centre(nav) };
    },

    film({ at, dots, entry, choice, back, inbox }) {
        return {
            camera: inside([
                [0, at[0] + 200, at[1] - 80, 1.7],
                [1.0, at[0] + 200, at[1] - 80, 1.7],
                [1.7, entry[0], entry[1], 1.7],
                [2.1, entry[0], entry[1], 1.7],
                [2.8, 640, choice[1], 1.6],
                [4.4, 640, choice[1], 1.6],
                [5.4, back[0] + 190, back[1] + 100, 1.8],
                [8.9, back[0] + 170, back[1] + 90, 1.95],
            ]),
            cursor: [
                [0, at[0] + 120, at[1] + 10],
                [0.3, at[0] + 120, at[1] + 10],
                [1.05, ...dots],
                [1.4, ...dots],
                [2.0, ...entry],
                [2.5, ...entry],
                [3.2, ...choice],
                [3.9, ...choice],
                [4.8, ...inbox],
                [5.6, ...inbox],
                [6.6, back[0] + 180, back[1] + 40],
            ],
            presses: [],
            ripples: [1.15, 2.2, 3.4, 5.0],
            marks: [],
            captions: [
                { at: 0.25, out: 2.3, text: "Not *now?*", chip: true, y: 905 },
                { at: 2.7, out: 4.6, text: "Pick a *time.*", chip: true, y: 905 },
                { at: 5.5, text: "It comes *back.*", chip: true, y: 905 },
            ],
            end: { at: 7.0, line: "Make a message come back." },
        };
    },
};
