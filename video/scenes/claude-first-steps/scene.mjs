// A new person: signs up, follows the first steps, connects Claude Code with the plugin, gives one
// ordinary job and sees the first record. Two real Claude Code sessions in one empty home, with the
// plugin's hooks on, as a new person has them.
import fs from "node:fs";
import path from "node:path";
import { join } from "../../terminal/second.mjs";
import { sleep } from "../../terminal/session.mjs";
import { installed, signIn, verifyLink } from "../../terminal/shoot.mjs";
import { film, edit } from "./film.mjs";
import { run, setUp } from "./run.mjs";

const WHO = {
    name: "Sam Rivera",
    email: "sam.rivera@example.com",
    password: "Film-demo-visitor-1",
};
const COMMANDS = ["/plugin marketplace add genos-tech/genos-claude-plugin", "/plugin install genos@genos"]; // prettier-ignore
const CHOICE = "In Claude Code, in a terminal";
const JOB = "Plan a dark mode for my site, step by step.";
// What must never be in a take: the plugin's reminders.
const REMINDERS = /aren'tin(your)?(user)?memory|beforeyoufinish|stop(hook)?says/i;
/** Everything the terminal printed, without escapes or spaces: the screen alone forgets. */
const printed = (claude) =>
    claude.events
        .map(([, data]) => data)
        .join("")
        .replace(/\x1b\][^\x07\x1b]*(\x07|\x1b\\)|\x1b\[[0-9;?<>=]*[ -/]*[@-~]|\x1b./g, "")
        .replace(/\s+/g, "");

const ROWS = 44;

