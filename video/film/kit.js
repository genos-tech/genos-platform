// Draws a scene's film from window.SPEC: camera, cursor, click ripples, underlines, captions and
// the end card, all on one paused GSAP timeline that HyperFrames seeks frame by frame.
(() => {
    const S = window.SPEC;
    const $ = (id) => document.getElementById(id);
    const io = (p) =>
        p <= 0 ? 0 : p >= 1 ? 1 : p < 0.5 ? 4 * p * p * p : 1 - (-2 * p + 2) ** 3 / 2;
    // [time, values...]: holds, then eases to the next key.
    const keys = (ks, t) => {
        if (t <= ks[0][0]) return ks[0].slice(1);
        for (let i = 1; i < ks.length; i++)
            if (t <= ks[i][0]) {
                const a = ks[i - 1],
                    b = ks[i],
                    p = io((t - a[0]) / (b[0] - a[0]));
                return a.slice(1).map((v, j) => v + (b[j + 1] - v) * p);
            }
        return ks[ks.length - 1].slice(1);
    };
    const fit = 1920 / S.window.width; // zoom 1 = the app window fills the frame
    const draw = (t) => {
        const [cx, cy, z, ry = 0, rx = 0] = keys(S.camera, t),
            s = fit * z;
        $("tilt").style.transform = `rotateX(${rx}deg) rotateY(${ry}deg)`;
        $("world").style.transform = `translate(${960 - cx * s}px, ${540 - cy * s}px) scale(${s})`;
        const [x, y] = keys(S.cursor, t);
        const down = (S.presses || []).some(([a, b]) => t > a && t < b) ? 0.86 : 1;
        const k = (down * 1.9) / Math.pow(s / fit, 0.55) / fit;
        $("cursor").style.transform = `translate(${x}px, ${y}px) scale(${k})`;
        const since = (S.ripples || []).map((c) => (t - c) / 0.5).find((p) => p >= 0 && p <= 1);
        $("ripple").style.opacity = since === undefined ? 0 : 1 - since;
        $("ripple").style.transform =
            `translate(${x}px, ${y}px) scale(${0.3 + 1.1 * (since || 0)})`;
        (S.marks || []).forEach((m, i) => {
            const p = t < m.out ? io((t - m.in) / 0.5) : 1 - io((t - m.out) / 0.35);
            $(`mark${i}`).style.transform = `scaleX(${p})`;
        });
        (S.badges || []).forEach((b, i) => {
            const on = io((t - b.in) / 0.35),
                off = io((t - b.out) / 0.25);
            $(`badge${i}`).style.opacity = Math.max(0, on - off);
            $(`badge${i}`).style.transform = `scale(${(b.world ? 0.3 : 1) * (0.8 + 0.2 * on)})`;
        });
        (S.rings || []).forEach((r, i) => {
            const on = io((t - r.in) / 0.4),
                off = io((t - r.out) / 0.3);
            $(`ring${i}`).style.opacity = Math.max(0, on - off);
            $(`ring${i}`).style.transform = `scale(${1 + Math.min(0.6, 24 / r.width) * (1 - on)})`;
        });
    };
    const clock = {
        v: 0,
        get t() {
            return this.v;
        },
        set t(v) {
            this.v = v;
            draw(v);
        },
    };
    const tl = gsap.timeline({ paused: true });
    tl.to(clock, { t: S.length, duration: S.length, ease: "none" }, 0);
    (S.captions || []).forEach((c, i) => {
        if (c.chip) {
            tl.fromTo(`#cap${i} .chip`, { opacity: 0 }, { opacity: 1, duration: 0.25 }, c.at);
            if (c.out !== undefined)
                tl.to(`#cap${i} .chip`, { opacity: 0, duration: 0.22 }, c.out + 0.03);
        }
        tl.fromTo(
            `#cap${i} .w`,
            { y: 46, opacity: 0, filter: "blur(10px)" },
            {
                y: 0,
                opacity: 1,
                filter: "blur(0px)",
                duration: 0.5,
                ease: "power3.out",
                stagger: 0.07,
            },
            c.at,
        );
        if (c.out !== undefined)
            tl.to(
                `#cap${i} .w`,
                {
                    y: -26,
                    opacity: 0,
                    filter: "blur(8px)",
                    duration: 0.22,
                    ease: "power2.in",
                    stagger: 0.02,
                },
                c.out,
            );
    });
    (S.panels || []).forEach((p, i) => {
        tl.fromTo(
            `#panel${i}`,
            { y: 60, opacity: 0 },
            { y: 0, opacity: 1, duration: 0.45, ease: "power3.out" },
            p.in,
        );
        tl.to(`#panel${i}`, { opacity: 0, duration: 0.25, ease: "power2.in" }, p.out);
    });
    // A film without an end card ends on the app.
    const at = S.end?.at;
    if (S.end) {
        tl.fromTo(
            "#endbg",
            { clipPath: "circle(0% at 50% 50%)" },
            { clipPath: "circle(120% at 50% 50%)", duration: 0.55, ease: "power3.inOut" },
            at,
        );
        tl.fromTo(
            "#lock",
            { scale: 0.8, opacity: 0 },
            { scale: 1, opacity: 1, duration: 0.5, ease: "back.out(1.6)" },
            at + 0.17,
        );
        if (S.end.title)
            tl.fromTo(
                "#title",
                { y: 24, opacity: 0 },
                { y: 0, opacity: 1, duration: 0.4, ease: "power3.out" },
                at + 0.28,
            );
        tl.fromTo(
            "#line",
            { y: 24, opacity: 0 },
            { y: 0, opacity: 1, duration: 0.4, ease: "power3.out" },
            at + 0.35,
        );
        // What to do next stands a beat later.
        ["button", "address", "note", "credit"].forEach((id, i) => {
            if (S.end[id])
                tl.fromTo(
                    `#${id}`,
                    { y: 20, opacity: 0 },
                    { y: 0, opacity: 1, duration: 0.4, ease: "power3.out" },
                    at + 1 + i * 0.12,
                );
        });
    }
    window.__timelines = window.__timelines || {};
    window.__timelines.main = tl;
    draw(0);
})();
