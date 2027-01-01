import assert from "node:assert/strict";
import test from "node:test";
import { emailProblem } from "./signup.js";

test("takes an ordinary address", () => {
    assert.equal(emailProblem("mia@example.com"), null);
});

test("refuses an address without a domain", () => {
    assert.ok(emailProblem("mia@"));
});
