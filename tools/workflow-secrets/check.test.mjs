import assert from "node:assert/strict";
import test from "node:test";
import { violations } from "./check.mjs";

const list = { KEY: { workflow: "a.yml", environment: "only-main" } };
const good = "jobs:\n  x:\n    environment: only-main\n    env:\n      K: ${{ secrets.KEY }}\n";

test("a listed secret in its workflow and environment is fine", () => {
    assert.deepEqual(violations({ "a.yml": good, "b.yml": "env:\n  T: ${{ secrets.GITHUB_TOKEN }}\n" }, list), []);
});

test("anything else is named", () => {
    const first = (workflows, allowlist = list) => violations(workflows, allowlist)[0] ?? "";
    assert.match(first({ "a.yml": good.replace("secrets.KEY", "secrets.OTHER") }), /OTHER is not on the list/);
    assert.match(first({ "b.yml": good }), /not on the list for this workflow/);
    assert.match(first({ "a.yml": good.replace("    environment", "    # environment") }), /needs "environment: only-main"/);
    assert.match(first({ "a.yml": "jobs:\n" }), /no workflow uses it/);
    for (const all of ["secrets: inherit", "${{ toJSON(secrets) }}", "${{ secrets['KEY'] }}"]) assert.match(first({ "a.yml": all }), /name each secret/);
});
