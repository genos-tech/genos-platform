// Turns a take's photographs into one clip that lasts as long as the scene says.
import fs from "node:fs";
import path from "node:path";
import ffmpeg from "ffmpeg-static";
import { run } from "./stack.mjs";

/** Which picture each output frame shows: a file name, or two names and a blend weight. */
export function plan(frames, fps, seconds) {
    const out = [];
    for (let i = 0; i < Math.round(seconds * fps); i++) {
        const t = i / fps;
        let index = 0;
        while (index + 1 < frames.length && t >= frames[index + 1].at - 1e-9) index++;
        const { at, fade, files } = frames[index];
        const k = Math.min(Math.round((t - at) * fps), files.length - 1);
        const file = files[Math.max(k, 0)];
        const p = fade ? (t - at) / fade : 1;
        if (p < 1 && index > 0)
            out.push({ from: frames[index - 1].files.at(-1), to: file, p: p * p * (3 - 2 * p) });
        else out.push({ to: file });
    }
    return out;
}

export function footage(dir, fps, seconds, target) {
    const { frames } = JSON.parse(fs.readFileSync(path.join(dir, "take.json"), "utf8"));
    const raw = path.join(dir, "raw");
    const seq = path.join(dir, "seq");
    fs.rmSync(seq, { recursive: true, force: true });
    fs.mkdirSync(seq);
    plan(frames, fps, seconds).forEach(({ from, to, p }, i) => {
        const out = path.join(seq, `${String(i).padStart(5, "0")}.jpg`);
        if (!from) return fs.symlinkSync(path.join(raw, to), out);
        run(ffmpeg, [
            "-v", "error", "-i", path.join(raw, from), "-i", path.join(raw, to),
            "-filter_complex", `blend=all_expr='A*${1 - p}+B*${p}'`,
            "-frames:v", "1", "-q:v", "2", out,
        ]); // prettier-ignore
    });
    run(ffmpeg, [
        "-v", "error", "-y", "-framerate", String(fps), "-i", path.join(seq, "%05d.jpg"),
        "-vf", "scale=out_color_matrix=bt709:out_range=tv",
        "-c:v", "libx264", "-preset", "fast", "-crf", "14", "-g", "30", "-pix_fmt", "yuv420p",
        "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709", target,
    ]); // prettier-ignore
}
