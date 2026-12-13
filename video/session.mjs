// npm run session -- <scene>              film the session again, cut it and render it
// npm run session -- <scene> --cut-only   cut and render the recorded session again (no AI call)
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { parseArgs } from "node:util";
import { footageSeconds } from "./lib/compose.mjs";
import { ROOT, buildFrontend, config, down } from "./lib/stack.mjs";
import { cut } from "./terminal/cut.mjs";
import { shoot } from "./terminal/shoot.mjs";

const { values: flags, positionals } = parseArgs({
    allowPositionals: true,
    options: {
        "cut-only": { type: "boolean" },
        "shoot-only": { type: "boolean" },
        "keep-up": { type: "boolean" }, // leave the stack running for the next take
    },
});
const name = positionals[0];
const file = path.join(ROOT, "scenes", name ?? "", "scene.mjs");
const scene = name && fs.existsSync(file) && (await import(file)).default;
if (!scene?.perform) {
    console.error("Usage: npm run session -- <scene with a Claude Code session> [--cut-only]");
    process.exit(2);
}
const cfg = config();
const dir = path.join(cfg.work, name);
fs.mkdirSync(dir, { recursive: true });
if (!flags["cut-only"]) {
    buildFrontend(cfg);
    try {
        await shoot(scene, dir);
    } finally {
        if (!flags["keep-up"]) down(cfg);
    }
}
// A scene with no film of its own is only filmed here: another film cuts it.
if (!flags["shoot-only"] && scene.film) {
    const { app } = JSON.parse(fs.readFileSync(path.join(dir, "session.json"), "utf8"));
    const spec = { length: scene.length, ...scene.film(app.points) };
    await cut(scene, dir, footageSeconds(spec));
    const r = spawnSync("node", ["clip.mjs", name, "--render-only"], { cwd: ROOT, stdio: "inherit" }); // prettier-ignore
    process.exit(r.status ?? 1);
}
