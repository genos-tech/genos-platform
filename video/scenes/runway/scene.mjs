// Runway: when the work ends, how far each task can slip, and one press to start a free one.
// Times are seconds on the finished film, places are page px of the 1280x720 window.
import { captionBand, inside } from "../../film/look.mjs";
import { openGraph } from "../../lib/graph.mjs";

const T = { slip: 2.5, start: 5.7, end: 7.4 };

export default {
    length: 9,
    today: "2026-12-14T09:00:00+09:00",
    posterAt: 3.8,

    async record(cam) {
        const { page } = cam;
        const graph = await openGraph(cam, "Runway", "stage.py");
        const headline = await graph
            .getByText(/^Finishes /)
            .first()
            .boundingBox();
        const button = graph
            .locator("[data-runway-row]")
            .filter({ hasText: "Support dashboard" })
            .getByRole("button", { name: /^Start/ });
        const start = await cam.centre(button);
        await cam.hold(0);
        await button.click();
        await page.mouse.move(640, 640);
        await page.waitForTimeout(2000);
        await cam.hold(T.start + 0.15, { fade: 0.35 });
        return { headline, start };
    },

    film({ headline, start: [sx, sy] }) {
        return {
            css: captionBand,
            camera: inside([
                [0, 360, 290, 1.9],
                [T.slip - 0.3, 372, 292, 1.96],
                [T.slip + 0.5, 590, 480, 1.13],
                [4.3, 591, 482, 1.145],
                [5.1, 640, 425, 1.07],
                [T.end + 0.8, 640, 425, 1.09],
            ]),
            cursor: [
                [0, 760, 590],
                [4.4, 1010, 590],
                [T.start - 0.2, sx, sy],
                [T.start + 0.5, sx, sy],
                [7.2, sx - 70, sy + 90],
            ],
            presses: [[T.start - 0.08, T.start + 0.1]],
            ripples: [T.start],
            marks: [
                {
                    x: headline.x,
                    y: headline.y + headline.height - 1,
                    width: headline.width,
                    in: 0.9,
                    out: T.slip - 0.4,
                },
            ],
            captions: [
                { at: 0.25, out: T.slip - 0.25, text: "When will it *finish?*" },
                { at: T.slip + 0.3, out: 4.45, text: "See what can *slip.*" },
                { at: 4.9, text: "Start what is *free.*" },
            ],
            end: { at: T.end, line: "What can slip, and what can't." },
        };
    },
};
