// Writes the HyperFrames composition (film/index.html) of one take.
import fs from "node:fs";
import path from "node:path";

const escape = (s) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");

/** "One date *slips.*" -> one span per word; *accent* and !alert! words are coloured, and a line
 * break stays one. */
export function words(text) {
    if (text.includes("\n")) return text.split("\n").map(words).join("<br>");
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

/** Which window is whose: the app's own round mark and a name. `x`, `y` are film px of its left top
 * corner (`right` instead of `x`: from the right edge), or page px with `world`, and then it moves
 * with the footage. */
function badge(b, i) {
    const mark = b.mark ? `<img src="assets/${b.mark}.png" alt="">` : "";
    return `<div id="badge${i}" class="badge${b.world ? " small" : ""}${b.mark ? "" : " ink"}" style="${b.right === undefined ? `left:${b.x}` : `right:${b.right}`}px;top:${b.y}px">${mark}${escape(b.text)}</div>`;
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
    // `panels`: a scene's own drawing over the footage, for what is not a screen of a product.
    const panels = (spec.panels || [])
        .map(
            (p, i) =>
                `<div id="panel${i}" class="panel clip" data-start="${p.in}" data-duration="${round(p.out + 0.3 - p.in)}" data-track-index="3">${p.html}</div>`,
        )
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
    const badges = (spec.badges || []).map((b, i) => ({ ...b, html: badge(b, i) }));
    const badgesIn = (world) => badges.filter((b) => !!b.world === world).map((b) => b.html).join(""); // prettier-ignore
    // `title`: a headline above the line; `note`: small words under the address.
    const title = spec.end?.title ? `<div id="title">${escape(spec.end.title)}</div>` : "";
    const extra = ["button", "address", "note"].map(
        (id) => spec.end?.[id] && `<div id="${id}">${escape(spec.end[id])}</div>`,
    );
    const credit = spec.end?.credit ? `<div id="credit">${escape(spec.end.credit)}</div>` : "";
    const endCard = spec.end
        ? `<div id="end" class="clip" data-start="${spec.end.at}" data-duration="${round(spec.length - spec.end.at)}" data-track-index="2">
<div id="endbg"></div>
<div id="endin"><div id="lock"><img src="assets/genos-logo.png" alt=""><span>Genos</span></div>${title}<div id="line">${escape(spec.end.line)}</div>${extra.filter(Boolean).join("")}</div>${credit}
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
${marks}${rings}${badgesIn(true)}<div id="ripple"></div>
<svg id="cursor" viewBox="0 0 24 24"><path d="M3 2l17 9.6-7.6 1.9L8.6 21z" fill="#14101f" stroke="#fff" stroke-width="1.7" stroke-linejoin="round"/></svg>
</div></div></div>
${panels}
${badgesIn(false)}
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
    copy(path.join(frontendDir, "public/ai-apps/claude-192.png"), "claude.png");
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
