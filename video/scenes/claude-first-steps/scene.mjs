// A new person: signs up, follows the first steps, connects Claude Code with the plugin, gives one
// ordinary job and sees the first record. Two real Claude Code sessions in one empty home.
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
const JOB = "Plan a dark mode for my site, step by step.";
// What must never be in a take: the plugin's two reminders.
const REMINDERS = /rules aren't in your memory|before you finish|Stop hook/i;

const ROWS = 44;

export default {
    length: 174,
    fps: 30,
    posterAt: 3,
    newPerson: true,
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
        const inCode = page.getByText("In Claude Code", { exact: true });
        await inCode.waitFor({ timeout: 90_000 });
        await ctx.signedIn();
        await app.point("inCode", inCode);
        await snap("where", 1500);

        // The first steps.
        await inCode.click();
        const copyPlugin = page.getByRole("button", { name: "Copy the two plugin commands" });
        await copyPlugin.waitFor();
        await app.point("copyPlugin", copyPlugin);
        await snap("connect", 1500);
        await copyPlugin.click();
        await snap("copied", 500);

        // 1. What the Copy button gives is both lines: pasted as one, Claude Code refuses it.
        claude.mark("paste");
        claude.paste(COMMANDS.join("\n"));
        await sleep(1500);
        claude.mark("pasteEnter");
        claude.press("enter");
        await sleep(6000);
        const refused = /is not a valid/.test(claude.screen().replace(/\s+/g, " "));
        if (refused) {
            claude.mark("refused");
            await sleep(3500);
            // One Esc leaves the dialog, a second one leaves the plugin screen behind it.
            for (let i = 0; i < 3 && /esc to (cancel|close)/i.test(claude.screen()); i++) {
                claude.press("escape");
                await sleep(1500);
            }
            await claude.quiet(1200, 10);
            claude.mark("one");
            claude.paste(COMMANDS[0]);
            await sleep(900);
            claude.press("enter");
        }
        await claude.waitFor(/Added marketplace: genos/);
        await claude.waitFor(/plugin LSP servers/);
        claude.mark("added");
        await claude.quiet(900);
        claude.mark("two");
        if (refused) {
            claude.paste(COMMANDS[1]);
            await sleep(900);
            claude.press("enter");
        }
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
        await setUp(claude, set.home);
        const first = claude.history();

        // 4. A new session, and one ordinary job copied from the page. No word about Genos.
        await page.getByRole("button", { name: "Next", exact: true }).click();
        const copyJob = page.getByRole("button", { name: `Copy: ${JOB}` });
        await copyJob.waitFor();
        await snap("job", 1500);
        const jobStep = page.url();

        // One step by hand: Claude never makes a project on its own, and a new workspace has
        // sample projects only.
        await page.goto(new URL("/workspace/tasks", jobStep).href);
        const newProject = page.getByText("New Project", { exact: true });
        await newProject.waitFor({ timeout: 60_000 });
        await app.point("newProject", newProject);
        await snap("tasks", 3000);
        await newProject.click();
        const name = page.getByPlaceholder("Enter project name...");
        await name.waitFor();
        await snap("dialog", 600);
        await name.pressSequentially("Website", { delay: 60 });
        const createProject = page.getByRole("button", { name: "Create Project" });
        await app.point("createProject", createProject);
        await snap("named", 500);
        await createProject.click();
        await snap("project", 3000);

        await page.goto(jobStep);
        await copyJob.waitFor({ timeout: 60_000 });
        await app.point("copyJob", copyJob);
        await snap("jobAgain", 1500);
        await copyJob.click();
        await snap("jobCopied", 500);
        await claude.type("/exit", 90);
        claude.press("enter");
        await sleep(1500);
        claude.close();
        claude.close = () => {};
        const second = ctx.again();
        await second.waitFor(/← for agents|shortcuts|shift\+tab/, 40);
        await second.quiet(2500, 20);
        second.mark("fresh");
        await sleep(1500);
        second.mark("jobPaste");
        second.paste(JOB);
        await sleep(1500);
        second.mark("jobSent");
        second.press("enter");
        const done = page.getByRole("link", { name: "Open it" });
        const record = (async () => {
            await done.waitFor({ timeout: 600_000 });
            second.mark("record");
        })();
        app.roll();
        await run(second, "job", { seconds: 600 });
        await record;
        await app.stop();
        console.log(`--- job ---\n${second.screen()}`);
        await app.point("open", done);
        second.mark("recordFull");
        await snap("wrote", 2000);
        const tomorrow = page.getByText("Where did we stop, and what did we decide?");
        await tomorrow.scrollIntoViewIfNeeded();
        await snap("tomorrow", 800);
        await page.mouse.wheel(0, -2000);
        await snap("wroteTop", 800);
        await done.click();
        await page.waitForTimeout(6000);
        await snap("opened", 1000);
        join(claude, second);
        const all = `${first}\n${claude.history()}`;
        if (REMINDERS.test(all))
            throw new Error("A Genos reminder is on screen: film another take");
    },

    edit,
    film,
};
