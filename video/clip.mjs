// npm run clip -- <scene> [--render-only] [--keep-up] [--rebuild] [--ai]
// npm run clip -- --down
import fs from "node:fs";
import path from "node:path";
import { parseArgs } from "node:util";
import { compose, footageSeconds } from "./lib/compose.mjs";
import { footage } from "./lib/footage.mjs";
import { record } from "./lib/record.mjs";
import { contactSheet, poster, render, webExport } from "./lib/render.mjs";
import { ROOT, buildFrontend, config, down, serve, up } from "./lib/stack.mjs";

const { values: flags, positionals } = parseArgs({
    allowPositionals: true,
    options: {
        "render-only": { type: "boolean" }, // compose and render the last take again
        "keep-up": { type: "boolean" }, // leave the stack running for the next take
        rebuild: { type: "boolean" }, // build the frontend even if it looks unchanged
        ai: { type: "boolean" }, // real Genos AI answers: each take is billed
        down: { type: "boolean" },
    },
});
const cfg = config();
if (flags.down) {
    down(cfg);
    process.exit(0);
}

const name = positionals[0];
const scenes = fs.readdirSync(path.join(ROOT, "scenes"));
if (!scenes.includes(name)) {
    console.error(`Usage: npm run clip -- <scene>\nScenes: ${scenes.join(", ")}`);
    process.exit(2);
}
const sceneDir = path.join(ROOT, "scenes", name);
const scene = (await import(path.join(sceneDir, "scene.mjs"))).default;
const dir = path.join(cfg.work, name);
const out = path.join(ROOT, "out", name);
fs.mkdirSync(dir, { recursive: true });
fs.mkdirSync(out, { recursive: true });
const frontendDir = path.resolve(
    process.env.GENOS_FRONTEND_DIR || path.join(ROOT, "../../genos-frontend"),
);

if (scene.ai && !flags.ai && !flags["render-only"]) {
    console.error(
        `${name} films a real Genos AI answer. Each take is billed: add --ai to allow it.`,
    );
    process.exit(2);
}
if (!flags["render-only"] && scene.public) {
    // Filmed on the public demo, as a visitor would use it: nothing to build or start here.
    await record({ ...cfg, web: scene.public }, scene, sceneDir, dir);
} else if (!flags["render-only"]) {
    const dist = buildFrontend(cfg, { rebuild: flags.rebuild });
    const web = await serve(dist, cfg.base);
    // Stopped by hand: still take the stack down.
    for (const signal of ["SIGINT", "SIGTERM"])
        process.once(signal, () => {
            if (!flags["keep-up"]) down(cfg);
            process.exit(130);
        });
    try {
        up(cfg);
        await record(cfg, scene, sceneDir, dir);
    } finally {
        web.close();
        web.closeAllConnections();
        if (!flags["keep-up"]) down(cfg);
    }
}

const take = JSON.parse(fs.readFileSync(path.join(dir, "take.json"), "utf8"));
const fps = scene.fps ?? 60;
const spec = {
    length: scene.length,
    window: scene.window ?? { width: 1280, height: 720 },
    ...scene.film(take.points),
};
const film = compose(dir, spec, frontendDir);
footage(dir, fps, footageSeconds(spec), path.join(film, "assets/ui.mp4"));

const full = path.join(out, `${name}-1080p${fps}.mp4`);
render(film, fps, full, path.join(cfg.work, "home"));
const web = path.join(out, `${name}-web.mp4`);
const size = webExport(full, web, spec.length, dir);
poster(full, scene.posterAt ?? 0, path.join(out, `${name}-poster.png`));
contactSheet(full, spec.length, path.join(out, `${name}-contact-sheet.png`), {
    // A long film: a still a second, or the picture gets too tall to look at.
    perSecond: spec.length > 30 ? 1 : 2,
});
console.log(`\nDone: ${out}\nWeb copy: ${(size / 1000).toFixed(0)} kB`);
