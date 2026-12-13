// npm run recording -- <scene> <recording.mov>   cut a screen recording and render it
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { footageSeconds } from "./lib/compose.mjs";
import { take } from "./lib/recording.mjs";
import { ROOT, config } from "./lib/stack.mjs";

const [name, file] = process.argv.slice(2);
const at = path.join(ROOT, "scenes", name ?? "", "scene.mjs");
const scene = name && fs.existsSync(at) && (await import(at)).default;
if (!scene?.shots || !file || !fs.existsSync(file)) {
    console.error("Usage: npm run recording -- <scene with shots> <recording file>");
    process.exit(2);
}
const dir = path.join(config().work, name);
fs.mkdirSync(dir, { recursive: true });
const spec = { length: scene.length, ...scene.film({}) };
take(path.resolve(file), scene.shots, footageSeconds(spec), dir);
const r = spawnSync("node", ["clip.mjs", name, "--render-only"], { cwd: ROOT, stdio: "inherit" });
process.exit(r.status ?? 1);
