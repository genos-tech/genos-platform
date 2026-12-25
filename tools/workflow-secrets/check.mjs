// MIP-3827: every secret a GitHub workflow here uses is in allowlist.json, in the workflow and the
// environment the list names. The same names belong in genos-docs operations/SECRETS_INVENTORY.md.
import { readFileSync, readdirSync } from "node:fs";
import { fileURLToPath } from "node:url";

/** @param workflows {file name: text} */
export function violations(workflows, allowlist) {
    const bad = [];
    const used = new Set();
    for (const [file, source] of Object.entries(workflows)) {
        const text = source.replace(/(^|\s)#.*$/gm, "");
        if (/secrets\s*:\s*inherit|\bsecrets\s*(\[|\))/.test(text)) bad.push(`${file}: name each secret (secrets.NAME)`);
        for (const [, name] of text.matchAll(/\bsecrets\s*\.\s*(\w+)/g)) {
            if (name === "GITHUB_TOKEN") continue;
            used.add(name);
            const entry = allowlist[name];
            if (entry?.workflow !== file) bad.push(`${file}: ${name} is not on the list for this workflow`);
            else if (entry.environment && !new RegExp(`^ +environment: ${entry.environment}$`, "m").test(text))
                bad.push(`${file}: ${name} needs "environment: ${entry.environment}"`);
        }
    }
    for (const name of Object.keys(allowlist)) if (!used.has(name)) bad.push(`${name}: on the list, but no workflow uses it (remove the line)`);
    return bad;
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
    const dir = new URL("../../.github/workflows/", import.meta.url);
    const workflows = Object.fromEntries(readdirSync(dir).filter((f) => /\.ya?ml$/.test(f)).map((f) => [f, readFileSync(new URL(f, dir), "utf8")]));
    const problems = violations(workflows, JSON.parse(readFileSync(new URL("allowlist.json", import.meta.url), "utf8")));
    if (problems.length) {
        console.error(problems.join("\n"));
        process.exit(1);
    }
    console.log("workflow secrets: ok");
}
