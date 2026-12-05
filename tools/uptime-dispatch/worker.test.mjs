import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import worker, { DISPATCH_URL, dispatch } from "./worker.mjs";

const answer = (status) => {
    const calls = [];
    const send = async (url, options) => {
        calls.push({ url, options });
        return new Response(null, { status });
    };
    return { calls, send };
};

test("starts the uptime workflow on main", async () => {
    const { calls, send } = answer(204);
    await dispatch("token-for-test", send);
    assert.equal(calls.length, 1);
    const [{ url, options }] = calls;
    assert.equal(url, DISPATCH_URL);
    assert.equal(options.method, "POST");
    assert.deepEqual(JSON.parse(options.body), { ref: "main" });
    assert.equal(options.headers.Authorization, "Bearer token-for-test");
    assert.equal(options.headers.Accept, "application/vnd.github+json");
    assert.ok(options.headers["User-Agent"]);
});

test("a refusal fails, and the message holds no token", async () => {
    await assert.rejects(dispatch("token-for-test", answer(401).send), (error) => {
        assert.match(error.message, /401/);
        assert.doesNotMatch(error.message, /token-for-test/);
        return true;
    });
});

test("without a token nothing is sent", async () => {
    const { calls, send } = answer(204);
    await assert.rejects(dispatch(undefined, send), /GH_DISPATCH_TOKEN/);
    assert.equal(calls.length, 0);
});

test("the cron logs a failure", async (t) => {
    const log = t.mock.method(console, "error", () => {});
    await assert.rejects(worker.scheduled({}, {}));
    assert.equal(log.mock.callCount(), 1);
});

test("the config runs every 10 minutes and exposes no address", () => {
    const config = JSON.parse(readFileSync(new URL("./wrangler.json", import.meta.url)));
    assert.deepEqual(config.triggers.crons, ["*/10 * * * *"]);
    assert.equal(config.workers_dev, false);
    assert.equal(config.preview_urls, false);
});
