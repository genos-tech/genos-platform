import assert from "node:assert/strict";
import { test } from "node:test";
import { vector } from "../stack/embed.mjs";

test("texts that share words are nearer than texts that do not", () => {
    const near = (a, b) => vector(a).reduce((sum, x, i) => sum + x * vector(b)[i], 0);
    const asked = "When do we launch billing?";
    assert.ok(near(asked, "We launch billing on January 15") > near(asked, "Book the demo room"));
    assert.equal(vector("").length, 1536);
});
