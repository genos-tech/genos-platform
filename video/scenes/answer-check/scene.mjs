// An answer you can check: a plain question to Genos AI, the answer with its source chips, and a
// press on one that opens the source. The answer is real, from the public demo, so each take is
// one billed question; `--render-only` shows the kept take again for free.
// Times are seconds on the film, places are page px of the window.
import { inside, ring } from "../../film/look.mjs";

const QUESTION = "What's blocking the homepage rebuild?";
const T = { type: [0.5, 2.3], sent: 2.8, answer: 3.4, chip: 6.3, open: 6.55 };

export default {
    public: "https://genosai.dev",
    ai: true,
    length: 11,
    posterAt: 5.4,

    async record(cam) {
        const { page } = cam;
        await page.getByText("Genos", { exact: true }).first().click();
        const box = page.getByPlaceholder(/press Enter to ask Genos/);
        // The demo's content is built and indexed after sign-in: search answers when it is.
        // Typing only searches; nothing is asked (or billed) until Enter.
        // Wait first: a search typed while the demo is still being built keeps its empty result,
        // so each try also uses its own words.
        await page.waitForTimeout(45_000);
        const hit = page.getByText("WR-9").first();
        const tries = ["homepage", "safari", "slow homepage", "mobile safari", "homepage load"];
        for (let i = 0; ; i++) {
            if (i === tries.length) throw new Error("The demo's search never answered");
            await box.click();
            await box.press("Control+a");
            await box.press("Backspace");
            await page.keyboard.type(tries[i], { delay: 80 });
            if (await hit.waitFor({ timeout: 25_000 }).then(() => true, () => false)) break;
        }
        await page.waitForTimeout(30_000);
        await box.press("Control+a");
        await box.press("Backspace");
        await page.waitForTimeout(1500);

        const field = await cam.centre(box);
        await cam.hold(0);
        await cam.type(QUESTION, T.type);
        await page.waitForTimeout(1500);
        await cam.hold(T.sent - 0.3, { fade: 0.15 });
        await page.keyboard.press("Enter");
        await page.waitForTimeout(1200);
        await cam.hold(T.sent, { fade: 0.2 });

        // Ready once a source chip is there and the page has stopped growing.
        const chips = page.locator(".MuiChip-root.MuiChip-variantSolid.MuiChip-colorPrimary");
        await chips.first().waitFor({ timeout: 180_000 });
        for (let last = "", same = 0; same < 4; await page.waitForTimeout(1500)) {
            const now = await page.locator("body").innerText();
            same = now === last ? same + 1 : 0;
            last = now;
        }
        const task = chips.filter({ hasText: /^Task / });
        const chip = (await task.count()) ? task.first() : chips.first();
        await chip.scrollIntoViewIfNeeded();
        await page.mouse.move(1270, 710);
        await page.waitForTimeout(1500);
        const boxes = await chips.evaluateAll((all) =>
            all.map((e) => e.getBoundingClientRect()).map((r) => [r.x, r.y, r.width, r.height])
        );
        const at = await cam.centre(chip);
        const name = await chip.innerText();
        console.log(`Chips: ${await chips.allInnerTexts()}; pressing: ${name}`);
        await cam.hold(T.answer, { fade: 0.35 });
        await chip.hover();
        await cam.hold(T.chip, { fade: 0.15 });
        await chip.click();
        await page.mouse.move(1270, 710);
        await page.waitForTimeout(6000);
        await cam.hold(T.open + 0.15, { fade: 0.35 });
        return { field, boxes, at };
    },

    film({ field, boxes, at }) {
        const top = Math.min(...boxes.map(([, y]) => y));
        const pressed = boxes.find(
            ([x, y, w, h]) => at[0] >= x && at[0] <= x + w && at[1] >= y && at[1] <= y + h
        );
        return {
            // The answer's column is centred on the box; the chips stay above the captions.
            camera: inside([
                [0, field[0], field[1] + 40, 1.4],
                [3.25, field[0], field[1] + 40, 1.4],
                [3.9, field[0], top - 25, 1.38],
                [4.6, field[0], top - 25, 1.38],
                [5.4, field[0], top - 20, 1.42],
                [6.45, field[0], top - 20, 1.42],
                // The opened task, from its title down to what blocks it.
                [7.3, 640, 415, 1.07],
                [10.9, 640, 418, 1.08],
            ]),
            cursor: [
                [0, field[0] + 330, field[1] + 90],
                [2.6, field[0] + 330, field[1] + 90],
                [3.6, field[0] + 390, top + 50],
                [4.9, field[0] + 390, top + 50],
                [5.9, ...at],
                [6.7, ...at],
                [7.6, 1240, 690],
            ],
            presses: [],
            ripples: [T.chip + 0.05],
            marks: [],
            rings: pressed ? [ring(pressed, 5.6, 6.5)] : [],
            captions: [
                { at: 0.25, out: 2.7, text: "Ask in *plain* *words.*", chip: true, y: 905 },
                { at: 3.5, out: 6.3, text: "See where it *comes* *from.*", chip: true, y: 905 },
                { at: 6.8, text: "Open the *source.*", chip: true, y: 925 },
            ],
            end: { at: 9.0, line: "Answers you can check." },
        };
    },
};
