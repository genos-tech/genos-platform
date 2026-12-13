// The sound of a film: its music from the first beat, and a soft click for every press.
import { spawnSync } from "node:child_process";
import ffmpeg from "ffmpeg-static";
import { run } from "./stack.mjs";

const FADE = 3;

/** The mix before its level is set. The click is made here: a short, low tap. */
export function mix(clicks, seconds) {
    const tap = "0.16*exp(-t*140)*sin(2*PI*1150*t)+0.1*exp(-t*90)*sin(2*PI*320*t)";
    // The same layout everywhere, or one mono click makes the whole mix mono.
    const stereo = "aformat=channel_layouts=stereo";
    const taps = clicks.map(
        (at, i) =>
            `aevalsrc='${tap}':d=0.08:s=48000,${stereo},adelay=${Math.round(at * 1000)}:all=1[c${i}]`,
    );
    return [
        `[0:a]atrim=0:${seconds},aresample=48000,${stereo},afade=t=out:st=${seconds - FADE}:d=${FADE}[m]`,
        ...taps,
        `[m]${clicks.map((_, i) => `[c${i}]`).join("")}amix=inputs=${clicks.length + 1}:normalize=0:duration=first[mix]`,
    ].join(";");
}

/** Writes a wav at -16 LUFS: measured first, then set by one gain, so the music keeps its shape. */
export function soundtrack(music, clicks, seconds, target) {
    const level = (filter, rest) =>
        ["-hide_banner", "-y", "-i", music, "-filter_complex", `${mix(clicks, seconds)};[mix]${filter}[out]`, "-map", "[out]", ...rest]; // prettier-ignore
    const heard = spawnSync(ffmpeg, level("ebur128", ["-f", "null", "-"]), { encoding: "utf8" });
    const loudness = Number(/Integrated loudness:\s+I:\s+(-?[\d.]+) LUFS/.exec(heard.stderr)?.[1]);
    if (!Number.isFinite(loudness)) throw new Error(`No loudness measured:\n${heard.stderr}`);
    run(ffmpeg, ["-v", "error", ...level(`volume=${(-16 - loudness).toFixed(2)}dB,alimiter=limit=0.84:level=0`, ["-ar", "48000", target])]); // prettier-ignore
}
