#!/usr/bin/env node
// MIP-3452: the plan shown on pull requests and by the daily drift run (.github/workflows/railway-plan.yml).
// It only ever runs `railway config plan`.
//
//   node tools/railway-plan-guard/ci.mjs genos-platform=. genos-platform-data=.:.railway/data.ts genos-api=api-main
//
// A target is name=dir, or name=dir:file when the file is not .railway/railway.ts.
//
// The log of this job must hold no variable value, so nothing the CLI writes is passed through:
// `--json` carries the whole live graph, and a failed plan's stderr quotes source lines. Only each
// change's summary ("Delete variable backend-django.NAME") and fixed sentences are printed.
import { spawnSync } from "node:child_process";
import { appendFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { problems } from "./check.mjs";

const oneLine = (text) => String(text).replace(/[\u0000-\u001f\u007f\u2028\u2029`]+/g, " ").slice(0, 300);

/** What one `railway config plan --json --detailed-exit-code` run means. */
export function assess({ status, stdout, stderr }) {
    let plan;
    try {
        plan = JSON.parse(stdout);
    } catch {
        // Reported as failed below.
    }
    const changes = plan?.changeSet?.changes;
    // 0 = nothing to change, 2 = changes pending. Everything else is a failure.
    if ((status !== 0 && status !== 2) || plan?.ok !== true || !Array.isArray(changes)) {
        const why = /RAILWAY_TOKEN|unauthorized|not authorized/i.test(stderr ?? "")
            ? "Railway refused the token"
            : /failed to evaluate/i.test(stderr ?? "")
              ? "the IaC file did not evaluate"
              : "run `railway config plan` on your machine to see why";
        return { state: "failed", lines: [`plan failed (exit ${Number(status)}): ${why}`] };
    }
    const blocked = new Set(problems(plan));
    const lines = changes.map((c) => `${blocked.has(c.summary) ? "BLOCKED " : ""}${oneLine(c.summary)}`);
    if (blocked.size) return { state: "destructive", lines };
    if (status === 2 || changes.length) return { state: "changes", lines };
    return { state: "clean", lines };
}

/** Exit code of the job. A pull request is meant to have changes; the daily run is not. */
export function exitCode(states, event) {
    const ok = event === "pull_request" ? ["clean", "changes", "not-checked"] : ["clean"];
    return states.every((s) => ok.includes(s)) ? 0 : 1;
}

export function report(results) {
    return results
        .map(({ name, state, lines }) =>
            [`RESULT ${name}: ${state}`, ...lines.map((l) => `  - ${l}`)].join("\n"),
        )
        .join("\n");
}

export function parseTarget(arg) {
    const [name, where = ""] = arg.split("=");
    const [dir, file = ".railway/railway.ts"] = where.split(":");
    if (!name || !dir || !file) throw new Error(`bad target ${arg}: use name=dir or name=dir:file`);
    return { name, dir, file };
}

function plan({ dir, file }) {
    return assess(
        spawnSync(
            "railway",
            ["config", "plan", "--json", "--detailed-exit-code", "--file", file],
            { cwd: dir, encoding: "utf8", maxBuffer: 64 * 1024 * 1024 },
        ),
    );
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
    const inActions = process.env.GITHUB_ACTIONS === "true";
    const event = process.env.GITHUB_EVENT_NAME ?? "local";
    // On a developer's machine the CLI's own login is used instead.
    const noToken = inActions && !process.env.RAILWAY_TOKEN;
    const results = process.argv.slice(2).map((arg) => {
        const target = parseTarget(arg);
        const { name } = target;
        return noToken
            ? { name, state: "not-checked", lines: ["NOT CHECKED: this run has no RAILWAY_PLAN_TOKEN secret"] }
            : { name, ...plan(target) };
    });
    // No targets must not pass.
    if (!results.length) throw new Error("usage: ci.mjs name=dir[:file] ...");
    const text = report(results);
    console.log(text);
    if (inActions) {
        if (noToken) console.log("::warning title=Railway plan NOT CHECKED::No RAILWAY_PLAN_TOKEN, so nothing was planned. This is not a \"no drift\" result.");
        if (process.env.GITHUB_STEP_SUMMARY) {
            appendFileSync(process.env.GITHUB_STEP_SUMMARY, `### Railway plan (nothing was applied)\n\n\`\`\`\n${text}\n\`\`\`\n`);
        }
    }
    process.exitCode = exitCode(results.map((r) => r.state), event);
}
