import assert from "node:assert/strict";
import { test } from "node:test";
import { LOOP, ORDER, above, film } from "../hero/film.mjs";
import { html } from "./compose.mjs";
import { mix } from "./sound.mjs";
import { twins } from "../scenes/three-questions/scene.mjs";

test("the hero is 70 s, every part starts on the beat and the end card is on the last", () => {
    for (const order of [ORDER, [...ORDER].reverse()]) {
        const { parts, length, clicks } = film(order);
        assert.equal(length, 70);
        assert.ok(parts.every((p) => p.start % 2 === 0));
        assert.equal(parts.filter((p) => p.id.endsWith("-end")).length, 1);
        assert.ok(clicks.every((t, i) => t < 64 && (!i || t > clicks[i - 1])));
    }
    assert.ok(LOOP.every(([from, to]) => from < to && to <= 64));
});

test("the camera keeps the picture above the band inside the page", () => {
    const [[, x, y, zoom]] = above([[0, 0, 0, 2]]);
    assert.deepEqual([x, y, zoom], [320, 180, 2]);
    const [[, , low]] = above([[0, 640, 900, 1]], 574);
    assert.equal(low + (861 - 540) / 1.5, 574);
});

test("a badge names a window, on the film or on the page", () => {
    const page = html({
        length: 4,
        window: { width: 1280, height: 720 },
        badges: [
            { mark: "claude", text: "Claude", right: 100, y: 764, in: 0, out: 2 },
            { text: "You", world: true, x: 10, y: 20, in: 1, out: 4 },
        ],
    });
    assert.match(page, /class="badge" style="right:100px;top:764px"><img src="assets\/claude.png"/);
    assert.match(page, /class="badge small ink" style="left:10px;top:20px">You/);
});

test("every press has its click in the sound", () => {
    const filter = mix([2, 4.5], 60);
    assert.match(filter, /adelay=2000:all=1\[c0\]/);
    assert.match(filter, /adelay=4500:all=1\[c1\]/);
    assert.equal(filter.match(/channel_layouts=stereo/g).length, 3);
    assert.match(filter, /\[m\]\[c0\]\[c1\]amix=inputs=3/);
});

test("a take stops when two rows of the list read as the same work", () => {
    const one = 'Sign-up form refuses short names such as "Bo"';
    const film = [one, "Compare three box suppliers", "Spring launch: twelve new pots", "Make the twelve new pots", "Photograph the twelve pots", "Price the pots and prepare the shop listings"]; // prettier-ignore
    assert.equal(twins(film), null);
    // Both were filed in real takes.
    for (const two of ["Sign-up form refuses short names like Bo", 'Sign-up form refuses the name "Bo"'])
        assert.deepEqual(twins([...film, two]), [one, two]); // prettier-ignore
});
