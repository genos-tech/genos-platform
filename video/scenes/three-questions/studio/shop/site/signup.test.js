import assert from "node:assert/strict";
import test from "node:test";
import { nameProblem } from "./signup.js";

test("takes an ordinary name", () => {
    assert.equal(nameProblem("Mia"), null);
});

test("refuses an empty name", () => {
    assert.ok(nameProblem(" "));
});
