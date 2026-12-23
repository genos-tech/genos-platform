import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { chmodSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { delimiter, join } from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";
import { assess, checkMode, exitCode, failure, planMode, report } from "./ci.mjs";

const SECRET = "FAKEVALUE";
const change = (actions, extra = {}) => ({
    address: 'module.billing.stripe_price.this["pro_jpy"]',
    mode: "managed",
    change: { actions, before: { unit_amount: SECRET, nickname: "x" }, after: { unit_amount: `${SECRET}2`, nickname: "x" }, after_unknown: {}, ...extra },
});
const json = (resource_changes = [], extra = {}) =>
    JSON.stringify({ format_version: "1.2", complete: true, resource_changes, ...extra });

test("only an empty plan is clean", () => {
    assert.equal(assess(0, json()).state, "clean");
    assert.equal(assess(0, json([change(["no-op"])])).state, "clean");
    assert.equal(assess(2, json()).state, "changes");
});

test("an update, a create, an import and a move are changes, with names only", () => {
    const update = assess(2, json([change(["update"])]));
    assert.equal(update.state, "changes");
    assert.deepEqual(update.lines, ['update module.billing.stripe_price.this["pro_jpy"] (unit_amount)']);
    assert.match(assess(2, json([change(["create"])])).lines[0], /^create /);
    assert.match(assess(2, json([change(["no-op"], { importing: { id: SECRET } })])).lines[0], /^import /);
    const moved = { ...change(["no-op"]), previous_address: "old" };
    assert.match(assess(0, json([moved])).lines[0], /^move /);
    assert.equal(assess(2, json([change(["forget"])])).state, "changes");
    const unknown = change(["update"], { after: { unit_amount: SECRET }, before: { unit_amount: SECRET }, after_unknown: { id: true, tiers: [] } });
    assert.match(assess(2, json([unknown])).lines[0], /\(id\)$/);
});

test("a destroy or a replace is destructive", () => {
    for (const actions of [["delete"], ["delete", "create"], ["create", "delete"]]) {
        assert.equal(assess(2, json([change(actions)])).state, "destructive");
    }
    assert.match(assess(2, json([change(["delete"])])).lines[0], /^DESTROY /);
    assert.match(assess(2, json([change(["create", "delete"])])).lines[0], /^REPLACE /);
});

test("drift in Stripe is never clean, and a deleted object is destructive", () => {
    const drifted = assess(0, json([change(["no-op"])], { resource_drift: [change(["update"])] }));
    assert.equal(drifted.state, "changes");
    assert.match(drifted.lines[0], /^drift in Stripe: update .*\(unit_amount\)$/);
    assert.equal(assess(2, json([], { resource_drift: [change(["delete"])] })).state, "destructive");
});

test("a failed, incomplete or unreadable plan is failed", () => {
    for (const bad of [assess(2, "nope"), assess(2, "{}"), assess(2, json([], { errored: true })), assess(2, json([], { complete: false }))]) {
        assert.equal(bad.state, "failed");
    }
    assert.equal(failure("terraform plan", 1, `Error: ${SECRET}`).state, "failed");
    assert.equal(failure("terraform plan", null, undefined).state, "failed");
    const kept = failure("terraform plan", 1, '│ Error: Instance cannot be destroyed\n│ Resource module.billing.stripe_price.this["a"] has\n│ lifecycle.prevent_destroy set');
    assert.equal(kept.state, "destructive");
    assert.match(kept.lines[0], /this\["a"\]/);
    const google = failure("terraform init", 1, "querying Cloud Storage failed: googleapi: Error 403: storage.objects.list");
    assert.match(google.lines[0], /state bucket/);
    assert.match(failure("terraform plan", 1, "status 401: Invalid API Key").lines[0], /Stripe refused/);
});

const ready = {
    GCP_STRIPE_PLAN_WIF_PROVIDER: "p",
    GCP_STRIPE_PLAN_SERVICE_ACCOUNT: "a",
    STRIPE_PLAN_KEY_TEST: "rk_test_x",
    STRIPE_PLAN_KEY_LIVE: "rk_live_x",
    GOOGLE_LOGIN: "success",
};
const planned = () => ({ state: "clean", lines: [] });

test("not set up, a wrong key and a failed login are never planned or clean", () => {
    const never = () => assert.fail("must not plan");
    assert.equal(checkMode("test", {}, never).state, "not-set-up");
    assert.equal(checkMode("live", { ...ready, STRIPE_PLAN_KEY_LIVE: "" }, never).state, "not-set-up");
    for (const [mode, key] of [["test", "sk_test_x"], ["live", "sk_live_x"], ["live", "rk_test_x"], ["test", "rk_live_x"]]) {
        const result = checkMode(mode, { ...ready, [`STRIPE_PLAN_KEY_${mode.toUpperCase()}`]: key }, never);
        assert.equal(result.state, "failed");
        assert.doesNotMatch(result.lines[0], new RegExp(key));
    }
    assert.equal(checkMode("test", { ...ready, GOOGLE_LOGIN: "failure" }, never).state, "failed");
    assert.equal(checkMode("test", ready, planned).state, "clean");
});

test("exit code: a pull request may have changes, the daily run may not", () => {
    assert.equal(exitCode(["clean", "changes"], "pull_request"), 0);
    assert.equal(exitCode(["not-set-up", "not-set-up"], "pull_request"), 0);
    assert.equal(exitCode(["clean", "destructive"], "pull_request"), 1);
    assert.equal(exitCode(["failed", "clean"], "pull_request"), 1);
    assert.equal(exitCode(["clean", "clean"], "workflow_dispatch"), 0);
    assert.equal(exitCode(["clean", "changes"], "workflow_dispatch"), 1);
    assert.equal(exitCode(["not-set-up", "clean"], "workflow_dispatch"), 1);
});

test("without secrets the job says NOT SET UP, green on a pull request, red otherwise", () => {
    const script = fileURLToPath(new URL("ci.mjs", import.meta.url));
    for (const [event, status] of [["pull_request", 0], ["workflow_dispatch", 1]]) {
        const out = spawnSync(process.execPath, [script], {
            encoding: "utf8",
            env: { PATH: "", GITHUB_ACTIONS: "true", GITHUB_EVENT_NAME: event },
        });
        assert.equal(out.status, status);
        assert.match(out.stdout, /RESULT stripe-test: not-set-up/);
        assert.match(out.stdout, /RESULT stripe-live: not-set-up/);
        assert.match(out.stdout, /::warning title=Stripe plan stripe-live: not-set-up::/);
        assert.doesNotMatch(out.stdout, /clean/);
    }
});

test("terraform only ever inits, plans and shows; its output and other keys stay private", () => {
    const root = mkdtempSync(join(tmpdir(), "stripe-plan-test-"));
    try {
        mkdirSync(join(root, "infra/stripe/envs/live"), { recursive: true });
        const log = join(root, "calls");
        const fake = join(root, "terraform");
        writeFileSync(
            fake,
            `#!/bin/sh
echo "$* key=$STRIPE_API_KEY other=$STRIPE_PLAN_KEY_TEST trace=$TF_LOG" >> ${log}
echo ${SECRET} >&2
case "$1" in
  plan) exit 2 ;;
  show) echo '${json([change(["update"])])}' ;;
  *) echo ${SECRET} ;;
esac
`,
        );
        chmodSync(fake, 0o755);
        const env = { PATH: `${root}${delimiter}/usr/bin${delimiter}/bin`, STRIPE_PLAN_KEY_TEST: "rk_test_other", TF_LOG: "trace" };
        const result = planMode("live", "rk_live_x", { root, env });
        assert.equal(result.state, "changes");
        assert.doesNotMatch(report([{ name: "stripe-live", ...result }]), new RegExp(SECRET));
        const calls = readFileSync(log, "utf8").trim().split("\n");
        assert.deepEqual(calls.map((c) => c.split(" ")[0]), ["init", "plan", "show"]);
        assert.match(calls[0], /-lockfile=readonly/);
        assert.match(calls[1], /-lock=false/);
        for (const call of calls) assert.match(call, /key=rk_live_x other= trace=$/);
    } finally {
        rmSync(root, { recursive: true, force: true });
    }
});
