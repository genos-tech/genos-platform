// Write together: the visitor types in a shared note, a teammate types below at the same time and
// ticks a box. The note is shared through the app's share dialog; the teammate is a second
// signed-in person, so their caret and letters arrive over the live editing service.
// Times are seconds on the film, places are page px of the window.
import { teammate } from "../../lib/mate.mjs";
import { config } from "../../lib/stack.mjs";

const NOTE = "This week's priorities";
const T = { sam: [0.6, 2.5], bob: [3.1, 5.0], both: [5.8, 7.5], tick: 0.45 };

async function openNote(page) {
    await page.getByText("Notes", { exact: true }).first().click();
    await page.waitForTimeout(2000);
    await page.getByPlaceholder("Filter notes").fill("priorities");
    await page.waitForTimeout(2000);
    await page.getByText(NOTE).first().click();
    await page.waitForTimeout(4000);
}

/** Lets `who` type `text` over the frames where `share` runs from 0 to 1. */
function typist(who, text) {
    const letters = [...text];
    let done = 0;
    return async (share) => {
        const upTo = Math.round(Math.min(Math.max(share, 0), 1) * letters.length);
        if (upTo > done) await who.keyboard.type(letters.slice(done, upTo).join(""));
        done = Math.max(done, upTo);
    };
}

export default {
    length: 10,
    // "Edited just now" comes from the server's clock, so the app's day is the day of the take.
    today: new Date().toISOString(),
    posterAt: 6.9,

    async record(cam) {
        const { page } = cam;
        await openNote(page);
        // Share it with Bob as an editor (an invite starts as a viewer).
        await page.getByRole("button", { name: "More options" }).last().waitFor();
        await page.mouse.click(1255, 24);
        await page.getByRole("menuitem", { name: "Share…" }).click();
        const dialog = page.getByRole("dialog");
        await dialog
            .getByText("Bob Martinez")
            .locator("xpath=ancestor::*[.//button[contains(.,'Invite')]][1]")
            .getByRole("button", { name: /invite/i })
            .click();
        await dialog.getByRole("combobox").filter({ hasText: "Viewer" }).click();
        await page.getByRole("option", { name: "Editor" }).click();
        await page.waitForTimeout(1500);
        await dialog.getByRole("button", { name: "Done" }).click();

        // A short list in place of the demo's long text.
        const editor = page.locator('.bn-editor[contenteditable="true"]').last();
        await editor.click();
        await page.keyboard.press("Control+a");
        await page.keyboard.press("Control+a");
        await page.keyboard.press("Backspace");
        await page.waitForTimeout(800);
        await page.keyboard.type("## This week");
        await page.keyboard.press("Enter");
        await page.keyboard.type("[] Ship the signup page");
        await page.keyboard.press("Enter");
        await page.keyboard.type("Book the demo room");
        await page.keyboard.press("Enter");
        await page.waitForTimeout(1500);

        const bob = await teammate(cam, config(), "Bob");
        await openNote(bob);
        await bob.locator('.bn-editor[contenteditable="true"]').last().waitFor();
        await page.mouse.move(1200, 700);
        await page.waitForTimeout(3000);

        const wait = () => page.waitForTimeout(70); // for the other person's letters to arrive
        await cam.hold(0);
        const first = typist(page, "Write the release note");
        await cam.film(T.sam, async (p) => {
            await first(p);
            await wait();
        });

        // The editor takes a moment to move its caret to a click.
        await bob.getByText("Write the release note").click();
        await bob.waitForTimeout(400);
        await bob.keyboard.press("End");
        await bob.waitForTimeout(200);
        await bob.keyboard.press("Enter");
        await bob.waitForTimeout(200);
        const second = typist(bob, "Check it on a phone");
        await cam.film(T.bob, async (p) => {
            await second(p);
            await wait();
        });

        await page.keyboard.press("End");
        await page.keyboard.press("Enter");
        const third = typist(page, "Tell the team");
        // Bob ticks the first box of the list, part of the way through Sam's line.
        const box = bob.locator('.bn-editor input[type="checkbox"]').first();
        let ticked = false;
        await cam.film(T.both, async (p) => {
            await third(p);
            if (!ticked && p >= T.tick) {
                ticked = true;
                await box.click();
            }
            await wait();
        });
        await page.waitForTimeout(1200);
        const lines = (await page.locator(".bn-editor").last().innerText()).split("\n").filter(Boolean);
        const at = (text) => lines.indexOf(text);
        if (at("Check it on a phone") < at("Write the release note"))
            throw new Error(`Bob's line is in the wrong place: ${lines.join(" | ")}`);
        await cam.hold(7.7, { fade: 0.15 });
        if (!(await page.locator('.bn-editor input[type="checkbox"]').first().isChecked()))
            throw new Error("Bob's tick did not arrive");
        return {};
    },

    film() {
        return {
            camera: [
                [0, 806, 270, 1.35],
                [0.5, 806, 270, 1.35],
                [1.4, 650, 240, 2.3],
                [7.9, 652, 236, 2.38],
            ],
            // Nobody points at anything: the carets are the actors.
            cursor: [[0, -200, -200]],
            presses: [],
            ripples: [],
            marks: [],
            captions: [
                { at: 0.25, out: 2.65, text: "Write a *note.*", chip: true, y: 905 },
                { at: 3.0, out: 5.45, text: "Others *join* *in.*", chip: true, y: 905 },
                { at: 5.8, text: "At the *same* *time.*", chip: true, y: 905 },
            ],
            end: { at: 8.0, line: "Notes everyone edits at once." },
        };
    },
};
