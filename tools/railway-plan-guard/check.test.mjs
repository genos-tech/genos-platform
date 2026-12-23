import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { problems } from "./check.mjs";

const plan = (...changes) => ({ ok: true, changeSet: { changes } });
const harmless = {
    summary: "Update frontend deploy.restartPolicyType",
    kind: "resource.update",
    details: ['deploy.restartPolicyType (null → "ON_FAILURE")'],
};

test("harmless updates pass", () => {
    assert.deepEqual(problems(plan(harmless)), []);
});

test("switching backups off is reported (the MIP-2769 plan)", () => {
    const summary =
        "Update backend-django volumeAttachments.backend-django-volume.backupSchedules";
    const change = {
        summary,
        kind: "resource.update",
        details: [
            'volumeAttachments.backend-django-volume.backupSchedules (["DAILY","WEEKLY"] → null)',
        ],
    };
    assert.deepEqual(problems(plan(harmless, change)), [summary]);
});

test("a delete is reported", () => {
    const change = { summary: "Delete service frontend", kind: "resource.delete" };
    assert.deepEqual(problems(plan(change)), ["Delete service frontend"]);
});

test("an unreadable or failed plan is not safe", () => {
    for (const bad of [undefined, {}, { ok: false, changeSet: { changes: [] } }]) {
        assert.equal(problems(bad).length, 1);
    }
});

// CI has no Railway login, so it cannot plan; it can see the declaration is still there.
test("railway.ts still declares the uploads volume's backups", () => {
    const source = readFileSync(new URL("../../.railway/railway.ts", import.meta.url), "utf8");
    assert.match(
        source,
        /^\s*volumeMounts: \{ "\/app\/backend_django\/uploads": \{ \.\.\.backendDjangoVolume, backupSchedules: \["DAILY", "WEEKLY"\] \} \},/m,
    );
});
