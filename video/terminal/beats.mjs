// A film as a list of beats, for takes too long to time by hand. Each beat says what is in view
// (the terminal, the app or the words alone), from which moment of the session, for how long and
// with what words. `edit(take)` of a scene returns `storyboard(take, options, beats)`, and its
// `film(points)` returns `points.film`, so the take's own marks set every time.
//
// A beat: { len, mark, off, until, view, cap, click, rings }
//   view   ["term", scale, lastLine] | ["app", x, y, scale] (page px of the app in the middle) |
//          ["title", big, small]
//   mark   where in the session the beat starts (plus `off` seconds); none: where it was
//   until  a later mark: the session is sped up to get there within the beat, and the film says so
//   cap    the words from this beat on, until another beat has its own ("" clears them)
//   click  the name of a point of the app: the drawn cursor goes there and presses
//   rings  (take, place) => boxes in film set px to circle
import { AWAY, alone, off, placed } from "./look.mjs";
import { onStage } from "./cut.mjs";

const SLIDE = 0.4; // seconds for a window to come or go
const MIDDLE = [640, 288]; // film set px: above the band with the words

export const END_CARD = {
    line: "Your work organizes itself.",
    button: "Start free",
    address: "Genos helps keep it organized. genosai.dev",
    credit: 'Filmed with Claude Code and the Genos plugin. Waiting is cut or sped up. Music: "Inspired" by Kevin MacLeod (incompetech.com), CC BY 4.0.', // prettier-ignore
};

export function storyboard(take, { app, css, endLength = 4.5, end = END_CARD }, list) {
    const rows = take.terminal.rows;
    const m = take.marks;
    const points = take.app.points;
    const at = (name) => {
        if (m[name] === undefined) throw new Error(`The session has no mark ${name}`);
        return m[name];
    };
    const place = ([kind, a, b, c]) =>
        kind === "term" ? alone(rows, b, a ?? 1.9) : placed(app, [a, b], MIDDLE, c);

    // A zoomed app window is wider than the set: it waits far enough to the right to be unseen.
    const park = (window) => off(window, Math.max(1900, 1340 + (app.width * window[2]) / 2));

    const beats = list.filter(Boolean);
    const cuts = [];
    const termKeys = [];
    const appKeys = [];
    const cursor = [[0, ...AWAY]];
    const ripples = [];
    const captions = [];
    const badges = [];
    const rings = [];
    const titles = [];
    let t = 0;
    let session = beats.find((x) => x.mark) ? at(beats.find((x) => x.mark).mark) - 5 : 0;
    let played = session; // where the session stands when the beat before ends
    // Each window starts where it will first stand, moved aside.
    const firstTerm = beats.find((x) => x.view[0] === "term");
    const firstApp = beats.find((x) => x.view[0] === "app");
    let term = off(place(firstTerm.view), -800);
    let win = park(place(firstApp.view));

    for (const beat of beats) {
        const kind = beat.view[0];
        const start = Math.max(beat.mark ? at(beat.mark) + (beat.off ?? 0) : played, session);
        const stop = beat.until ? at(beat.until) + (beat.untilOff ?? 0) : undefined;
        const rate = stop === undefined ? (beat.rate ?? 1) : Math.max(1, (stop - start) / beat.len); // prettier-ignore
        cuts.push([t, start, rate]);
        // Reached `until` before the beat ends: the picture stays there.
        const early = stop !== undefined && stop >= start && stop - start < beat.len - 0.01;
        if (early) cuts.push([t + Math.max(stop - start, 0.01), stop, 0]);

        // Said in the picture: time was sped up, or waiting was left out.
        if (rate >= 2)
            badges.push({ text: "Sped up", right: 40, y: 34, in: t + 0.2, out: t + beat.len - 0.1 }); // prettier-ignore
        else if (t > 0 && start - played > 20)
            badges.push({ text: "Waiting cut", right: 40, y: 34, in: t + 0.1, out: t + 2 });

        const nextTerm = kind === "term" ? place(beat.view) : off(term, -800);
        const nextWin = kind === "app" ? place(beat.view) : park(win);
        termKeys.push([t, ...term], [t + SLIDE, ...nextTerm]);
        appKeys.push([t, ...win], [t + SLIDE, ...nextWin]);
        term = nextTerm;
        win = nextWin;

        if (kind === "title") titles.push({ at: t + 0.15, out: t + beat.len - 0.3, big: beat.view[1], small: beat.view[2] }); // prettier-ignore
        if (beat.cap !== undefined) {
            const open = captions.findLast((x) => x.out === undefined);
            if (open) open.out = t - 0.15;
            if (beat.cap) captions.push({ at: t + 0.1, text: beat.cap });
        }
        if (beat.click) {
            const spot = onStage(points[beat.click], nextWin, app);
            const press = t + beat.len - 0.25;
            cursor.push([t + SLIDE, ...AWAY], [press - 0.15, ...spot], [t + beat.len, ...spot], [t + beat.len + 0.35, ...AWAY]); // prettier-ignore
            ripples.push(press);
        }
        for (const box of beat.rings?.(take, kind === "title" ? null : nextWin, nextTerm) ?? [])
            rings.push({ ...box, in: t + 0.7 + (box.after ?? 0), out: t + beat.len - 0.1 });

        played = Math.min(start + beat.len * rate, stop ?? Infinity);
        // No later beat may start before the last moment already shown.
        session = early ? stop : start;
        t += beat.len;
    }
    // Only the words before the end card stay to the end.
    const open = captions.findLast((x) => x.out === undefined);
    if (open) open.out = t - 0.2;

    // The titles are captions of their own, in the middle of the picture.
    let style = css;
    const words = [...captions];
    for (const x of titles) {
        style += `#cap${words.length} { top: 380px; font-size: 128px; }`;
        words.push({ at: x.at, out: x.out, text: x.big });
        if (x.small) {
            style += `#cap${words.length} { top: 560px; font-size: 60px; font-weight: 500; color: #5b4f7a; }`; // prettier-ignore
            words.push({ at: x.at + 0.4, out: x.out, text: x.small });
        }
    }

    take.app.points.film = {
        length: Math.round((t + endLength) * 10) / 10,
        css: style,
        camera: [[0, 640, 360, 1]],
        cursor: cursor.sort((a, b) => a[0] - b[0]),
        ripples,
        captions: words,
        badges,
        rings,
        end: { at: t, ...end },
    };
    return { cuts, terminal: termKeys, app: appKeys };
}
