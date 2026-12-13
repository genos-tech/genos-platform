// Films a scene: every frame is the real app, painted, then photographed at 3x (4K for a
// 1280x720 window). `cam` is what a scene's `record` drives.
import fs from "node:fs";
import path from "node:path";
import { chromium } from "playwright-core";
import { ease } from "./ease.mjs";
import { djangoShell, resetLimits } from "./stack.mjs";

export async function record(cfg, scene, sceneDir, dir) {
    const raw = path.join(dir, "raw");
    // A take that fails leaves none behind for --render-only to pick up.
    fs.rmSync(path.join(dir, "take.json"), { force: true });
    fs.rmSync(raw, { recursive: true, force: true });
    fs.mkdirSync(raw, { recursive: true });
    // A `public` scene films the public demo as a visitor: no local stack to reach into.
    const open = scene.public ? new URL(cfg.web).hostname : null;
    if (!open) resetLimits(cfg);
    let aiCalls = 0;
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
        // Nothing but the filmed site is reachable: the local stack, or the public demo with the
        // bot check its own pages load.
        const reachable = (host) =>
            open
                ? host === open ||
                  host.endsWith(`.${open}`) ||
                  host.endsWith("challenges.cloudflare.com")
                : host === "localhost";
        await context.route(
            (url) => /^https?:$/.test(url.protocol) && !reachable(url.hostname),
            (route) => route.abort()
        );
        const page = await context.newPage();
        // Each question to Genos AI is billed, so the take says how many it made.
        page.on("request", (r) => {
            if (r.method() === "POST" && /\/agent\/(ask|decide)\/$/.test(new URL(r.url()).pathname))
                aiCalls++;
        });
        // What the app could not do: a toast about it would end up in the film.
        page.on("response", (r) => {
            if (r.status() >= 400)
                console.warn(`${r.status()} ${r.request().method()} ${r.url()}`);
        });
        page.on("requestfailed", (r) =>
            console.warn(`failed ${r.url()} ${r.failure()?.errorText}`)
        );
        // The app's "today" is the scene's date, so dates on screen never age. The public demo
        // keeps the real clock, as for any visitor.
        if (!open) await page.clock.setSystemTime(new Date(scene.today));
        // The app renews its token by timer. Seen from a scene's date that wait can pass what a
        // timer holds (24 days), and it would then fire at once, over and over. Added after the
        // clock, whose own setTimeout this has to wrap.
        await page.addInitScript(() => {
            const later = window.setTimeout.bind(window);
            window.setTimeout = (fn, ms, ...rest) =>
                later(fn, Math.min(ms ?? 0, 2 ** 31 - 1), ...rest);
        });

        // A fresh demo workspace for every take.
        await page.goto(`${cfg.web}/signin?lang=${(scene.locale ?? "en-US").slice(0, 2)}`);
        await page
            .getByRole("button", { name: /demo|デモ/i })
            .first()
            .click();
        await page.waitForURL((u) => !/signin/.test(String(u)), { timeout: 180_000 });
        await page.waitForTimeout(5000);
        // The public site asks about analytics: a film is not a visit to count.
        if (open) await page.getByRole("button", { name: /^(Reject|拒否)/ }).click();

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
        const fps = scene.fps ?? 60;
        let end = -1; // when the last filmed picture starts to hold
        const add = (at, fade, files) => {
            if (at <= end) throw new Error(`Film in time order: ${at}s comes after ${end}s`);
            end = at + (files.length - 1) / fps;
            frames.push({ at, fade, files });
        };
        const cam = {
            page,
            web: cfg.web,
            fps,
            /** Runs a Python file of the scene in the demo api's Django shell (local stack only). */
            stage(file) {
                if (open) throw new Error("The public demo has no shell to stage in");
                return djangoShell(cfg, path.join(sceneDir, file));
            },
            /** Photographs the app now; the picture shows from `at` seconds, fading in over `fade`. */
            async hold(at, { fade = 0 } = {}) {
                add(at, fade, [await shot()]);
            },
            /** One picture per frame between the two times: `step(p, i)` moves the app on (p is the
             * frame's share of the way, 0..1; i counts from 1) and the result is photographed. */
            async film([from, to], step) {
                const n = Math.round((to - from) * fps);
                const files = [];
                for (let i = 1; i <= n; i++) {
                    await step(i / n, i);
                    await paint();
                    files.push(await shot());
                }
                add(from + 1 / fps, 0, files);
            },
            /** Drags with the mouse from one point to another between the two times, filming it. */
            async drag([x0, y0], [x1, y1], times) {
                await page.mouse.move(x0, y0);
                await page.mouse.down();
                await cam.film(times, (share) => {
                    const p = ease(share);
                    return page.mouse.move(x0 + (x1 - x0) * p, y0 + (y1 - y0) * p);
                });
                await page.mouse.up();
            },
            /** Types the text evenly between the two times, filming it. */
            async type(text, times) {
                const letters = [...text];
                let done = 0;
                await cam.film(times, async (share) => {
                    const upTo = Math.round(share * letters.length);
                    if (upTo > done) await page.keyboard.type(letters.slice(done, upTo).join(""));
                    done = upTo;
                });
            },
            /** The middle of an element, in page px. */
            async centre(locator) {
                const r = await locator.boundingBox();
                if (!r) throw new Error(`Not visible: ${locator}`);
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
        if (aiCalls) console.log(`AI calls in this take: ${aiCalls}`);
        await browser.close();
    }
}
