// MIP-2231: fail when a Railway service in .railway/railway.ts declares a
// secret-looking variable that its code never reads.
//
// A secret is declared on a service only if that service's code reads it.
// `allowlist.json` lists, per service, the secret-looking names it may hold and
// the file that reads each one. Adding a secret to a service in railway.ts
// therefore needs a reviewed line in allowlist.json.
//
// Usage: node check.mjs [path/to/railway.ts]   default: railway.ts and data.ts
//        node check.mjs --repos <dir>   also grep sibling checkouts
//                                       (<dir>/genos-api, genos-sockets, ...)
import { readFileSync, existsSync, readdirSync, statSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));

// Names that hold a secret or a key. Public by design: VITE_* (compiled into
// the bundle) and *_PUBLIC_KEY.
export const SECRET_NAME = /(SECRET|PASSWORD|TOKEN|PRIVATE_KEY|API_KEY|ENCRYPTION_KEYS|BLIND_INDEX_KEYS|_SA_BASE64|SIGNING)/;
// Switches whose name contains a secret-looking word but whose value is a flag.
const SWITCHES = new Set(["JWT_SIGNING_ALGORITHM", "PASSWORD_BREACH_CHECK"]);
export const isSecret = (name) => !name.startsWith("VITE_") && !name.endsWith("_PUBLIC_KEY") && !SWITCHES.has(name) && SECRET_NAME.test(name);

// service name -> { variable name: how it is written in railway.ts }. A value is `preserve()` or a
// quoted string; the body may hold `}` inside a string, because a reference is "${{service.NAME}}".
export function declaredValues(source) {
    const out = {};
    const re = /service\("([\w-]+)",[\s\S]*?\n\s*env:\s*\{((?:"[^"\n]*"|[^"}])*)\}/g;
    for (const m of source.matchAll(re)) {
        out[m[1]] = Object.fromEntries([...m[2].matchAll(/([A-Z][A-Z0-9_]*):\s*("[^"\n]*"|[^,\n]+)/g)].map((x) => [x[1], x[2].trim()]));
    }
    return out;
}

// service name -> variable names declared in railway.ts, whatever their value is
export const declaredEnv = (source) => Object.fromEntries(Object.entries(declaredValues(source)).map(([svc, env]) => [svc, Object.keys(env)]));

const ONE_REFERENCE = /^"\$\{\{(?:[\w -]+\.)?[A-Za-z_]\w*\}\}"$/;

// A secret is kept with preserve() or is exactly one reference: any other text could be the secret itself.
export function literalSecrets(values) {
    const bad = [];
    for (const [svc, env] of Object.entries(values)) {
        for (const [n, v] of Object.entries(env)) if (isSecret(n) && v !== "preserve()" && !ONE_REFERENCE.test(v)) bad.push(`${svc}: ${n} must be preserve() or one reference, never a value`);
    }
    return bad;
}

export function violations(declared, allowlist) {
    const bad = [];
    for (const [svc, names] of Object.entries(declared)) {
        const allowed = allowlist[svc] ?? {};
        for (const n of names) if (isSecret(n) && !(n in allowed)) bad.push(`${svc}: ${n} is a secret not on the allowlist`);
        for (const n of Object.keys(allowed)) if (!names.includes(n)) bad.push(`${svc}: allowlist has ${n} but railway.ts does not declare it (remove the line)`);
    }
    return bad;
}

function walk(dir, files = []) {
    for (const e of readdirSync(dir)) {
        if (e === "node_modules" || e === ".git" || e === "dist") continue;
        const p = join(dir, e);
        statSync(p).isDirectory() ? walk(p, files) : files.push(p);
    }
    return files;
}

const REPO_OF = { "backend-django": "genos-api", "backend-flask": "genos-sockets", "backend-collab": "genos-collab", frontend: "genos-frontend", opensearch: "genos-platform" };

export function readersMissing(allowlist, reposDir) {
    const bad = [];
    for (const [svc, names] of Object.entries(allowlist)) {
        const root = join(reposDir, REPO_OF[svc]);
        if (!existsSync(root)) continue;
        const text = walk(root).filter((f) => !/\.(md|lock)$|package-lock|\/tests?\/|\.test\.|_test\./.test(f)).map((f) => { try { return readFileSync(f, "utf8"); } catch { return ""; } });
        for (const n of Object.keys(names)) if (!text.some((t) => t.includes(n))) bad.push(`${svc}: no non-test code in ${REPO_OF[svc]} reads ${n}`);
    }
    return bad;
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
    const args = process.argv.slice(2);
    const ri = args.indexOf("--repos");
    const reposDir = ri >= 0 ? resolve(args.splice(ri, 2)[1]) : null;
    const files = args[0] ? [args[0]] : ["railway.ts", "data.ts"].map((f) => join(here, "../../.railway", f));
    const allowlist = JSON.parse(readFileSync(join(here, "allowlist.json"), "utf8"));
    const sources = files.map((f) => readFileSync(f, "utf8"));
    const problems = [...sources.flatMap((s) => [...violations(declaredEnv(s), allowlist), ...literalSecrets(declaredValues(s))]), ...(reposDir ? readersMissing(allowlist, reposDir) : [])];
    if (problems.length) {
        console.error(problems.join("\n"));
        process.exit(1);
    }
    console.log("railway env allowlist: ok");
}
