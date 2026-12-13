// Films a scene: every frame is the real app, painted, then photographed at 3x (4K for a
// 1280x720 window). `cam` is what a scene's `record` drives.
import fs from "node:fs";
import path from "node:path";
import { chromium } from "playwright-core";
import { ease } from "./ease.mjs";
import { djangoShell } from "./stack.mjs";

export async function record(cfg, scene, sceneDir, dir) {
    const raw = path.join(dir, "raw");
    fs.rmSync(raw, { recursive: true, force: true });
    fs.mkdirSync(raw, { recursive: true });
    const browser = await chromium.launch({ executablePath: process.env.CHROME_PATH });
    try {
        const context = await browser.newContext({
            viewport: scene.window ?? { width: 1280, height: 720 },
            deviceScaleFactor: 3,
            locale: scene.locale ?? "en-US",
            timezoneId: scene.timezone ?? "Asia/Tokyo",
            colorScheme: "light",
        });
        await context.addInitScript(() => {
            Object.defineProperty(Notification, "permission", { get: () => "granted" });
        });
        const page = await context.newPage();
        // The app's "today" is the scene's date, so dates on screen never age.
        await page.clock.setSystemTime(new Date(scene.today));

        // A fresh demo workspace for every take.
        await page.goto(`${cfg.web}/signin?lang=${(scene.locale ?? "en-US").slice(0, 2)}`);
        await page
            .getByRole("button", { name: /demo|デモ/i })
            .first()
            .click();
        await page.waitForURL((u) => !/signin/.test(String(u)), { timeout: 180_000 });
        await page.waitForTimeout(5000);

        const frames = [];
        let shots = 0;
        const shot = async () => {
            const name = `${String(shots++).padStart(4, "0")}.jpg`;
            await page.screenshot({ path: path.join(raw, name), type: "jpeg", quality: 95 });
            return name;
        };
        const paint = () =>
            page.evaluate(
                () => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))
            );
        const cam = {
            page,
            web: cfg.web,
            fps: scene.fps ?? 60,
            /** Runs a Python file of the scene in the demo api's Django shell. */
            stage: (file) => djangoShell(cfg, path.join(sceneDir, file)),
            /** Photographs the app now; the picture shows from `at` seconds, fading in over `fade`. */
            async hold(at, { fade = 0 } = {}) {
                frames.push({ at, fade, files: [await shot()] });
            },
            /** Drags with the mouse from one point to another between the two times, filming it. */
            async drag([x0, y0], [x1, y1], [from, to]) {
                await page.mouse.move(x0, y0);
                await page.mouse.down();
                const files = [];
                const n = Math.round((to - from) * this.fps);
                for (let i = 1; i <= n; i++) {
                    const p = ease(i / n);
                    await page.mouse.move(x0 + (x1 - x0) * p, y0 + (y1 - y0) * p);
                    await paint();
                    files.push(await shot());
                }
                frames.push({ at: from + 1 / this.fps, fade: 0, files });
                await page.mouse.up();
            },
            /** The middle of an element, in page px. */
            async centre(locator) {
                const r = await locator.boundingBox();
                return [r.x + r.width / 2, r.y + r.height / 2];
            },
        };
        let points;
        try {
            points = await scene.record(cam);
        } catch (error) {
            // What the app looked like when the scene could not go on.
            await page.screenshot({ path: path.join(dir, "failed.png") }).catch(() => {});
            console.error(`Scene failed. Screenshot: ${path.join(dir, "failed.png")}`);
            throw error;
        }
        fs.writeFileSync(path.join(dir, "take.json"), JSON.stringify({ points, frames }, null, 1));
    } finally {
        await browser.close();
    }
}
