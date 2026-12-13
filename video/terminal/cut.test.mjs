import assert from "node:assert/strict";
import test from "node:test";
import { checkOrder, keys, onStage, sessionTime } from "./cut.mjs";

const cuts = [
    [0, 10, 2],
    [3, 20, 0],
    [4, 50],
];

test("the film runs at the cut's speed and waits at the next cut", () => {
    assert.equal(sessionTime(cuts, 1), 12);
    assert.equal(sessionTime([[0, 10, 2], [6, 20]], 5.5), 20); // prettier-ignore
    assert.equal(sessionTime(cuts, 3.9), 20);
    assert.equal(sessionTime(cuts, 4.5), 50.5);
});

test("a cut may skip, never go back", () => {
    checkOrder(cuts);
    assert.throws(() => checkOrder([[0, 10], [1, 9]]), /back in time/); // prettier-ignore
});

test("windows hold, then ease to the next place", () => {
    const list = [
        [1, 0],
        [2, 10],
    ];
    assert.deepEqual([0, 1.5, 3].map((t) => keys(list, t)[0]), [0, 5, 10]); // prettier-ignore
});

test("a point of the app is found on the film set", () => {
    assert.deepEqual(onStage([450, 0], [100, 200, 0.5], { width: 900, height: 760 }), [100, 10]);
});
