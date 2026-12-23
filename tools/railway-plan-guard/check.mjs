#!/usr/bin/env node
// MIP-2769: `railway config plan` says "0 to destroy" even when `apply` would switch a volume's
// backups off. Run this before every `apply`: it runs the read-only plan and exits 1 if the plan
// would delete a resource or touch a backup schedule. It never applies anything.
//
//   node tools/railway-plan-guard/check.mjs            # from any directory, needs `railway link`
//   node tools/railway-plan-guard/check.mjs .railway/data.ts   # always refused: plan only (MIP-3451)
import { spawnSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { fileURLToPath } from "node:url";

/** Reasons not to apply this plan (parsed `railway config plan --json`). Empty means none found. */
export function problems(plan) {
    const changes = plan?.changeSet?.changes;
    // Fail closed: an error or a new output shape must not read as "safe".
    if (plan?.ok !== true || !Array.isArray(changes)) return ["could not read the plan"];
    return changes
        .filter(
            (c) =>
                // Railway's own mark, e.g. a dropped volume mount, whose text says "Update".
                c.severity === "destructive" ||
                /delete|destroy|remove/i.test(`${c.kind} ${c.summary}`) ||
                /backupSchedules/.test(JSON.stringify(c)),
        )
        .map((c) => c.summary);
}

/** A file that imports plan-only.mjs describes the databases: no plan of it is safe to apply. */
export const isPlanOnly = (source) => /^import "\.\/plan-only\.mjs";$/m.test(source);

if (process.argv[1] === fileURLToPath(import.meta.url)) {
    const root = fileURLToPath(new URL("../..", import.meta.url));
    const file = resolve(root, process.argv[2] ?? ".railway/railway.ts");
    if (isPlanOnly(readFileSync(file, "utf8"))) {
        console.error("DO NOT APPLY:\n  - this file is plan only, it describes the databases (.railway/README.md)");
        process.exit(1);
    }
    const run = spawnSync("railway", ["config", "plan", "--json", "--file", file], {
        cwd: root,
        encoding: "utf8",
        maxBuffer: 64 * 1024 * 1024,
    });
    let plan;
    try {
        plan = JSON.parse(run.stdout);
    } catch {
        // problems() reports it. The raw output is not printed: it holds the whole live graph.
    }
    const found = run.status === 0 ? problems(plan) : ["`railway config plan` failed: run it to see why"];
    if (found.length) {
        console.error(`DO NOT APPLY:\n${found.map((p) => `  - ${p}`).join("\n")}`);
        process.exit(1);
    }
    console.log(`No delete and no backup change in ${plan.changeSet.changes.length} planned change(s). Still read the plan.`);
}
