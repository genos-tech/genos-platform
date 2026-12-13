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

    async open(cfg, { width, height }) {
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
        this.page = await context.newPage();
        // A fresh demo workspace for every take.
        await this.page.goto(`${cfg.web}/signin?lang=en`);
        await this.page.getByRole("button", { name: /demo/i }).first().click();
        await this.page.waitForURL((u) => !/signin/.test(String(u)), { timeout: 180_000 });
        await this.page.waitForTimeout(5000);
        return this.page;
    }

    async shot() {
        const at = this.clock();
        const name = `${String(this.shots.length).padStart(5, "0")}.jpg`;
        await this.page.screenshot({ path: path.join(this.dir, name), type: "jpeg", quality: 94 });
        this.shots.push([at, name]);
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
