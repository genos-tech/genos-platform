import assert from "node:assert/strict";
import { test } from "node:test";
import { inside } from "../film/look.mjs";
import { words } from "./compose.mjs";

test("the camera stays in the window, and goes below it only behind the caption band", () => {
    const [[, x, y]] = inside([[0, 1280, 0, 2]]);
    assert.equal(x, 960); // the frame is 640 wide and ends at 1280
    assert.equal(y, 180); // and 360 high, from the top
    const [[, , low]] = inside([[0, 640, 900, 2]]);
    assert.ok(low - 180 + 360 * 0.81 <= 720.001); // what the band leaves free ends with the window
});

test("a caption keeps its line break", () => {
    const [first, second] = words("Who *does?*\nYou").split("<br>");
    assert.match(first, /Who/);
    assert.match(second, /You/);
});
