// Connects an app to the local Genos the way Claude Code does: it registers itself, sends the
// browser to Genos's own approval page, and trades the code for a token when the person says yes.
// No AI and no Claude account take part. Only the Genos side is filmed.
import { createHash, randomBytes } from "node:crypto";
import http from "node:http";

/** Signs the filmed visitor in again with a password (`stage.py` has set it), into `team`. */
export async function signInWith(page, web, email, password, team) {
    await page.evaluate(() => localStorage.removeItem("isSigningIn"));
    await page.context().clearCookies();
    await page.goto(`${web}/signin?lang=en`);
    await page.getByPlaceholder("Enter your email").fill(email);
    await page.getByPlaceholder("Enter your password").fill(password);
    await page.getByRole("button", { name: "Sign In", exact: true }).click();
    await page.getByText(team, { exact: true }).first().click();
    await page.waitForURL((u) => /workspace/.test(String(u)), { timeout: 60_000 });
    await page.waitForTimeout(5000);
}

/** Registers the app. `address` is the approval page's, `connected` resolves after the yes. */
export async function askToConnect(api, port, name = "Claude Code (plugin:genos:genos)") {
    const back = `http://localhost:${port}/callback`;
    const resource = `${api}/api/public/v1/mcp`;
    const registered = await fetch(`${api}/oauth/register/`, {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({
            client_name: name,
            redirect_uris: [back],
            grant_types: ["authorization_code", "refresh_token"],
            response_types: ["code"],
            token_endpoint_auth_method: "none",
        }),
    });
    if (!registered.ok) throw new Error(`Registration refused: ${registered.status}`);
    const { client_id } = await registered.json();
    const verifier = randomBytes(32).toString("base64url");
    const query = new URLSearchParams({
        response_type: "code",
        client_id,
        redirect_uri: back,
        scope: "mcp:read mcp:write mcp:destructive offline_access",
        state: randomBytes(8).toString("hex"),
        code_challenge: createHash("sha256").update(verifier).digest("base64url"),
        code_challenge_method: "S256",
        resource,
    });
    let server;
    const code = new Promise((ok) => {
        server = http.createServer((request, response) => {
            const given = new URL(request.url, back).searchParams.get("code");
            response.end("You can close this page.");
            if (given) ok(given);
        });
        server.listen(port, "127.0.0.1");
    });
    const connected = code.then(async (given) => {
        server.close();
        const r = await fetch(`${api}/oauth/token/`, {
            method: "POST",
            body: new URLSearchParams({
                grant_type: "authorization_code",
                code: given,
                client_id,
                redirect_uri: back,
                code_verifier: verifier,
                resource,
            }),
        });
        if (!r.ok) throw new Error(`No token: ${r.status}`);
        return (await r.json()).access_token;
    });
    return { address: `${api}/oauth/authorize/?${query}`, connected };
}
