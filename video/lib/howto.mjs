// The director of a how-to clip: each action on the app also writes down where the drawn cursor,
// the click ripple and the camera go, so a scene is the list of steps and their times. How-to
// clips carry numbered step pills and no end card: they end on their result.
import { resetLimits } from "./stack.mjs";

const W = 1280;
const H = 720;
const SETTLE = 0.12; // seconds between a click and the picture of what it did

/** Holds a camera frame inside the app window, so that no backdrop shows. */
export const frame = (x, y, zoom) => {
    const clamp = (v, half, size) => Math.round(Math.min(Math.max(v, half), size - half));
    return [clamp(x, W / 2 / zoom, W), clamp(y, H / 2 / zoom, H), zoom];
};

export function director(cam) {
    const { page } = cam;
    const track = { camera: [], cursor: [], presses: [], ripples: [], marks: [], captions: [] };
    const wait = (ms = 900) => page.waitForTimeout(ms);
    let at = [640, 400];

    const d = {
        track,
        wait,
        /** The camera is on this place (page px or a locator) from `t` seconds. */
        async look(t, place, zoom) {
            const [x, y] = Array.isArray(place) ? place : await cam.centre(place);
            track.camera.push([t, ...frame(x, y, zoom)]);
        },
        /** The cursor is at this place at `t` seconds, without clicking. */
        async point(t, place) {
            at = Array.isArray(place) ? place : await cam.centre(place);
            track.cursor.push([t, ...at]);
        },
        /** A numbered step, on screen from `from` to `to`. */
        step(step, text, from, to, more = {}) {
            track.captions.push({ step, text, at: from, out: to, ...more });
        },
        /** A pill without a number: whose screen this is, or what came of it. */
        tag(text, from, to, more = {}) {
            track.captions.push({ tag: true, text, at: from, out: to, ...more });
        },
        hold: (t, fade = 0) => cam.hold(t, { fade }),
        /** Moves the cursor there by `t`, clicks, waits for the app and photographs the result. */
        async click(
            t,
            locator,
            { travel = 0.5, settle = 900, fade = 0.15, shot = true, away } = {},
        ) {
            const to = await cam.centre(locator);
            track.cursor.push([Math.max(t - travel, 0), ...at], [t, ...to]);
            at = to;
            track.ripples.push(t);
            track.presses.push([t - 0.06, t + 0.1]);
            await locator.click();
            // Off whatever would answer the resting mouse with a tooltip.
            if (away) await page.mouse.move(...away);
            await wait(settle);
            if (shot) await cam.hold(t + SETTLE, { fade });
        },
        /** Types into the field that has the focus, key by key. */
        type: (text, times) => cam.type(text, times),
        /** The page changes by itself (another screen, another person): wait, then fade to it. */
        async turn(t, { settle = 900, fade = 0.3 } = {}) {
            await wait(settle);
            await cam.hold(t, { fade });
        },
    };
    return d;
}

/** What a how-to scene's `film` returns: the director's notes, a wide view if it gave none, and
 * no end card. */
export const howto = (points) => ({
    ...points,
    camera: points.camera.length ? points.camera : [[0, 640, 360, 1]],
    cursor: points.cursor.length ? points.cursor : [[0, 640, 400]],
});

/** Signs the filmed page out and in again as another local person, through the app's own form.
 * `password` belongs to a row that a scene's stage.py made in the throwaway database. */
export async function signInAs(cam, cfg, email, password, team) {
    const { page } = cam;
    await page.context().clearCookies();
    await page.evaluate(() => {
        localStorage.clear();
        sessionStorage.clear();
    });
    resetLimits(cfg);
    await page.goto(`${cam.web}/signin?lang=en`);
    await page.locator('input[type="email"], input[name="email"]').first().fill(email);
    await page.locator('input[type="password"]').first().fill(password);
    await page.keyboard.press("Enter");
    await page.getByText(team, { exact: true }).first().click();
    await page.waitForTimeout(5000);
}
