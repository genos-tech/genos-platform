// Renders the composition with HyperFrames and makes the web copy, poster and contact sheet.
import fs from "node:fs";
import path from "node:path";
import ffmpeg from "ffmpeg-static";
import ffprobe from "ffprobe-static";
import { chromium } from "playwright-core";
import { run } from "./stack.mjs";

const ROOT = path.resolve(import.meta.dirname, "..");
const HYPERFRAMES = path.join(ROOT, "node_modules/.bin/hyperframes");

/** No telemetry, no update check, no skill installs, and its settings kept inside .work. */
function hyperframesEnv(home) {
    // The same Chrome headless shell that Playwright installed beside its browser.
    const shell = chromium
        .executablePath()
        .replace(/chromium-(\d+).*$/, "chromium_headless_shell-$1/chrome-headless-shell-linux64/chrome-headless-shell")
        .replace("chrome-headless-shell-linux64", `chrome-headless-shell-${process.platform === "darwin" ? (process.arch === "arm64" ? "mac-arm64" : "mac-x64") : "linux64"}`); // prettier-ignore
    const browser = process.env.HYPERFRAMES_BROWSER_PATH || (fs.existsSync(shell) ? shell : "");
    return {
        ...process.env,
        HOME: home,
        HYPERFRAMES_NO_TELEMETRY: "1",
        DO_NOT_TRACK: "1",
        HYPERFRAMES_NO_UPDATE_CHECK: "1",
        HYPERFRAMES_SKIP_SKILLS: "1",
        HYPERFRAMES_FFMPEG_PATH: ffmpeg,
        HYPERFRAMES_FFPROBE_PATH: ffprobe.path,
        ...(browser && {
            HYPERFRAMES_BROWSER_PATH: browser,
            PRODUCER_HEADLESS_SHELL_PATH: browser,
        }),
        PATH: [path.dirname(ffmpeg), path.dirname(ffprobe.path), process.env.PATH].join(path.delimiter), // prettier-ignore
    };
}

export function render(film, fps, target, home) {
    // HyperFrames refuses a home that others can write to (a 002 umask makes such folders).
    fs.mkdirSync(home, { recursive: true });
    fs.chmodSync(home, 0o700);
    const env = hyperframesEnv(home);
    // Off twice: by the environment, and in the settings file it keeps under this home.
    run(HYPERFRAMES, ["telemetry", "disable"], { env });
    run(HYPERFRAMES, ["check"], { cwd: film, env });
    run(
        HYPERFRAMES,
        ["render", "--fps", String(fps), "--quality", "high", "--video-frame-format", "png",
         "--output", target], // prettier-ignore
        { cwd: film, env }
    );
}

/** A muted 720p30 web copy under 1 MB per 10 seconds: two passes, so the size is known beforehand. */
export function webExport(full, target, seconds, dir, { width = 1280, megabytes = 1 } = {}) {
    const limit = (seconds / 10) * megabytes * 1_000_000;
    const log = path.join(dir, "x264");
    // Hard cuts between a dark and a light picture can overshoot the asked rate: then ask for less.
    for (const share of [0.85, 0.75, 0.65]) {
        const kbps = Math.floor((share * megabytes * 1_000_000 * 8) / 10 / 1000);
        const common = [
            "-v", "error", "-y", "-i", full, "-an", "-c:v", "libx264", "-preset", "veryslow",
            "-vf", `scale=${width}:-2:flags=lanczos,fps=30`,
            "-b:v", `${kbps}k`, "-pix_fmt", "yuv420p", "-passlogfile", log,
        ]; // prettier-ignore
        run(ffmpeg, [...common, "-pass", "1", "-f", "null", "-"]);
        run(ffmpeg, [...common, "-pass", "2", "-movflags", "+faststart", target]);
        const size = fs.statSync(target).size;
        if (size <= limit) return size;
    }
    throw new Error(`${target} is over the budget of ${limit} bytes`);
}

export function poster(full, at, target) {
    run(ffmpeg, ["-v", "error", "-y", "-ss", String(at), "-i", full, "-frames:v", "1", target]);
}

/** A still every half second on one picture, four across, for review. */
export function contactSheet(full, seconds, target, { perSecond = 2, across = 4 } = {}) {
    const rows = Math.ceil(Math.round(seconds * perSecond) / across);
    run(ffmpeg, [
        "-v", "error", "-y", "-i", full,
        "-vf", `fps=${perSecond},scale=640:-1,tile=${across}x${rows}`, "-frames:v", "1", "-update", "1", target,
    ]); // prettier-ignore
}
