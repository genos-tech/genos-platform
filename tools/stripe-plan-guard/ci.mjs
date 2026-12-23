#!/usr/bin/env node
// MIP-3456: the Stripe plan shown on pull requests and by the daily drift run
// (.github/workflows/stripe-plan.yml). It only ever runs `terraform init`, `plan` and `show`.
//
//   node tools/stripe-plan-guard/ci.mjs
//
// genos-platform is PUBLIC, so this job's log is too. Nothing Terraform writes is passed through:
// only resource addresses, actions, names of top-level attributes and fixed sentences are printed.
import { spawnSync } from "node:child_process";
import { appendFileSync, mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { isDeepStrictEqual } from "node:util";

export const MODES = ["test", "live"];
const KEY_ENV = { test: "STRIPE_PLAN_KEY_TEST", live: "STRIPE_PLAN_KEY_LIVE" };
const LOGIN_ENV = ["GCP_STRIPE_PLAN_WIF_PROVIDER", "GCP_STRIPE_PLAN_SERVICE_ACCOUNT"];

const oneLine = (text) => String(text).replace(/[\u0000-\u001f\u007f\u2028\u2029`]+/g, " ").slice(0, 300);

const anyTrue = (v) => v === true || (typeof v === "object" && v !== null && Object.values(v).some(anyTrue));

/** Names (never values) of the top-level attributes that differ. */
function differing({ before, after, after_unknown: unknown }) {
    const names = new Set([...Object.keys(before ?? {}), ...Object.keys(after ?? {})]);
    const out = [...names].filter((n) => !isDeepStrictEqual(before?.[n], after?.[n]));
    for (const [n, v] of Object.entries(unknown ?? {})) if (anyTrue(v) && !out.includes(n)) out.push(n);
    return out.sort();
}

/** The word for one change, or null when there is nothing to say. */
function actionOf({ mode, change, previous_address: previous }) {
    const actions = change?.actions ?? [];
    const has = (a) => actions.includes(a);
    if (has("delete")) return has("create") ? "REPLACE" : "DESTROY";
    if (mode === "data" && actions.join() === "read") return null;
    const words = actions.filter((a) => a !== "no-op");
    if (change?.importing) words.unshift("import");
    if (previous) words.unshift("move");
    if (words.length) return words.join(" + ");
    return actions.join() === "no-op" ? null : "unknown action";
}

/** `terraform show -json` of a saved plan -> one line per difference. */
export function summarize(plan) {
    const lines = [];
    let destructive = false;
    const add = (prefix, item, action) => {
        const attrs = /update|REPLACE/.test(action) ? differing(item.change) : [];
        const names = attrs.length ? ` (${attrs.join(", ")})` : "";
        lines.push(oneLine(`${prefix}${action} ${item.address}${names}`));
        if (/DESTROY|REPLACE/.test(action)) destructive = true;
    };
    for (const item of plan.resource_changes ?? []) {
        const action = actionOf(item);
        if (action) add("", item, action);
    }
    // What was changed in Stripe itself, outside Terraform.
    for (const item of plan.resource_drift ?? []) {
        const action = actionOf(item);
        if (action) add("drift in Stripe: ", item, action);
    }
    for (const [name, change] of Object.entries(plan.output_changes ?? {})) {
        if (change.actions?.join() !== "no-op") lines.push(oneLine(`output ${name}: ${change.actions?.join(" + ")}`));
    }
    return { lines, destructive };
}

/** A fixed sentence for a failed command. Terraform's own text is never printed. */
export function failure(step, status, stderr) {
    // Terraform draws a box around errors and wraps long lines.
    const text = String(stderr ?? "").replace(/[│╷╵]/g, " ").replace(/\s+/g, " ");
    if (/Instance cannot be destroyed/.test(text)) {
        const address = /Resource (\S+) has lifecycle\.prevent_destroy/.exec(text)?.[1];
        return {
            state: "destructive",
            lines: [
                oneLine(`BLOCKED: the plan would destroy or replace ${address ?? "an object"} (prevent_destroy)`),
            ],
        };
    }
    const why = [
        [/storage\.objects|googleapi|default credentials|oauth2|querying Cloud Storage/i, "the state bucket could not be read (Google access)"],
        [/dependency lock|lock file|lockfile/i, "the provider lock file does not match the configuration"],
        [/wrong Stripe mode/, "an object is in the wrong Stripe mode"],
        [/not in the expected status/, "the webhook endpoint is not in the expected status"],
        [/Invalid API Key|api_key_expired|required permissions|\b40[13]\b/i, "Stripe refused the key (wrong, expired or missing a Read permission)"],
        [/\b404\b|No such |resource_missing/i, "a Stripe object was not found (deleted by hand? see infra/stripe/README.md)"],
    ].find(([pattern]) => pattern.test(text))?.[1];
    return {
        state: "failed",
        lines: [`${step} failed (exit ${Number(status)}): ${why ?? "run the plan on your machine to see why"}`],
    };
}

/** What a finished `plan -detailed-exitcode` (0 or 2) and its JSON mean. */
export function assess(status, json) {
    let plan;
    try {
        plan = JSON.parse(json);
    } catch {
        // Reported as failed below.
    }
    if (!plan?.format_version || plan.errored || plan.complete === false) {
        return { state: "failed", lines: ["the plan could not be read or is incomplete"] };
    }
    const { lines, destructive } = summarize(plan);
    if (destructive) return { state: "destructive", lines };
    if (lines.length) return { state: "changes", lines };
    if (status !== 0) return { state: "changes", lines: ["Terraform reports changes this summary cannot list"] };
    return { state: "clean", lines };
}

/** Plan one mode. `key` is the only Stripe key Terraform gets. */
export function planMode(mode, key, { root = ".", env = process.env } = {}) {
    const work = mkdtempSync(join(tmpdir(), `stripe-plan-${mode}-`));
    const childEnv = Object.fromEntries(
        Object.entries(env).filter(([name]) => !/^(STRIPE_|TF_LOG|TF_CLI_ARGS)/.test(name)),
    );
    Object.assign(childEnv, { STRIPE_API_KEY: key, TF_DATA_DIR: join(work, "data"), TF_IN_AUTOMATION: "1" });
    const terraform = (...args) =>
        spawnSync("terraform", args, {
            cwd: join(root, "infra/stripe/envs", mode),
            env: childEnv,
            encoding: "utf8",
            maxBuffer: 64 * 1024 * 1024,
            timeout: 4 * 60 * 1000,
        });
    try {
        const init = terraform(
            "init", "-input=false", "-no-color", "-lockfile=readonly", "-backend-config=backend.gcs.tfbackend",
        );
        if (init.status !== 0) return failure("terraform init", init.status, init.stderr);
        const file = join(work, "plan.tfplan");
        // -lock=false: the read-only account cannot write the lock file. Nothing is written back.
        const plan = terraform(
            "plan", "-input=false", "-no-color", "-lock=false", "-detailed-exitcode", `-out=${file}`,
        );
        if (plan.status !== 0 && plan.status !== 2) return failure("terraform plan", plan.status, plan.stderr);
        const show = terraform("show", "-json", file);
        if (show.status !== 0) return failure("terraform show", show.status, show.stderr);
        return assess(plan.status, show.stdout);
    } finally {
        // The plan file holds values: it never outlives the run.
        rmSync(work, { recursive: true, force: true });
    }
}

/** One mode in CI: is it set up, is the key the right kind, did Google accept us, then plan. */
export function checkMode(mode, env, plan = planMode) {
    const key = (env[KEY_ENV[mode]] ?? "").trim();
    const missing = [...LOGIN_ENV.filter((n) => !env[n]), ...(key ? [] : [KEY_ENV[mode]])];
    if (missing.length) {
        return { state: "not-set-up", lines: [`NOT SET UP, nothing was checked. Missing in GitHub: ${missing.join(", ")}`] };
    }
    // Only a restricted key: a secret key could change Stripe.
    if (!key.startsWith(`rk_${mode}_`)) {
        return { state: "failed", lines: [`refused: ${KEY_ENV[mode]} must be a restricted key starting with rk_${mode}_`] };
    }
    if (env.GOOGLE_LOGIN !== "success") {
        return { state: "failed", lines: ["Google login failed, nothing was checked (see the login step)"] };
    }
    return plan(mode, key, { env });
}

/** A pull request is meant to have changes; the daily run is not. */
export function exitCode(states, event) {
    const ok = event === "pull_request" ? ["clean", "changes", "not-set-up"] : ["clean"];
    return states.every((s) => ok.includes(s)) ? 0 : 1;
}

export function report(results) {
    return results
        .map(({ name, state, lines }) => [`RESULT ${name}: ${state}`, ...lines.map((l) => `  - ${l}`)].join("\n"))
        .join("\n");
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
    const results = MODES.map((mode) => ({ name: `stripe-${mode}`, ...checkMode(mode, process.env) }));
    const text = report(results);
    console.log(text);
    if (process.env.GITHUB_ACTIONS === "true") {
        for (const r of results.filter((x) => x.state !== "clean")) {
            console.log(`::warning title=Stripe plan ${r.name}: ${r.state}::This is not a "no drift" result.`);
        }
        if (process.env.GITHUB_STEP_SUMMARY) {
            appendFileSync(process.env.GITHUB_STEP_SUMMARY, `### Stripe plan (nothing was applied)\n\n\`\`\`\n${text}\n\`\`\`\n`);
        }
    }
    process.exitCode = exitCode(results.map((r) => r.state), process.env.GITHUB_EVENT_NAME ?? "local");
}
