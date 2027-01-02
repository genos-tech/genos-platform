// npm run hero -- <music.mp3> [--film <name>] [--only <part>] [--join-only] [--order <parts>]
// Cuts a film for the home page from scene takes: hero/film.mjs, the hero film of six scenes, or
// hero/<name>.mjs with --film, written to out/<name>. Films nothing, uses no AI.
import fs from "node:fs";
import path from "node:path";
import { parseArgs } from "node:util";
import ffmpeg from "ffmpeg-static";
import { compose, footageSeconds } from "./lib/compose.mjs";
import { footage } from "./lib/footage.mjs";
import { contactSheet, poster, render, webExport } from "./lib/render.mjs";
import { ROOT, config, run } from "./lib/stack.mjs";
import { soundtrack } from "./lib/sound.mjs";
import { cut } from "./terminal/cut.mjs";

const { values: flags, positionals } = parseArgs({
    allowPositionals: true,
    options: {
        film: { type: "string" }, // another film than hero/film.mjs
        only: { type: "string" }, // render this part again, then join
        "join-only": { type: "boolean" },
        order: { type: "string" }, // another order of the parts, in a folder of its own
    },
});
const name = flags.film ?? "film";
// `loopPart`: a silent loop with a picture of its own, in place of pieces of the film (`LOOP`).
const { LOOP, ORDER, POSTER, film, loopPart } = await import(`./hero/${name}.mjs`);
const order = flags.order?.split(",") ?? ORDER;
const known = [...ORDER, ...(loopPart ? [loopPart.id] : [])];
const asked = [...order, ...(flags.only ? [flags.only] : [])].every((p) => known.includes(p));
const music = positionals[0] && path.resolve(positionals[0]);
if (!music || !fs.existsSync(music) || !asked) {
    console.error(
        `Usage: npm run hero -- <music.mp3> [--film <name>] [--only <part>] [--join-only] [--order <parts>]\nParts: ${ORDER.join(",")}`,
    );
    process.exit(2);
}
const FPS = 60;
const { parts, length, clicks } = film(order);
const cfg = config();
const folder = flags.film ?? "hero";
const work = path.join(cfg.work, folder === "hero" ? "hero" : `hero-${folder}`);
const out = path.join(ROOT, "out", flags.order ? `${folder}-${order.join("-")}` : folder);
fs.mkdirSync(out, { recursive: true });
const frontendDir = path.resolve(
    process.env.GENOS_FRONTEND_DIR || path.join(ROOT, "../../genos-frontend"),
);
const file = (part) => path.join(work, part.id, "part.mp4");

/** The scene's take, in a folder of its own: the scene's files stay as they are. */
async function prepare(part, dir) {
    const take = path.join(cfg.work, part.take);
    const link = (name) => {
        fs.rmSync(path.join(dir, name), { recursive: true, force: true });
        fs.symlinkSync(path.join(take, name), path.join(dir, name));
    };
    const missing = part.edit ? "session.json" : "take.json";
    if (!fs.existsSync(path.join(take, missing)))
        throw new Error(`No take of ${part.take} in ${take}. Film that scene first.`);
    if (part.edit) {
        link("session.json");
        link("app");
        await cut(part, dir, part.length);
    } else {
        link("raw");
        const { points, frames } = JSON.parse(
            fs.readFileSync(path.join(take, "take.json"), "utf8"),
        );
        fs.writeFileSync(
            path.join(dir, "take.json"),
            JSON.stringify({ points, frames: part.frames(frames) }),
        );
    }
}

for (const part of loopPart ? [...parts, loopPart] : parts) {
    if (flags["join-only"] || (flags.only && !part.id.startsWith(flags.only))) continue;
    console.log(`\n${part.id}: ${part.start} to ${part.start + part.length} s`);
    const dir = path.join(work, part.id);
    fs.mkdirSync(dir, { recursive: true });
    await prepare(part, dir);
    const { points } = JSON.parse(fs.readFileSync(path.join(dir, "take.json"), "utf8"));
    const spec = { window: { width: 1280, height: 720 }, ...part.film(points) };
    const page = compose(dir, spec, frontendDir);
    footage(dir, FPS, footageSeconds(spec), path.join(page, "assets/ui.mp4"));
    render(page, FPS, file(part), path.join(cfg.work, "home"));
}

const open = (loopPart ? [...parts, loopPart] : parts)
    .filter((p) => !fs.existsSync(file(p)))
    .map((p) => p.id);
if (open.length) {
    console.log(`Not joined yet, still to render: ${open.join(", ")}`);
    process.exit(0);
}
const list = path.join(work, "parts.txt");
fs.writeFileSync(list, parts.map((p) => `file '${file(p)}'\n`).join(""));
const silent = path.join(work, "silent.mp4");
run(ffmpeg, ["-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", list, "-c", "copy", silent]);

const sound = path.join(work, "sound.wav");
soundtrack(music, clicks, length, sound);
const full = path.join(out, "hero-1080p60.mp4");
const withSound = ["-v", "error", "-y", "-i", silent, "-i", sound, "-map", "0:v", "-map", "1:a"];
const aac = ["-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart"];
run(ffmpeg, [...withSound, "-c:v", "copy", ...aac, full]);
// The full film for the page, played on a click.
run(ffmpeg, [
    ...withSound, "-vf", "fps=30", "-c:v", "libx264", "-preset", "veryslow", "-crf", "24",
    "-pix_fmt", "yuv420p", ...aac, path.join(out, "hero-web.mp4"),
]); // prettier-ignore

let loop = loopPart && file(loopPart);
if (!loopPart) {
    loop = path.join(work, "loop.mp4");
    const pick = LOOP.map(([from, to]) => `between(t,${from},${to - 0.5 / FPS})`).join("+");
    run(ffmpeg, [
        "-v", "error", "-y", "-i", silent, "-vf", `select='${pick}',setpts=N/${FPS}/TB`,
        "-c:v", "libx264", "-preset", "fast", "-crf", "12", loop,
    ]); // prettier-ignore
}
const seconds = loopPart?.length ?? LOOP.reduce((sum, [from, to]) => sum + to - from, 0);
webExport(loop, path.join(out, "hero-loop.mp4"), seconds, work, {
    width: 1920,
    megabytes: 1.75,
});
poster(silent, POSTER, path.join(out, "hero-poster.png"));
poster(loop, loopPart?.posterAt ?? 0, path.join(out, "hero-loop-poster.png"));
if (loopPart) contactSheet(loop, seconds, path.join(out, "hero-loop-contact-sheet.png"));
contactSheet(silent, length, path.join(out, "hero-contact-sheet.png"), {
    perSecond: 1,
    across: 6,
});
for (const name of fs.readdirSync(out).sort())
    console.log(`${name}: ${(fs.statSync(path.join(out, name)).size / 1e6).toFixed(2)} MB`);
