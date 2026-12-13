// Shared looks a scene can add to its film (`css`).

/** Captions in a band at the bottom, for scenes where the app fills the whole frame: a soft white
 * fade keeps them readable over it. */
export const captionBand = `
#stage::after {
    content: "";
    position: absolute;
    inset: auto 0 0 0;
    height: 400px;
    background: linear-gradient(to bottom, rgba(255, 255, 255, 0), #fff 46%);
}
.cap {
    top: auto;
    bottom: 64px;
    font-size: 96px;
}
`;

/** A ring around a box ([x, y, width, height]) with some air. */
export const ring = ([x, y, width, height], from, to, air = 5) => ({
    x: x - air,
    y: y - air,
    width: width + 2 * air,
    height: height + 2 * air,
    in: from,
    out: to,
});

/** The box of the first visible place where the page shows `text`: [x, y, width, height]. */
export const textBox = (page, text) =>
    page.evaluate((wanted) => {
        const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
        while (walk.nextNode()) {
            const at = walk.currentNode.data.indexOf(wanted);
            if (at < 0) continue;
            const range = document.createRange();
            range.setStart(walk.currentNode, at);
            range.setEnd(walk.currentNode, at + wanted.length);
            const r = range.getBoundingClientRect();
            const on = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2);
            if (on && walk.currentNode.parentElement.contains(on))
                return [r.x, r.y, r.width, r.height];
        }
        throw new Error(`Not on screen: ${wanted}`);
    }, text);

/** Camera keys moved, where needed, so that the frame never leaves the window. Below the window it
 * may go as far as the caption band hides it, which lifts what is low on the page into view. */
export const inside = (keys, { width, height } = { width: 1280, height: 720 }) =>
    keys.map(([t, x, y, zoom, ...turn]) => {
        // The frame in page px. Zoom 1 shows the whole width, and a frame is 16:9.
        const w = width / zoom;
        const h = (w * 9) / 16;
        const keep = (v, low, high) => Math.min(Math.max(v, low), high);
        const below = height - h / 2 + h * 0.19;
        return [t, keep(x, w / 2, width - w / 2), keep(y, h / 2, below), zoom, ...turn];
    });

/** For a screen recording: the footage sits a little smaller and the words stand under it, so no
 * word covers the product. */
export const framed = `
.cap {
    left: 0;
    width: 1920px;
    text-align: center;
    top: 898px;
    font-size: 88px;
}
.cap .chip {
    margin-left: 0;
    padding: 4px 40px 14px;
}
`;

/** The camera that goes with `framed`: the whole window, above the words. */
export const framedCamera = [[0, 640, 431, 0.78]];
