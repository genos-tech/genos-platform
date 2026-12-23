// Imported by data.ts (MIP-3451): that file is evaluated for `railway config plan` and nothing else.
//
// The CLI evaluates a file in a child process, so the parent's command line says which command it is.
// Anything that is not a plain plan is refused: `apply`, and `plan --out`, because `apply --plan` runs
// such a saved plan without evaluating the file again. An unreadable command line is refused too.
import { execFileSync } from "node:child_process";
import { basename } from "node:path";

/** True only for `railway config plan ...` without `--out`. */
export function isPlainPlan(commandLine) {
    const words = String(commandLine).trim().split(/\s+/);
    const at = words.findIndex((w, i) => w === "config" && /^railway(\.exe|\.js)?$/.test(basename(words[i - 1] ?? "")));
    return at > 0 && words[at + 1] === "plan" && !words.some((w) => w === "--out" || w.startsWith("--out="));
}

export function refuseUnlessPlan(commandLine) {
    if (!isPlainPlan(commandLine)) {
        throw new Error("PLAN ONLY: this file is never applied, it describes the databases (MIP-3451). See .railway/README.md.");
    }
}

function parentCommandLine() {
    try {
        return execFileSync("ps", ["-ww", "-o", "args=", "-p", String(process.ppid)], { encoding: "utf8" });
    } catch {
        return "";
    }
}

// Not when the tests import it.
if (!process.argv[1]?.endsWith(".test.mjs")) refuseUnlessPlan(parentCommandLine());
