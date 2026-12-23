import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import test from "node:test";
import { fileURLToPath } from "node:url";
import { assess, exitCode, parseTarget, report } from "./ci.mjs";

const run = (status, changes, extra = {}) => ({
    status,
    stdout: JSON.stringify({ ok: true, changeSet: { changes }, currentGraph: { secret: "FAKEVALUE" }, ...extra }),
    stderr: "",
});
const update = {
    summary: "Update variable backend-django.NAME",
    kind: "variable.set",
    severity: "safe",
    details: ["backend-django.NAME (FAKEVALUE → FAKEVALUE)"],
};

test("no change is clean, pending changes are not", () => {
    assert.equal(assess(run(0, [])).state, "clean");
    assert.equal(assess(run(2, [update])).state, "changes");
    // Exit 2 with nothing listed is still not "clean".
    assert.equal(assess(run(2, [])).state, "changes");
});

test("a destructive change is blocked even when its text only says Update", () => {
    const unmount = { summary: "Update backend-django volumeAttachments.x.mountPath", kind: "resource.update", severity: "destructive" };
    const result = assess(run(2, [update, unmount]));
    assert.equal(result.state, "destructive");
    assert.deepEqual(result.lines, [update.summary, `BLOCKED ${unmount.summary}`]);
});

test("nothing but summaries and fixed sentences is printed", () => {
    const runs = [
        run(2, [update], { diagnostics: [{ message: "FAKEVALUE" }] }),
        { status: 1, stdout: "", stderr: 'throw new Error("FAKEVALUE")\nfailed to evaluate IaC file' },
        { status: 1, stdout: "FAKEVALUE", stderr: "Invalid RAILWAY_TOKEN FAKEVALUE" },
        { status: 2, stdout: '{"ok":false,"error":"FAKEVALUE"}', stderr: "FAKEVALUE" },
    ];
    const text = report(runs.map((r, i) => ({ name: `t${i}`, ...assess(r) })));
    assert.doesNotMatch(text, /FAKEVALUE/);
    assert.match(text, /did not evaluate/);
    assert.match(text, /refused the token/);
});

test("a failed or unreadable plan is failed", () => {
    for (const bad of [run(1, []), { status: null, stdout: "" }, { status: 0, stdout: "{}" }]) {
        assert.equal(assess(bad).state, "failed");
    }
});

test("pull requests may have changes; the daily run may not", () => {
    assert.equal(exitCode(["clean", "changes"], "pull_request"), 0);
    assert.equal(exitCode(["clean", "destructive"], "pull_request"), 1);
    assert.equal(exitCode(["failed", "clean"], "pull_request"), 1);
    assert.equal(exitCode(["clean", "clean"], "workflow_dispatch"), 0);
    assert.equal(exitCode(["clean", "changes"], "workflow_dispatch"), 1);
    assert.equal(exitCode(["not-checked"], "workflow_dispatch"), 1);
});

test("in CI without the token it says NOT CHECKED and never reports clean", () => {
    const script = fileURLToPath(new URL("ci.mjs", import.meta.url));
    for (const [event, status] of [["pull_request", 0], ["workflow_dispatch", 1]]) {
        const out = spawnSync(process.execPath, [script, "a=."], {
            encoding: "utf8",
            env: { PATH: "", GITHUB_ACTIONS: "true", GITHUB_EVENT_NAME: event, RAILWAY_TOKEN: "" },
        });
        assert.equal(out.status, status);
        assert.match(out.stdout, /RESULT a: not-checked/);
        assert.match(out.stdout, /::warning title=Railway plan NOT CHECKED::/);
        assert.doesNotMatch(out.stdout, /clean/);
    }
});

test("a target may name another file than railway.ts", () => {
    assert.deepEqual(parseTarget("a=api-main"), { name: "a", dir: "api-main", file: ".railway/railway.ts" });
    assert.deepEqual(parseTarget("d=.:.railway/data.ts"), { name: "d", dir: ".", file: ".railway/data.ts" });
    assert.throws(() => parseTarget("d"), /bad target/);
});
