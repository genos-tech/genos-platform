// Turns a recorded session into footage: one picture of the film set per frame of film.
import fs from "node:fs";
import path from "node:path";
import { chromium } from "playwright-core";
import { footageSeconds } from "../lib/compose.mjs";
import { ease } from "../lib/ease.mjs";
import { ROOT, serve } from "../lib/stack.mjs";
import { FLOOR, lineEdges, lineY } from "./look.mjs";

export const FPS = 60;
/** What Claude Code says about the account of the person who films: never in a film. */
export const PRIVATE = /(weekly|usage|session|5-hour) limit|% of your|Claude (Max|Pro)\b/i;

/** [time, values...]: holds, then eases to the next key (as the camera in film/kit.js). */
export function keys(list, t) {
    if (t <= list[0][0]) return list[0].slice(1);
    for (let i = 1; i < list.length; i++)
        if (t <= list[i][0]) {
            const [a, b] = [list[i - 1], list[i]];
            const p = ease((t - a[0]) / (b[0] - a[0]));
            return a.slice(1).map((v, j) => v + (b[j + 1] - v) * p);
        }
    return list.at(-1).slice(1);
}

/**
 * The moment of the session that the film shows at `t`. `cuts` is [film time, session time] pairs
 * in order; `rate` (1 = real speed) is how fast the session runs after each. A cut skips waiting;
 * it never changes the order of events.
 */
export function sessionTime(cuts, t) {
    const i = Math.max(
        cuts.findLastIndex(([film]) => film <= t + 1e-9),
        0
    );
    const [film, at, rate = 1] = cuts[i];
    const end = cuts[i + 1]?.[1] ?? Infinity;
    return Math.min(at + Math.max(t - film, 0) * rate, end);
}

/** Cuts may skip, never go back. */
export function checkOrder(cuts) {
    cuts.forEach(([film, at], i) => {
        if (i && (film <= cuts[i - 1][0] || at < cuts[i - 1][1]))
            throw new Error(`Cut ${i} goes back in time: ${JSON.stringify(cuts)}`);
    });
}

/** Where a point of the app's window is on the film set, for the drawn cursor. */
export function onStage([px, py], [x, y, scale], { width, height }) {
    return [x + (px - width / 2) * scale, y + (py - height / 2) * scale];
}

/** The lines of the terminal that the picture shows, also in part, when it stands at `place`. */
export const inView = (lines, place) =>
    lines.filter((_, row) => {
        const y = lineY(lines.length, row, place);
        const [, , , opacity, above = 0, below = 0] = place;
        const { top, bottom } = lineEdges(lines.length, row);
        return opacity > 0 && y > -10 && y < FLOOR + 10 && bottom > above && top > below;
    });

export async function cut(scene, dir, length) {
    const fps = scene.fps ?? FPS;
    const take = JSON.parse(fs.readFileSync(path.join(dir, "session.json"), "utf8"));
    // `windows`: further terminals by name, each `{ tape, cuts, place }` on its own clock.
    const { cuts, terminal, app, phone, front = "app", windows = {} } = scene.edit(take);
    checkOrder(cuts);
    for (const w of Object.values(windows)) checkOrder(w.cuts);
    const tapes = Object.fromEntries(Object.entries(windows).map(([name, w]) => [name, w.tape]));
    // After `edit`: a film that takes its times from the take knows its length only now.
    const points = take.app.points;
    const seconds = length ?? footageSeconds({ length: scene.length, ...scene.film(points) });
    const raw = path.join(dir, "raw");
    fs.rmSync(raw, { recursive: true, force: true });
    fs.mkdirSync(raw, { recursive: true });

    const port = Number(process.env.VIDEO_PORT_BASE || 3480) + 5;
    const set = await serve(ROOT, port);
    const browser = await chromium.launch({ executablePath: process.env.CHROME_PATH });
    const files = [];
    try {
        const page = await browser.newPage({
            viewport: { width: 1280, height: 720 },
            deviceScaleFactor: 3,
        });
        await page.goto(`http://localhost:${port}/terminal/stage.html`);
        const size = await page.evaluate((a) => window.load(...a), [take.terminal, take.app.size, front, take.phone?.size, tapes]); // prettier-ignore
        const shots = `/${path.relative(ROOT, path.join(dir, "app"))}`;
        let last, name;
        for (let i = 0; i < Math.round(seconds * fps); i++) {
            const t = i / fps;
            const at = sessionTime(cuts, t);
            // A picture taken after `app.resize` brings its own size.
            const [, shot, itsSize] = take.app.shots.findLast(([s]) => s <= at) ?? [];
            const onPhone = phone && take.phone.shots.findLast(([s]) => s <= at)?.[1];
            const state = {
                at,
                shot: shot && `${shots}/${shot}`,
                size: itsSize ?? [take.app.size.width, take.app.size.height],
                terminal: keys(terminal, t),
                app: keys(app, t),
                ...(onPhone && {
                    phone: keys(phone, t),
                    phoneShot: `${shots}/${onPhone}`,
                }),
                windows: Object.fromEntries(
                    Object.entries(windows).map(([name, w]) => [
                        name,
                        { at: sessionTime(w.cuts, t), place: keys(w.place, t) },
                    ])
                ),
            };
            const printed = take.terminal.events.findLastIndex(([s]) => s <= at);
            const key = JSON.stringify([
                printed,
                shot,
                state.terminal,
                state.app,
                state.phone,
                state.phoneShot,
                // A window out of sight may go on without a new picture.
                Object.entries(state.windows).map(([name, { at, place }]) =>
                    place[3] > 0 ? [tapes[name].events.findLastIndex(([s]) => s <= at), place] : 0
                ),
            ]);
            if (key !== last) {
                name = `${String(i).padStart(5, "0")}.jpg`;
                const { text, theirs } = await page.evaluate((s) => window.draw(s), state); // lines
                const seen = [
                    ...inView(text, state.terminal),
                    ...Object.entries(theirs).flatMap(([name, lines]) => inView(lines, state.windows[name].place)), // prettier-ignore
                ];
                if (seen.some((line) => PRIVATE.test(line)))
                    throw new Error(`At ${t.toFixed(2)} s the terminal shows the account's usage`);
                await page.screenshot({ path: path.join(raw, name), type: "jpeg", quality: 95 });
                last = key;
            }
            files.push(name);
        }
        fs.writeFileSync(
            path.join(dir, "take.json"),
            JSON.stringify({ points: { ...points, size }, frames: [{ at: 0, fade: 0, files }] })
        );
    } finally {
        await browser.close();
        set.close();
        set.closeAllConnections();
    }
}
