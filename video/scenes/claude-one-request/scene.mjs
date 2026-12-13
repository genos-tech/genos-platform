// One request in claude.ai, cut from a screen recording of a real session on genosai.dev with the
// sample account. Claude found the decision that was already there and added to it, and the words
// say no more than that. The views leave out the browser and the marks of the extension that drove
// the take; `paint` covers its pointer on empty background, and Claude's usage line.
import { framed, framedCamera } from "../../film/look.mjs";

const TYPE = [1000, 740, 1480];
const CHAT = [900, 548, 1660];
const NOTE = [1017, 480, 2297];
const PAGE = "0x171717";
const pointer = [1540, 1150, 280, 160, PAGE];

export default {
    length: 13,
    posterAt: 8.6,
    shots: [
        { at: 0, from: 391.6, view: TYPE, paint: [[1540, 1160, 190, 120, "0x2a2a2a"]] },
        { at: 1.2, from: 394.6, to: 395.8, view: CHAT, paint: [pointer], fade: 0.2 },
        { at: 2.4, from: 414, to: 418, speed: 2, view: CHAT, fade: 0.2 },
        { at: 4.4, from: 432, view: CHAT, paint: [[960, 1335, 1360, 66, PAGE]], fade: 0.25 },
        { at: 7.4, from: 500, view: NOTE, fade: 0.3 },
    ],
    film: () => ({
        css: framed,
        camera: framedCamera,
        cursor: [[0, 1500, 800]],
        captions: [
            { at: 0.2, out: 2.2, chip: true, text: "Tell *Claude*" },
            { at: 2.45, out: 4.9, chip: true, text: "Claude *finds* the decision" },
            { at: 5.15, out: 7.2, chip: true, text: "and keeps it *up* *to* *date*" },
            { at: 7.55, out: 9.75, chip: true, text: "Open it *any* *time*" },
        ],
        end: { at: 10.2, line: "Decided in Claude. Kept in Genos." },
    }),
};
