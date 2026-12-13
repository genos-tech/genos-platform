import assert from "node:assert/strict";
import { test } from "node:test";
import { check, filter, seen } from "./recording.mjs";

test("shots keep the order of the recording and fill the film from 0", () => {
    const shot = (at, from, to) => ({ at, from, to, view: [0, 0, 1600] });
    check([shot(0, 1, 3), shot(2, 10)], 4);
    assert.throws(() => check([shot(1, 1)], 4), /starts at 0/);
    assert.throws(() => check([shot(0, 5, 8), shot(2, 7)], 4), /back in time/);
    assert.throws(() => check([shot(0, 1), shot(4, 2)], 4), /no time/);
    assert.throws(() => check([shot(0, 3, 3)], 4), /ends before/);
});

test("paint goes on before the crop, and the view is 16:9", () => {
    const f = filter({ view: [10, 20, 1600], paint: [[1, 2, 3, 4, "white"]] });
    assert.ok(f.indexOf("drawbox=x=1:y=2:w=3:h=4") < f.indexOf("crop=1600:900:10:20"));
});

test("a point of the recording is found on the film set", () => {
    assert.deepEqual(seen([900, 470], [100, 20, 1600]), [640, 360]);
});
