// The Genos side of a session: the real app in a browser, photographed while the session runs.
import fs from "node:fs";
import path from "node:path";
import { chromium } from "playwright-core";

export class AppCamera {
    constructor(dir, clock) {
        this.dir = path.join(dir, "app");
        fs.rmSync(this.dir, { recursive: true, force: true });
        fs.mkdirSync(this.dir, { recursive: true });
        this.clock = clock;
        this.shots = [];
        this.points = {};
    }

    /** The signed-in demo workspace, or with `demo: false` the sign-up page of a new visitor. */
    async open(cfg, { width, height }, { demo = true } = {}) {
        this.browser = await chromium.launch({ executablePath: process.env.CHROME_PATH });
        const context = await this.browser.newContext({
            viewport: { width, height },
            deviceScaleFactor: 2.5,
            locale: "en-US",
            timezoneId: "Asia/Tokyo",
            colorScheme: "light",
        });
        await context.addInitScript(() => {
            Object.defineProperty(Notification, "permission", { get: () => "granted" });
        });
        // Nothing but the local stack is reachable from the filmed app.
        await context.route(
            (url) => /^https?:$/.test(url.protocol) && url.hostname !== "localhost",
            (route) => route.abort()
        );
        // As in lib/record.mjs: the local token outlives what a timer holds, and its renewal would
        // then fire without end and cost the app its live updates.
        await context.addInitScript(() => {
            const later = window.setTimeout.bind(window);
            window.setTimeout = (fn, ms, ...rest) =>
                later(fn, Math.min(ms ?? 0, 2 ** 31 - 1), ...rest);
        });
        // A person's browser lets a Copy button work; a headless one refuses, and the page says so.
        await context.grantPermissions(["clipboard-read", "clipboard-write"], { origin: cfg.web });
        this.page = await context.newPage();
        if (!demo) {
            await this.page.goto(`${cfg.web}/signup?lang=en`);
            await this.page.getByPlaceholder("Enter your name").waitFor();
            return this.page;
        }
        // A fresh demo workspace for every take.
        await this.page.goto(`${cfg.web}/signin?lang=en`);
        await this.page.getByRole("button", { name: /demo/i }).first().click();
        await this.page.waitForURL((u) => !/signin/.test(String(u)), { timeout: 180_000 });
        await this.page.waitForTimeout(5000);
        return this.page;
    }

    /** Another size of the window from here on, so that a narrow part of the page can stand large. */
    async resize(width, height) {
        await this.page.setViewportSize({ width, height });
        this.size = [width, height];
    }

    async shot() {
        const at = this.clock();
        const name = `${String(this.shots.length).padStart(5, "0")}.jpg`;
        await this.page.screenshot({ path: path.join(this.dir, name), type: "jpeg", quality: 94 });
        this.shots.push(this.size ? [at, name, this.size] : [at, name]);
    }

    /** Scrolls what is under the mouse in small steps, a picture each: the film sets the speed. */
    async scroll(pixels, { page = this.page, step = 6, shot = () => this.shot() } = {}) {
        for (let done = 0; done < pixels; done += step) {
            await page.mouse.wheel(0, step);
            await page.waitForTimeout(20);
            await shot();
        }
    }

    /** The page at `url` as the same person sees it on a phone, scrolled by `pixels`. `mark` names
     * the moments, as in the session. */
    async phone(url, mark, pixels, { width, height } = { width: 390, height: 800 }) {
        const context = await this.browser.newContext({
            viewport: { width, height },
            deviceScaleFactor: 3,
            isMobile: true,
            hasTouch: true,
            locale: "en-US",
            timezoneId: "Asia/Tokyo",
            colorScheme: "light",
            storageState: await this.page.context().storageState(),
        });
        await context.route(
            (url) => /^https?:$/.test(url.protocol) && url.hostname !== "localhost",
            (route) => route.abort()
        );
        const page = await context.newPage();
        await page.goto(url);
        await page.waitForTimeout(9000);
        this.phoneSize = { width, height };
        this.phoneShots = [];
        const shot = async () => {
            const at = this.clock();
            const name = `phone-${String(this.phoneShots.length).padStart(4, "0")}.jpg`;
            await page.screenshot({ path: path.join(this.dir, name), type: "jpeg", quality: 94 });
            this.phoneShots.push([at, name]);
        };
        mark("phone");
        await shot();
        await page.mouse.move(width / 2, height / 2);
        await this.scroll(pixels, { page, shot, step: 7 });
        mark("phoneRead");
        // The phone renewed the shared sign-in: without its cookies the first window is signed out.
        await this.page.context().addCookies(await context.cookies());
        await context.close();
    }

    /** Photographs the app again and again until `stop`. */
    roll() {
        this.rolling = true;
        this.loop = (async () => {
            while (this.rolling) {
                await this.shot().catch(() => {});
                await new Promise((r) => setTimeout(r, 40));
            }
        })();
    }

    async stop() {
        this.rolling = false;
        await this.loop;
    }

    /** Remembers where something is, for the drawn cursor: app window px. */
    async point(name, locator) {
        const r = await locator.boundingBox();
        this.points[name] = [r.x + r.width / 2, r.y + r.height / 2];
        return this.points[name];
    }

    async close() {
        await this.browser.close();
    }
}
