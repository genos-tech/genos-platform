import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { declaredEnv, violations, isSecret } from "./check.mjs";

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
