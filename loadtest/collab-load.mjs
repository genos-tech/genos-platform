// Collab (Hocuspocus) load client, MIP-2736. LOCAL SCRATCH STACK ONLY. Run by loadtest/collab.sh.
//
//   node collab-load.mjs --docs 20 --editors 2 --size 10240 --edit-every 2000 --hold 60
//
// Opens `docs` task-body documents (the seeded tasks), `editors` providers on each (a different seeded user
// each), and measures what the milestone asks for:
//   connect+sync ms   open the websocket, authenticate (the server asks the API), receive the document
//   propagation ms    editor 0 types, editor 1 sees it (needs --editors >= 2; the edit carries a marker)
// It prints a JSON summary, and `collab.sh` reads RSS of the collab container before and after, so memory
// per open document is the difference over the document count. Writes go ONLY to the scratch database.
import { readFileSync } from "node:fs";
import { randomBytes } from "node:crypto";
import * as Y from "yjs";
import WebSocket from "ws";
import { HocuspocusProvider, HocuspocusProviderWebsocket } from "@hocuspocus/provider";

const arg = (name, def) => {
    const i = process.argv.indexOf(`--${name}`);
    return i === -1 ? def : process.argv[i + 1];
};
const DOCS = Number(arg("docs", "10"));
const EDITORS = Number(arg("editors", "1"));
const SIZE = Number(arg("size", "0")); // bytes of text pre-loaded into each document by its first editor
const EDIT_EVERY_MS = Number(arg("edit-every", "0")); // 0 = no edits
const HOLD_S = Number(arg("hold", "30"));
const TYPISTS = Number(arg("typists", "1")); // editors that type each tick (editor 0 carries the timed marker)
const URL = arg("url", "ws://genos-loadtest-pg:18891");
const SEED = arg("seed", "/loadtest/out/seed.json");

const host = new globalThis.URL(URL).hostname;
if (!["localhost", "127.0.0.1"].includes(host) && !host.startsWith("genos-loadtest-")) {
    console.error(`collab-load: refusing ${URL}: only the local scratch stack may be load tested`);
    process.exit(2);
}
const seed = JSON.parse(readFileSync(SEED, "utf8"));
if (!String(seed.db?.name).includes("loadtest")) {
    console.error("collab-load: seed.json does not come from the scratch database");
    process.exit(2);
}

const pct = (arr, p) => {
    if (!arr.length) return null;
    const s = [...arr].sort((a, b) => a - b);
    return Math.round(s[Math.min(s.length - 1, Math.floor((p / 100) * s.length))]);
};
const stats = (arr) => ({ n: arr.length, p50: pct(arr, 50), p95: pct(arr, 95), max: arr.length ? Math.round(Math.max(...arr)) : null });

const connectMs = [];
const propagationMs = [];
const failures = [];
const providers = [];
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const open = (taskId, user) =>
    new Promise((resolve) => {
        const doc = new Y.Doc();
        const t0 = performance.now();
        let done = false;
        const finish = (ok, why) => {
            if (done) return;
            done = true;
            if (ok) connectMs.push(performance.now() - t0);
            else failures.push(`task-body:${taskId}: ${why}`);
            resolve({ provider, doc, ok });
        };
        const socket = new HocuspocusProviderWebsocket({ url: URL, WebSocketPolyfill: WebSocket });
        const provider = new HocuspocusProvider({
            websocketProvider: socket,
            name: `task-body:${taskId}`,
            document: doc,
            token: user.access,
            onSynced: () => finish(true),
            onAuthenticationFailed: ({ reason }) => finish(false, `auth failed: ${reason}`),
            onClose: ({ event }) => finish(false, `closed ${event?.code}`),
        });
        providers.push({ provider, socket });
        setTimeout(() => finish(false, "no sync in 30 s"), 30_000);
    });

const users = seed.users;
const OFFSET = Number(arg("offset", "0")); // skip this many seeded tasks (open other documents)
const tasks = seed.task_ids.slice(OFFSET, OFFSET + DOCS);
// Random letters, not one repeated character: Postgres compresses a stored document (TOAST), so a run of "x"
// would make the store and WAL numbers look far smaller than real text does.
const ALPHABET = "abcdefghijklmnopqrstuvwxyz      ";
const filler = SIZE > 0 ? Array.from(randomBytes(SIZE), (b) => ALPHABET[b & 31]).join("") : "";
const watchers = [];

const t0 = performance.now();
await Promise.all(
    tasks.map(async (taskId, i) => {
        const editors = [];
        for (let e = 0; e < EDITORS; e++) editors.push(await open(taskId, users[(i + e) % users.length]));
        if (editors.every((x) => x.ok)) {
            const text = editors[0].doc.getText("load");
            // In 1 MB updates: the server refuses one update over COLLAB_MAX_UPDATE_BYTES (5 MB by default).
            for (let off = 0; off < filler.length; off += 1024 * 1024) {
                text.insert(text.length, filler.slice(off, off + 1024 * 1024));
            }
            watchers.push({ editors, text });
        }
    })
);
const openedAll = Math.round(performance.now() - t0);

// Hold the documents open; optionally edit, and time the edit's arrival at the second editor.
const end = performance.now() + HOLD_S * 1000;
let edits = 0;
while (performance.now() < end) {
    if (EDIT_EVERY_MS > 0 && EDITORS >= 2) {
        for (const w of watchers) {
            const marker = `|${edits++}|`;
            const sent = performance.now();
            const other = w.editors[1].doc.getText("load");
            const seen = () => {
                if (other.toString().includes(marker)) {
                    propagationMs.push(performance.now() - sent);
                    other.unobserve(seen);
                }
            };
            other.observe(seen);
            w.text.insert(w.text.length, marker);
            // The other typists (editors 2.., so editor 1 stays the listener) type a few characters each.
            for (let k = 2; k <= Math.min(TYPISTS, w.editors.length - 1); k++) {
                const t = w.editors[k].doc.getText("load");
                t.insert(Math.floor(Math.random() * (t.length + 1)), "abc ");
            }
        }
    }
    await sleep(EDIT_EVERY_MS > 0 ? EDIT_EVERY_MS : 1000);
}

console.log(
    JSON.stringify(
        {
            docs: tasks.length,
            editors_per_doc: EDITORS,
            typists: TYPISTS,
            size_bytes: SIZE,
            opened_all_ms: openedAll,
            connect_sync_ms: stats(connectMs),
            propagation_ms: stats(propagationMs),
            edits,
            failures: failures.slice(0, 10),
            failure_count: failures.length,
        },
        null,
        2
    )
);
for (const { provider, socket } of providers) {
    try { provider.destroy(); socket.destroy(); } catch { /* closing */ }
}
process.exit(failures.length ? 1 : 0);