export default {
    length: 174,
    fps: 30,
    posterAt: 3,
    newPerson: true,
    hooks: true,
    app: { width: 900, height: 700 },
    folder: "website",
    terminal: { cols: 70, rows: ROWS },

    async perform(ctx, claude) {
        const { app, cfg, set } = ctx;
        const page = ctx.page;
        fs.cpSync(path.join(import.meta.dirname, "site"), set.project, { recursive: true });
        const snap = async (name, wait = 600) => {
            await page.waitForTimeout(wait);
            claude.mark(name);
            await app.shot();
        };

        // The account: the real sign-up form, the real email, the real sign-in.
        await snap("signup", 1200);
        await page.getByPlaceholder("Enter your name").fill(WHO.name);
        await snap("signupName", 200);
        await page.getByPlaceholder("Enter your email").fill(WHO.email);
        await snap("signupEmail", 200);
        await page.getByPlaceholder("Create a password").fill(WHO.password);
        await page.getByPlaceholder("Confirm your password").fill(WHO.password);
        await page.getByRole("checkbox").check({ position: { x: 10, y: 22 } });
        const create = page.getByRole("button", { name: "Create Account" });
        await create.scrollIntoViewIfNeeded();
        await app.point("create", create);
        await snap("signupFilled");
        await create.click();
        await page.getByText("Check your inbox").waitFor({ timeout: 30_000 });
        await snap("inbox", 900);
        await page.goto(await verifyLink(cfg, page));
        await page.waitForURL(/signin/, { timeout: 30_000 });
        await page.getByPlaceholder("Enter your email").fill(WHO.email);
        await page.getByPlaceholder("Enter your password").fill(WHO.password);
        const signInButton = page.getByRole("button", { name: "Sign In", exact: true });
        await app.point("signin", signInButton);
        await snap("signin", 900);
        await signInButton.click();
        const inCode = page.getByText(CHOICE, { exact: true });
        await inCode.waitFor({ timeout: 90_000 });
        await ctx.signedIn();
        await app.point("inCode", inCode);
        await snap("where", 1500);

        // The first steps.
        await inCode.click();

        // 1. The plugin: each command has its own Copy button. What the button put on the
        // clipboard is what gets pasted.
        const copy = async (name, command) => {
            const button = page.getByRole("button", { name: `Copy: ${command}` });
            await button.waitFor();
            await app.point(name, button);
            await snap(name, 1500);
            await button.click();
            await snap(`${name}Done`, 400);
            const copied = await page.evaluate(() => navigator.clipboard.readText());
            if (copied !== command) throw new Error(`The Copy button gave: ${copied}`);
            return copied;
        };
        const first = await copy("copyOne", COMMANDS[0]);
        claude.mark("one");
        claude.paste(first);
        await sleep(1500);
        claude.mark("oneSent");
        claude.press("enter");
        await claude.waitFor(/Added marketplace: genos/);
        await claude.waitFor(/plugin LSP servers/);
        claude.mark("added");
        await claude.quiet(900);
        const second = await copy("copyTwo", COMMANDS[1]);
        claude.mark("two");
        claude.paste(second);
        await sleep(1500);
        claude.mark("twoSent");
        claude.press("enter");
        await installed(claude);
        claude.mark("installed");
        await claude.quiet(1500);

        // 2. Sign in: the approval page opens in a second tab, as a browser would.
        const tab = await page.context().newPage();
        ctx.page = tab;
        let shown = false;
        await signIn(ctx, claude, {
            again: true,
            password: WHO.password,
            async onConsent(allow) {
                app.page = tab;
                shown = true;
                await app.point("allow", allow);
                claude.mark("consentShot");
                await app.shot();
                await sleep(1500);
            },
        });
        if (!shown) throw new Error("The approval page was not filmed");
        await sleep(1200);
        claude.mark("allowedShot");
        await app.shot();
        await tab.close();
        ctx.page = page;
        app.page = page;
        await page.bringToFront();
        const connected = page.getByText("Claude is connected.").last();
        await connected.waitFor({ timeout: 60_000 });
        await connected.scrollIntoViewIfNeeded();
        await snap("connected", 900);

        // 3. The rules: read, then yes.
        const copySetup = page.getByRole("button", { name: "Copy the setup command" });
        await copySetup.click();
        await snap("copiedSetup", 400);
        const yes = await setUp(claude, set.home);

        // 4. A new session, and one ordinary job copied from the page. No word about Genos.
        await page.getByRole("button", { name: "Next", exact: true }).click();
        const copyJob = page.getByRole("button", { name: `Copy: ${JOB}` });
        await copyJob.waitFor();
        await snap("job", 1500);
        await app.point("copyJob", copyJob);
        await snap("jobShot", 1000);
        await copyJob.click();
        await snap("jobCopied", 500);
        const job = await page.evaluate(() => navigator.clipboard.readText());
        if (job !== JOB) throw new Error(`The Copy button gave: ${job}`);
        await claude.type("/exit", 90);
        claude.press("enter");
        await sleep(1500);
        claude.close();
        claude.close = () => {};
        const next = ctx.again();
        await next.waitFor(/← for agents|shortcuts|shift\+tab/, 40);
        await next.quiet(2500, 20);
        next.mark("fresh");
        await sleep(1500);
        next.mark("jobPaste");
        next.paste(job);
        await sleep(1500);
        next.mark("jobSent");
        next.press("enter");
        const done = page.getByRole("link", { name: "Open it" });
        const record = (async () => {
            await done.waitFor({ timeout: 600_000 });
            next.mark("record");
        })();
        app.roll();
        await run(next, "job", { seconds: 600 });
        await record;
        await app.stop();
        console.log(`--- job ---\n${next.screen()}`);
        ctx.data = { yes, job: next.screen() };
        await app.point("open", done);
        next.mark("recordFull");
        await snap("wrote", 2000);
        const tomorrow = page.getByText("Where did we stop, and what did we decide?");
        await tomorrow.scrollIntoViewIfNeeded();
        await snap("tomorrow", 800);
        await page.mouse.wheel(0, -2000);
        await snap("wroteTop", 800);
        await done.click();
        await page.waitForTimeout(6000);
        await snap("opened", 1000);
        join(claude, next);
        const seen = REMINDERS.exec(printed(claude));
        if (seen) throw new Error(`A Genos reminder was printed (${seen[0]}): film another take`);
    },

    edit,
    film,
};
