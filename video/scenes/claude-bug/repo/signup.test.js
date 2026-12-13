import assert from "node:assert/strict";
import test from "node:test";
import { readSignup } from "./signup.js";

test("an empty address is refused", () => {
    assert.deepEqual(readSignup({ email: "  " }), { error: "Enter your email address." });
});

test("an address is stored in lower case", () => {
    assert.deepEqual(readSignup({ email: " Mia@Example.com" }), { address: "mia@example.com" });
});
