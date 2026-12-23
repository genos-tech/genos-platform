import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { isPlainPlan, refuseUnlessPlan } from "../../.railway/plan-only.mjs";
import { isPlanOnly, problems } from "./check.mjs";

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

const read = (path) => readFileSync(new URL(`../../${path}`, import.meta.url), "utf8");

test("data.ts is plan only, and the guard refuses it before it plans anything (MIP-3451)", () => {
    assert.equal(isPlanOnly(read(".railway/data.ts")), true);
    assert.equal(isPlanOnly(read(".railway/railway.ts")), false);
    const guard = fileURLToPath(new URL("check.mjs", import.meta.url));
    // No PATH: the guard must not even need the CLI to say no.
    const run = spawnSync(process.execPath, [guard, ".railway/data.ts"], { encoding: "utf8", env: { PATH: "" } });
    assert.equal(run.status, 1);
    assert.match(run.stderr, /DO NOT APPLY:\n.*plan only/);
});

test("data.ts can be evaluated by a plain plan only", () => {
    for (const ok of ["railway config plan", "/opt/bin/railway config plan --file .railway/data.ts --json", "node /x/bin/railway config plan"]) {
        assert.equal(isPlainPlan(ok), true, ok);
    }
    for (const no of [
        "railway config apply --file .railway/data.ts --yes",
        "railway config plan --out p.json",
        "railway config plan --out=p.json",
        "railway config apply --file plan",
        "railway up",
        "bash config plan",
        "",
    ]) {
        assert.equal(isPlainPlan(no), false, no);
        assert.throws(() => refuseUnlessPlan(no), /PLAN ONLY/);
    }
});

test("the databases are in data.ts and in no file that is applied", () => {
    const data = read(".railway/data.ts");
    assert.match(data, /^export const partial = "data";$/m);
    assert.match(data, /backupSchedules: \["DAILY", "WEEKLY"\]/);
    assert.match(data, /watchPatterns: \["\/docker\/opensearch\/\*\*"\]/);
    assert.doesNotMatch(read(".railway/railway.ts"), /(?:service|database|postgres|redis)\("(?:Postgres|Redis|opensearch)"/);
});
