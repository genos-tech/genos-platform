import assert from "node:assert/strict";
import { test } from "node:test";
import { footageSeconds, html, words } from "./compose.mjs";
import { plan } from "./footage.mjs";
import { frame, howto } from "./howto.mjs";
import { viteEnv } from "./stack.mjs";

test("a picture holds until the next one, and a fade blends the two", () => {
    const frames = [
        { at: 0, fade: 0, files: ["a"] },
        { at: 0.2, fade: 0, files: ["b", "c"] },
        { at: 0.6, fade: 0.2, files: ["d"] },
    ];
    const out = plan(frames, 10, 1);
    assert.deepEqual(
        out.map((f) => f.to),
        ["a", "a", "b", "c", "c", "c", "d", "d", "d", "d"],
    );
    assert.equal(out[7].from, "c");
    assert.ok(Math.abs(out[7].p - 0.5) < 1e-9);
    assert.equal(out[8].from, undefined);
});

test("caption marks colour a word and text is escaped", () => {
    assert.equal(
        words("A *b.* !c! <d>"),
        '<span class="w">A</span> <span class="w"><b>b.</b></span> <span class="w"><b class="alert">c</b></span> <span class="w">&lt;d&gt;</span>',
    );
});

test("the composition carries the scene's timing", () => {
    const spec = {
        length: 10,
        window: { width: 1280, height: 720 },
        captions: [{ at: 1, out: 2, text: "Hi" }],
        end: { at: 7.95, line: "Bye </script>" },
    };
    assert.equal(footageSeconds(spec), 8.7);
    const page = html(spec);
    assert.match(page, /id="cap0"[^>]*data-start="1" data-duration="1.25"/);
    assert.match(page, /id="end"[^>]*data-duration="2.05"/);
    assert.equal(page.match(/<\/script>/g).length, 3);
});

test("a how-to has numbered pills, no end card, and films the app to the last frame", () => {
    const spec = howto({
        camera: [],
        cursor: [],
        captions: [
            { step: 1, text: "New <project>", at: 0.2, out: 3 },
            { tag: true, text: "Done", at: 7, out: 9, top: true },
        ],
    });
    const page = html({ length: 9, window: { width: 1280, height: 720 }, ...spec });
    assert.equal(footageSeconds({ length: 9 }), 9);
    assert.match(page, /class="cap how clip"[^>]*><span class="w"><i>1<\/i>New &lt;project&gt;</);
    // A pill never runs past the film.
    assert.match(page, /class="cap how clip tag at-top" data-start="7" data-duration="2"/);
    assert.doesNotMatch(page, /id="end"/);
    assert.deepEqual(spec.camera, [[0, 640, 360, 1]]);
});

test("a camera frame stays inside the app window", () => {
    assert.deepEqual(frame(0, 720, 2), [320, 540, 2]);
    assert.deepEqual(frame(640, 360, 1), [640, 360, 1]);
});

test("a frontend setting the tool does not need is built empty", () => {
    const cfg = { api: "http://localhost:1", sockets: "http://localhost:2", collab: "ws://x" };
    const env = viteEnv(cfg, "readonly VITE_POSTHOG_KEY?: string; VITE_DJANGO_URL: string;");
    assert.equal(env.VITE_POSTHOG_KEY, "");
    assert.equal(env.VITE_DJANGO_URL, "http://localhost:1");
});
