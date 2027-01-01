// npm run score -- <scene> <music.mp3>   puts the music and the click sounds on a rendered clip.
// The music is not in the repo: its credit stands on the film's end card.
import fs from "node:fs";
import path from "node:path";
import ffmpeg from "ffmpeg-static";
import { soundtrack } from "./lib/sound.mjs";
import { ROOT, config, run } from "./lib/stack.mjs";

const [name, music] = process.argv.slice(2);
const file = path.join(ROOT, "scenes", name ?? "", "scene.mjs");
if (!music || !fs.existsSync(file) || !fs.existsSync(music)) {
    console.error("Usage: npm run score -- <scene> <music.mp3>");
    process.exit(2);
}
const scene = (await import(file)).default;
const dir = path.join(config().work, name);
const out = path.join(ROOT, "out", name);
const { points } = JSON.parse(fs.readFileSync(path.join(dir, "take.json"), "utf8"));
const wav = path.join(dir, "sound.wav");
const film = scene.film(points);
soundtrack(music, film.ripples ?? [], film.length ?? scene.length, wav);

const full = path.join(out, `${name}-1080p${scene.fps ?? 60}.mp4`);
const join = (video, target, codec) =>
    run(ffmpeg, ["-v", "error", "-y", "-i", video, "-i", wav, "-map", "0:v", "-map", "1:a",
        ...codec, "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", target]); // prettier-ignore
join(full, path.join(out, `${name}-1080p-music.mp4`), ["-c:v", "copy"]);
join(full, path.join(out, `${name}-web-music.mp4`), ["-vf", "scale=1280:-2:flags=lanczos,fps=30", "-c:v", "libx264", "-preset", "slow", "-crf", "24", "-pix_fmt", "yuv420p"]); // prettier-ignore
console.log(`Done: ${out}`);
