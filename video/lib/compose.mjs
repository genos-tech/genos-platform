// Writes the HyperFrames composition (film/index.html) of one take.
import fs from "node:fs";
import path from "node:path";

const escape = (s) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");

/** "One date *slips.*" -> one span per word; *accent* and !alert! words are coloured. */
export function words(text) {
    return text
        .split(" ")
        .map((word) => {
            const [, mark, inner] = /^([*!])(.+)\1$/.exec(word) || [null, "", word];
            const html = escape(inner);
            if (mark === "*") return `<span class="w"><b>${html}</b></span>`;
            if (mark === "!") return `<span class="w"><b class="alert">${html}</b></span>`;
            return `<span class="w">${html}</span>`;
        })
        .join(" ");
}

/** A how-to's pill, bottom middle: a step's number in a purple disc and a few words, or words
 * alone on a dark pill (`tag`). `top` and `left` move it off what the step is about. */
function pill(c, i, end) {
    const number = c.step === undefined ? "" : `<i>${c.step}</i>`;
    const kind = `cap how clip${c.tag ? " tag" : ""}${c.top ? " at-top" : ""}${c.left ? " at-left" : ""}`;
    return `<div id="cap${i}" class="${kind}" data-start="${c.at}" data-duration="${Math.round((end - c.at) * 1000) / 1000}" data-track-index="1"><span class="w">${number}${escape(c.text)}</span></div>`;
}

/** How long the filmed app is on screen: until the end card, if the film has one, covers it. */
export const footageSeconds = (spec) =>
    spec.end ? Math.min(spec.end.at + 0.75, spec.length) : spec.length;

export function html(spec) {
    // Inline, so that the font's address is the page's own.
    const css = fs.readFileSync(path.resolve(import.meta.dirname, "../film/kit.css"), "utf8");
    const { width, height } = spec.window;
    const round = (n) => Math.round(n * 1000) / 1000;
    const captions = (spec.captions || [])
        .map((c, i) => {
            const last = spec.end ? spec.end.at + 0.2 : spec.length;
            const end = c.out !== undefined ? c.out + 0.25 : last;
            if (c.step !== undefined || c.tag) return pill(c, i, Math.min(end, spec.length));
            // `chip`: a white backing, for words over a busy screen. `y`: another height.
            const top = c.y !== undefined ? ` style="top:${c.y}px"` : "";
            const text = c.chip ? `<span class="chip">${words(c.text)}</span>` : words(c.text);
            return `<div id="cap${i}" class="cap clip"${top} data-start="${c.at}" data-duration="${round(end - c.at)}" data-track-index="1">${text}</div>`;
        })
        .join("\n");
    const marks = (spec.marks || [])
        .map(
            (m, i) =>
                `<div id="mark${i}" class="mark" style="left:${m.x}px;top:${m.y}px;width:${m.width}px"></div>`,
        )
        .join("");
    const rings = (spec.rings || [])
        .map(
            (r, i) =>
                `<div id="ring${i}" class="ring" style="left:${r.x}px;top:${r.y}px;width:${r.width}px;height:${r.height}px"></div>`,
        )
        .join("");
    const endCard = spec.end
        ? `<div id="end" class="clip" data-start="${spec.end.at}" data-duration="${round(spec.length - spec.end.at)}" data-track-index="2">
<div id="endbg"></div>
<div id="endin"><div id="lock"><img src="assets/genos-logo.png" alt=""><span>Genos</span></div><div id="line">${escape(spec.end.line)}</div></div>
</div>`
        : "";
    return `<!doctype html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=1920, height=1080" />
<script src="assets/gsap.min.js"></script>
<style>
${css}${spec.css ?? ""}</style>
</head>
<body>
<div id="root" data-composition-id="main" data-start="0" data-duration="${spec.length}" data-width="1920" data-height="1080">
<div id="stage"><div id="tilt"><div id="world" style="width:${width}px;height:${height}px" data-layout-allow-overflow>
<video id="ui" class="clip" src="assets/ui.mp4" muted playsinline data-start="0" data-duration="${footageSeconds(spec)}" data-track-index="0"></video>
${marks}${rings}<div id="ripple"></div>
<svg id="cursor" viewBox="0 0 24 24"><path d="M3 2l17 9.6-7.6 1.9L8.6 21z" fill="#14101f" stroke="#fff" stroke-width="1.7" stroke-linejoin="round"/></svg>
</div></div></div>
${captions}
${endCard}
</div>
<script>window.SPEC = ${JSON.stringify(spec).replace(/</g, "\\u003c")};</script>
<script src="assets/kit.js"></script>
</body>
</html>
`;
}

export function compose(dir, spec, frontendDir) {
    const film = path.join(dir, "film");
    const assets = path.join(film, "assets");
    fs.mkdirSync(assets, { recursive: true });
    const root = path.resolve(import.meta.dirname, "..");
    const copy = (from, name) => fs.copyFileSync(from, path.join(assets, name));
    copy(path.join(root, "node_modules/gsap/dist/gsap.min.js"), "gsap.min.js");
    copy(path.join(root, "film/kit.js"), "kit.js");
    // The product's own logo and typeface, from the frontend that was filmed.
    copy(path.join(frontendDir, "public/genos-logo.png"), "genos-logo.png");
    copy(
        path.join(
            frontendDir,
            "node_modules/@fontsource-variable/geist/files/geist-latin-wght-normal.woff2",
        ),
        "geist.woff2",
    );
    fs.writeFileSync(path.join(film, "index.html"), html(spec));
    return film;
}
