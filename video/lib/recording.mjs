// Turns pieces of a screen recording into the pictures of a take, cropped and painted over.
import fs from "node:fs";
import path from "node:path";
import ffmpeg from "ffmpeg-static";
import { run } from "./stack.mjs";

export const FPS = 60;
export const SIZE = { width: 2560, height: 1440 };
/** The scene's window: places in `film` are in these pixels. */
export const WINDOW = { width: 1280, height: 720 };

/**
 * A shot is `{ at, from, to, speed, view, paint, fade }`: from film time `at` it shows the
 * recording from `from` to `to` seconds (`to` left out: a still of `from`). `view` is
 * [x, y, width] of the recording's pixels and is always 16:9. `paint` covers boxes,
 * [x, y, width, height, colour], before the crop.
 */
export function check(shots, seconds) {
    if (!shots.length || shots[0].at !== 0) throw new Error("The first shot starts at 0");
    shots.forEach((s, i) => {
        const next = shots[i + 1]?.at ?? seconds;
        if (next <= s.at) throw new Error(`Shot ${i} has no time on screen`);
        if (i && s.from < (shots[i - 1].to ?? shots[i - 1].from))
            throw new Error(`Shot ${i} goes back in time`);
        if (s.to !== undefined && s.to <= s.from)
            throw new Error(`Shot ${i} ends before it starts`);
    });
}

/** Film pixels of the window for a point of the recording seen through `view`. */
export function seen([px, py], [x, y, width]) {
    const k = WINDOW.width / width;
    return [(px - x) * k, (py - y) * k];
}

export function filter({ speed = 1, view: [x, y, width], paint = [] }) {
    const height = Math.round((width * 9) / 16);
    return [
        `setpts=(PTS-STARTPTS)/${speed}`,
        `fps=${FPS}`,
        ...paint.map(([px, py, w, h, c]) => `drawbox=x=${px}:y=${py}:w=${w}:h=${h}:color=${c}:t=fill`), // prettier-ignore
        `crop=${width}:${height}:${x}:${y}`,
        `scale=${SIZE.width}:${SIZE.height}:flags=lanczos`,
    ].join(",");
}

/** Writes `dir/raw` and `dir/take.json`, as a filmed take has them. */
export function take(file, shots, seconds, dir) {
    check(shots, seconds);
    const raw = path.join(dir, "raw");
    fs.rmSync(raw, { recursive: true, force: true });
    fs.mkdirSync(raw, { recursive: true });
    const frames = shots.map((shot, i) => {
        const name = `${String(i).padStart(2, "0")}-`;
        const still = shot.to === undefined;
        run(ffmpeg, [
            "-v", "error", "-ss", String(shot.from),
            ...(still ? [] : ["-t", String(shot.to - shot.from)]),
            "-i", file, "-an", "-vf", filter(shot),
            ...(still ? ["-frames:v", "1"] : []),
            "-q:v", "2", path.join(raw, `${name}%05d.jpg`),
        ]); // prettier-ignore
        const files = fs.readdirSync(raw).filter((f) => f.startsWith(name)).sort(); // prettier-ignore
        if (!files.length) throw new Error(`Shot ${i}: nothing at ${shot.from} s of the recording`);
        return { at: shot.at, fade: shot.fade ?? 0, files };
    });
    fs.writeFileSync(path.join(dir, "take.json"), JSON.stringify({ points: {}, frames }));
}
