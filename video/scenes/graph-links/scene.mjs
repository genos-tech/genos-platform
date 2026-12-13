// Graph: a line drawn from one task to another, and the second one turns Blocked by itself.
// Times are seconds on the finished film, places are page px of the 1280x720 window.
import { captionBand } from "../../film/look.mjs";
import { openGraph } from "../../lib/graph.mjs";

const T = { press: 0.9, from: 1.0, to: 2.5, drop: 2.7, back: 4.7, end: 6.5 };

export default {
    length: 8.2,
    today: "2026-12-14T09:00:00+09:00",
    posterAt: 3.8,

    async record(cam) {
        const { page } = cam;
        const graph = await openGraph(cam, "Graph", "../runway/stage.py");
        const card = (title) => graph.locator(".react-flow__node").filter({ hasText: title });
        const from = await cam.centre(
            card("Agree on the plans").locator(".react-flow__handle-right"),
        );
        const blocked = card("Support dashboard");
        const to = await cam.centre(blocked.locator(".react-flow__handle-left"));
        const box = await blocked.boundingBox();

        await cam.hold(0);
        await cam.drag(from, to, [T.from, T.to]);
        // Off the cards, or the graph keeps the others dimmed.
        await page.mouse.move(150, 300);
        await page.waitForTimeout(2500);
        await cam.hold(T.drop, { fade: 0.35 });
        return { from, to, box };
    },

    film({ from, to, box }) {
        const mid = (from[0] + to[0]) / 2;
        const cx = box.x + box.width / 2;
        return {
            // A taller band than usual: the dialog's lower edge would show through the thin part.
            css: `${captionBand}#stage::after { height: 460px; }`,
            camera: [
                [0, mid + 20, 600, 1.72],
                [T.drop, mid + 28, 601, 1.77],
                [3.5, cx + 10, box.y + 85, 2.1],
                [T.back - 0.2, cx + 12, box.y + 87, 2.16],
                [T.back + 0.7, 640, 515, 0.95],
                [T.end + 0.8, 640, 515, 0.96],
            ],
            cursor: [
                [0, from[0] - 90, from[1] + 110],
                [T.press - 0.1, ...from],
                [T.from, ...from],
                [T.to, ...to],
                [T.drop, ...to],
                [3.5, to[0] - 40, to[1] + 70],
            ],
            presses: [[T.press, T.drop]],
            ripples: [T.press],
            captions: [
                { at: 0.2, out: 2.45, text: "Link *two* *tasks.*" },
                { at: 3.0, out: T.back - 0.15, text: "Genos marks the *wait.*" },
                { at: T.back + 0.35, text: "See what *waits* on what." },
            ],
            end: { at: T.end, line: "See what waits on what." },
        };
    },
};
