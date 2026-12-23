import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { declaredEnv, declaredValues, literalSecrets, violations, isSecret } from "./check.mjs";

const here = dirname(fileURLToPath(import.meta.url));
const allowlist = JSON.parse(readFileSync(join(here, "allowlist.json"), "utf8"));
const source = readFileSync(join(here, "../../.railway/railway.ts"), "utf8");

test("railway.ts declares no secret that a service does not read (MIP-2231)", () => {
    assert.deepEqual(violations(declaredEnv(source), allowlist), []);
});

test("the frontend holds no secret, sockets no OAuth or webhook secret", () => {
    const d = declaredEnv(source);
    assert.deepEqual(d.frontend.filter(isSecret), []);
    for (const n of ["GITHUB_OAUTH_CLIENT_SECRET", "GOOGLE_OAUTH_CLIENT_SECRET", "GITHUB_WEBHOOK_SECRET"]) assert.ok(!d["backend-flask"].includes(n), n);
});

test("a new secret on a service without an allowlist line is flagged", () => {
    const d = declaredEnv(source);
    d.frontend = [...d.frontend, "FIELD_ENCRYPTION_KEYS"];
    assert.deepEqual(violations(d, allowlist), ["frontend: FIELD_ENCRYPTION_KEYS is a secret not on the allowlist"]);
});

test("public names are not secrets", () => {
    assert.equal(isSecret("VITE_POSTHOG_KEY"), false);
    assert.equal(isSecret("WEBPUSH_VAPID_PUBLIC_KEY"), false);
    assert.equal(isSecret("JWT_SECRET_KEY"), true);
});

const sample = (env) => `  const a = service("a", {\n    env: { ${env} },\n  });\n  const b = service("b", {\n    env: { LAST_KEY: preserve() },\n  });`;

test("a referenced variable is counted like a preserved one, and so is what follows it (MIP-3450)", () => {
    const d = declaredEnv(sample('PG_PASSWORD: "${{Postgres.PGPASSWORD}}", URL: "https://${{b.HOST}}/api", RESEND_API_KEY: preserve()'));
    assert.deepEqual(d, { a: ["PG_PASSWORD", "URL", "RESEND_API_KEY"], b: ["LAST_KEY"] });
    assert.deepEqual(violations(d, {}), ["a: PG_PASSWORD is a secret not on the allowlist", "a: RESEND_API_KEY is a secret not on the allowlist"]);
});

test("every variable name written in railway.ts is seen", () => {
    const written = [...source.matchAll(/\b([A-Z][A-Z0-9_]*): (?:preserve\(\)|"[^"\n]*\$\{\{)/g)].length;
    assert.equal(Object.values(declaredEnv(source)).flat().length, written);
});

test("a secret's value is never written, alone or next to a reference", () => {
    assert.deepEqual(literalSecrets(declaredValues(source)), []);
    const bad = literalSecrets(declaredValues(sample('PG_PASSWORD: "hunter2", RESEND_API_KEY: "x${{b.KEY}}", OPS_TOKEN: "${{b.OPS_TOKEN}}"')));
    assert.deepEqual(bad.map((l) => l.split(" ")[1]), ["PG_PASSWORD", "RESEND_API_KEY"]);
});

test("data.ts writes no secret value and only secrets its code reads (MIP-3451)", () => {
    const data = readFileSync(join(here, "../../.railway/data.ts"), "utf8");
    assert.deepEqual(violations(declaredEnv(data), allowlist), []);
    assert.deepEqual(literalSecrets(declaredValues(data)), []);
    assert.ok(declaredEnv(data).opensearch.includes("OPENSEARCH_APP_PASSWORD"));
    // Every variable, secret-looking or not, is preserve(): a TLS key's name is not in SECRET_NAME.
    const env = data.match(/\n\s*env: \{([^}]*)\}/)[1];
    assert.deepEqual(env.split(",").filter((v) => !/^\s*[\w."]+: preserve\(\)\s*$/.test(v)), []);
});
