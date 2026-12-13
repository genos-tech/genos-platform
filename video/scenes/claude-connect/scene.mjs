// Connect Claude Code: the two plugin commands, the sign-in, Allow. A real session, no AI call.
import { onStage } from "../../terminal/cut.mjs";
import { APP, AWAY, alone, css, left, off, right, still } from "../../terminal/look.mjs";
import { connect } from "../../terminal/shoot.mjs";

const T = { install: 1.9, mcp: 4.0, browser: 6.0, allow: 8.2, done: 8.75, end: 10.2 };
// The sign-in page in front of the terminal.
const [x, y, ...rest] = right(0.98, 790);
const RIGHT = [x, y + 78, ...rest];

export default {
    length: 12,
    posterAt: 7.4,
    clean: true,
    app: APP,

    async perform(ctx, claude) {
        await connect(ctx, claude, {
            async onConsent(allow) {
                await ctx.app.point("allow", allow);
                await ctx.app.shot();
            },
        });
    },

    edit({ marks: m }) {
        return {
            // [film time, session time, speed]
            cuts: [
                [0, m.start, 1.7],
                [T.install, m.install, 1.5],
                [T.mcp, m.mcp, 1.2],
                [T.browser - 0.5, m.pick - 0.02, 0],
                [T.browser, m.consent, 1],
                [T.allow + 0.05, m.confirmed - 0.01, 1],
                [T.done + 0.35, m.connected, 1],
            ],
            terminal: [
                [T.browser - 0.3, ...alone()],
                [T.browser + 0.4, ...left(26, 24, 1.02, 300).slice(0, 3), 0.45],
                [T.done, ...left(26, 24, 1.02, 300).slice(0, 3), 0.45],
                [T.done + 0.6, ...alone()],
            ],
            app: [
                [T.browser - 0.3, ...off(RIGHT)],
                [T.browser + 0.4, ...RIGHT],
                [T.done, ...RIGHT],
                [T.done + 0.6, ...off(RIGHT)],
            ],
        };
    },

    film({ allow }) {
        const at = allow ? onStage(allow, RIGHT, APP) : AWAY;
        return {
            css,
            camera: still,
            cursor: [
                [0, ...AWAY],
                [T.browser + 0.9, ...AWAY],
                [T.allow - 0.35, ...at],
                [T.done, ...at],
                [T.done + 0.5, ...AWAY],
            ],
            presses: [[T.allow - 0.1, T.allow + 0.08]],
            ripples: [T.allow],
            captions: [
                { at: 0.2, out: T.mcp - 0.15, text: "1. Install the *plugin*" },
                { at: T.mcp + 0.1, out: T.browser + 0.7, text: "2. Sign *in*" },
                { at: T.browser + 0.95, text: "3. Press *Allow*" },
            ],
            end: { at: T.end, line: "" },
        };
    },
};
