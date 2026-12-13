// A second person in the filmed team: a teammate of the demo visitor, signed in through the
// app's own form in a browser context of their own. Used off camera, so that what they do
// reaches the filmed page the way it does for real users.
import { resetLimits } from "./stack.mjs";

/** `view` replaces parts of the window, for a teammate who is filmed too. */
export async function teammate(cam, cfg, first, view = {}) {
    const staged = cam.stage("../../people/teammates.py");
    const found = new RegExp(`MATE ${first} (\\S+)`).exec(staged);
    const team = /TEAM (.+)/.exec(staged)?.[1].trim();
    if (!found || !team) throw new Error(`No teammate called ${first}:\n${staged}`);
    const context = await cam.page
        .context()
        .browser()
        .newContext({ viewport: { width: 1280, height: 720 }, locale: "en-US", ...view });
    await context.route(
        (url) => /^https?:$/.test(url.protocol) && url.hostname !== "localhost",
        (route) => route.abort(),
    );
    // As on the filmed page (record.mjs): the demo's long-lived token must not overflow the
    // app's renewal timer.
    await context.addInitScript(() => {
        const later = window.setTimeout.bind(window);
        window.setTimeout = (fn, ms, ...rest) => later(fn, Math.min(ms ?? 0, 2 ** 31 - 1), ...rest);
    });
    const page = await context.newPage();
    resetLimits(cfg);
    await page.goto(`${cam.web}/signin?lang=en`);
    await page.locator('input[type="email"], input[name="email"]').first().fill(found[1]);
    await page.locator('input[type="password"]').first().fill("local-film-only");
    await page.keyboard.press("Enter");
    await page.getByText(team, { exact: true }).first().click();
    await page.waitForTimeout(5000);
    return page;
}
