// One turn of a session: waits for the whole answer, and answers what Claude asks on the way.
import fs from "node:fs";
import path from "node:path";
import { sleep } from "../../terminal/session.mjs";

/** Every question Claude asks is answered with its first choice, the one it recommends. */
export async function run(claude, name, { seconds = 420, read = 2500 } = {}) {
    const busy = () => /esc to interrupt/.test(claude.screen());
    for (let turn = 1; turn <= 10; turn++) {
        for (let i = 0; i < 50 && !busy(); i++) await sleep(100);
        const end = Date.now() + seconds * 1000;
        for (let idle = 0; idle < 30; idle = busy() ? 0 : idle + 1) {
            if (Date.now() > end) throw new Error(`Claude still works after ${seconds} s`);
            await sleep(100);
        }
        if (/Do you want to proceed/.test(claude.screen())) {
            claude.mark(`${name}Asks${turn}`);
            await sleep(read);
        } else if (/enter to select/i.test(claude.screen())) {
            claude.mark(`${name}Asks${turn}`);
            await sleep(read);
        } else break;
        console.log(`--- ${name} question ${turn} ---\n${claude.screen()}`);
        claude.mark(`${name}Picks${turn}`);
        claude.press("enter");
        await sleep(600);
    }
    await claude.quiet(900, 5);
    claude.mark(`${name}Done`);
}

/** Where `/genos:setup` writes the rules, in the home of the take. */
const RULES = [".claude/rules/genos.md", ".claude/CLAUDE.md"];
export const rulesWritten = (home) =>
    RULES.some((f) => {
        const file = path.join(home, f);
        return fs.existsSync(file) && fs.readFileSync(file, "utf8").includes("genos-rules:begin");
    });

/**
 * `/genos:setup` asks one question at a time, in plain words. Answers them as somebody who builds
 * websites would, until the rules are written. Returns the screen on which it said yes. Marks `setup`, `setupSent`, `setupDone`, then for
 * each answer `ask<n>` (typing), `reply<n>` (sent) and `reply<n>Done`.
 */
export async function setUp(claude, home, ms = 60) {
    claude.mark("setup");
    claude.paste("/genos:setup");
    await sleep(1200);
    claude.mark("setupSent");
    claude.press("enter");
    await run(claude, "setup");
    let yes;
    for (let n = 1; n <= 8 && !rulesWritten(home); n++) {
        // The last answer of Claude: what it asks now.
        const asked = claude.history().split(/^● /m).at(-1);
        console.log(`--- setup asks ${n} ---\n${asked.trimEnd()}`);
        const answer = /yes\s*\/\s*no|\(yes|write (this|it|these)[^?]*\?/i.test(asked)
            ? "yes"
            : /kind of work|what (do|does) (you|your)|your work/i.test(asked)
              ? "Software: I build websites."
              : /several agents|agents at once|subagents/i.test(asked)
                ? "No, one at a time."
                : /where (should|do|the rules)|\bA\b.*\brecommend/i.test(asked)
                  ? "A"
                  : "Go with what you recommend.";
        claude.mark(`ask${n}`);
        await claude.type(answer, ms);
        await sleep(600);
        claude.mark(`reply${n}`);
        if (answer === "yes") {
            claude.mark("yes");
            yes = claude.screen();
        }
        claude.press("enter");
        await run(claude, `reply${n}`);
    }
    if (!rulesWritten(home)) throw new Error("Setup did not write the rules");
    claude.mark("written");
    console.log(`--- setup end ---\n${claude.screen()}`);
    if (!yes) throw new Error("Setup wrote the rules without asking for a yes");
    return yes;
}
