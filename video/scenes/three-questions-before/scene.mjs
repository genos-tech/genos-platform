// The first shot of hero/three-questions.mjs: the same three jobs in the same folder, typed into
// Claude Code without Genos. Only their first seconds are filmed, then the windows are closed.
import { signedInClaude } from "../../terminal/claude.mjs";
import { FOLDERS, JOBS, STAGGER, folder, shopFolder, terminal } from "../three-questions/scene.mjs";

const SECONDS = 20;
const wait = (seconds) => new Promise((r) => setTimeout(r, seconds * 1000));

export default {
    folder,
    terminal,
    claude: { model: "sonnet", plain: true, inside: FOLDERS.launch },

    prepare: (ctx) => shopFolder(ctx.set.project),

    async perform(ctx, claude) {
        const plain = {
            ...claude.size,
            clock: ctx.clock,
            model: "sonnet",
            plain: true,
        };
        const windows = {
            launch: claude,
            bug: await signedInClaude(ctx.set, { ...plain, inside: FOLDERS.bug }),
            suppliers: await signedInClaude(ctx.set, {
                ...plain,
                inside: FOLDERS.suppliers,
            }),
        };
        ctx.windows = windows;
        await Promise.all(
            Object.entries(JOBS).map(async ([name, text], i) => {
                await wait(i * STAGGER);
                const w = windows[name];
                w.mark(name);
                await w.type(text, 50);
                await wait(0.5);
                w.mark(`${name}Sent`);
                w.press("enter");
                await wait(SECONDS);
            }),
        );
    },
};
