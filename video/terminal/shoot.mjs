// Films one session: Claude Code in a terminal and the Genos app in a browser, on one clock.
import fs from "node:fs";
import path from "node:path";
import { apiLogs, config, djangoShell, serve, up } from "../lib/stack.mjs";
import { AppCamera } from "./app.mjs";
import {
    cleanClaude,
    collectTranscript,
    genosToken,
    newPersonClaude,
    openedUrl,
    set,
    signedInClaude,
} from "./claude.mjs";
import { sleep } from "./session.mjs";

const PASSWORD = "film-demo-visitor";

/** Types the plugin's two commands and signs in, as the Quick start page says. */
export async function connect(ctx, claude, options = {}) {
    claude.mark("start");
    await claude.type("/plugin marketplace add genos-tech/genos-claude-plugin", 30);
    await sleep(300);
    claude.press("enter");
    await claude.waitFor(/Added marketplace: genos/);
    await claude.waitFor(/plugin LSP servers/);
    claude.mark("added");
    await claude.quiet(900);
    claude.mark("install");
    await claude.type("/plugin install genos@genos", 40);
    await sleep(300);
    claude.press("enter");
    await installed(claude);
    await claude.waitFor(/1 plugin MCP server/);
    claude.mark("installed");
    await claude.quiet(1200);
    await signIn(ctx, claude, options);
}

/** Waits for the plugin to be installed. A signed-in Claude Code first shows the plugin and asks
 * where to install it; its first choice is "for you". */
export async function installed(claude) {
    await claude.waitFor(/Install for you|Successfully installed plugin/);
    if (/Successfully installed plugin/.test(claude.screen())) return;
    await claude.quiet(800);
    claude.mark("scope");
    await sleep(2500);
    claude.press("enter");
    await claude.waitFor(/Successfully installed plugin|Installed genos|✓ Installed/, 90);
}

/** `/mcp`, Authenticate, and Allow on Genos's own approval page in `ctx.page`. */
export async function signIn(
    ctx,
    claude,
    { onConsent, again = false, folders = ctx.set, password: secret = PASSWORD } = {}
) {
    const { page } = ctx;
    claude.mark("mcp");
    await claude.type("/mcp", 90);
    await sleep(500);
    claude.press("enter");
    await claude.waitFor(/needs sign-in/);
    claude.mark("servers");
    await sleep(900);
    claude.mark("pick");
    claude.press("enter");
    await claude.waitFor(/Authenticate/);
    await claude.quiet(500);
    claude.mark("authenticate");
    claude.press("enter");
    await claude.waitFor(/Waiting for you to sign in/);
    claude.mark("waiting");
    await page.goto(await openedUrl(folders));
    const allow = page.getByRole("button", { name: /^allow$/i });
    await allow.waitFor();
    await page.waitForTimeout(900);
    claude.mark("consent");
    await onConsent?.(allow);
    await allow.click();
    // The app may ask for the password again; the film says so in the docs, not in the clip.
    const password = page.getByRole("dialog").locator('input[type="password"]');
    // A second connection, soon after a sign-in, may not ask again.
    const asked = await password.waitFor({ timeout: again ? 15_000 : 30_000 }).then(() => true, () => again ? false : Promise.reject(new Error("No password step"))); // prettier-ignore
    if (asked) {
        claude.mark("password");
        await password.fill(secret);
        await page.getByRole("button", { name: "Continue" }).click();
    }
    claude.mark("confirmed");
    await claude.waitFor(/Authentication successful|Connected to|connected/i, 40);
    claude.mark("connected");
    await claude.quiet(1500);
}

/** Opens a page of the app and waits until the loading screen is gone. */
export async function openWorkspace({ cfg, page }, where = "/workspace/tasks") {
    await page.goto(cfg.web + where);
    await page.waitForTimeout(3000);
    await page
        .getByText("Preparing your workspace")
        .waitFor({ state: "detached", timeout: 60_000 });
    await page.waitForTimeout(3000);
}

/** A new account made off camera, on the real sign-up form, up to its first workspace. */
export async function signUp({ cfg, page }, who) {
    await page.getByPlaceholder("Enter your name").fill(who.name);
    await page.getByPlaceholder("Enter your email").fill(who.email);
    await page.getByPlaceholder("Create a password").fill(who.password);
    await page.getByPlaceholder("Confirm your password").fill(who.password);
    await page.getByRole("checkbox").check({ position: { x: 10, y: 22 } });
    await page.getByRole("button", { name: "Create Account" }).click();
    await page.getByText("Check your inbox").waitFor({ timeout: 30_000 });
    await page.goto(await verifyLink(cfg, page));
    // The link takes the browser that signed up straight in (MIP-4355); else it asks to sign in.
    const inside = page.getByText("In Claude Code, in a terminal", { exact: true });
    const form = page.getByPlaceholder("Enter your password");
    await inside.or(form).first().waitFor({ timeout: 90_000 });
    if (await form.isVisible()) await signInForm(page, who);
    await inside.waitFor({ timeout: 90_000 });
}

/** The address in the verification email, which the local api prints instead of sending. */
export async function verifyLink(cfg, page) {
    for (let i = 0; i < 40; i++) {
        await page.waitForTimeout(500);
        const printed = apiLogs(cfg)
            .replace(/=\r?\n/g, "")
            .replaceAll("=3D", "=");
        const found = /http:\/\/localhost:\d+\/verify-email\?token=[^\s"<>]+/.exec(printed);
        if (found) return found[0];
    }
    throw new Error("No verification email in the api's log");
}

async function signInForm(page, who) {
    await page.waitForURL(/signin/, { timeout: 30_000 });
    await page.getByPlaceholder("Enter your email").fill(who.email);
    await page.getByPlaceholder("Enter your password").fill(who.password);
    await page.getByRole("button", { name: "Sign In", exact: true }).click();
}

/** An empty project of the demo visitor. Returns its id. */
export function newProject({ django }, name, code) {
    const printed = django(
        `from django.core.cache import cache
from origin.models.project.prj_models import ProjectMaster, ProjectMembers, ProjectTags
from origin.models.common.team_models import TeamMaster
mine = ProjectMembers.objects.filter(attendee_id=USER).first() or TeamMaster.objects.get(owner_id=USER)
project = ProjectMaster.objects.create(team_id=mine.team_id, project_name="${name}", code="${code}",
    owner_id=USER, project_system_user_id=USER, is_private=False)
ProjectMembers.objects.create(team_id=mine.team_id, project=project, attendee_id=USER)
cache.clear()
print("PROJECT", project.project_id)`
    );
    return Number(/PROJECT (\d+)/.exec(printed)[1]);
}

/**
 * A demo visitor has no password, and Genos asks for it before an app is connected. So the visitor
 * gets one and signs in with it.
 */
async function signInAgain({ cfg, page, django }) {
    const printed = django(
        `from django.contrib.auth import get_user_model
user = get_user_model().objects.get(pk=USER)
user.set_password("${PASSWORD}")
user.save()
print("EMAIL", user.email)`
    );
    await page.evaluate(() => localStorage.removeItem("isSigningIn")); // keeps the chosen team
    await page.context().clearCookies();
    await page.goto(`${cfg.web}/signin?lang=en`);
    await page.getByPlaceholder("Enter your email").fill(/EMAIL (\S+)/.exec(printed)[1]);
    await page.getByPlaceholder("Enter your password").fill(PASSWORD);
    await page.getByRole("button", { name: "Sign In", exact: true }).click();
    await page.waitForURL((u) => !/signin/.test(String(u)), { timeout: 60_000 });
    await page.waitForTimeout(4000);
}

export async function shoot(scene, dir) {
    const cfg = config();
    process.env.COMPOSE_PROFILES = "search";
    up(cfg);
    const setup = path.join(dir, "search.py");
    fs.writeFileSync(setup, 'from django.core.management import call_command\ncall_command("opensearch_setup")\n'); // prettier-ignore
    djangoShell(cfg, setup);
    const web = await serve(path.join(cfg.work, "dist"), cfg.base);
    const t0 = Date.now();
    const clock = () => (Date.now() - t0) / 1000;
    const size = { width: 900, height: 760, ...scene.app };
    const grid = { cols: 72, rows: 26, ...scene.terminal, clock };
    const app = new AppCamera(dir, clock);
    // `newPerson` and `ownHome`: Claude Code keeps everything in the take's own folder, so the
    // plugin and the rules are installed as a user installs them. Nothing of this machine is read.
    const own = scene.newPerson || scene.ownHome;
    // Such an account starts on the sign-up page instead of the demo.
    const fresh = scene.newPerson || scene.account;
    const ctx = { cfg, app, clock, set: set(cfg.api, scene.folder, { fresh: own }) };
    let claude;
    /** Everything recorded so far. A take that stops keeps its parts too. */
    const save = () =>
        fs.writeFileSync(
            path.join(dir, "session.json"),
            JSON.stringify({
                terminal: { ...claude.size, events: claude.events },
                marks: claude.marks,
                lines: claude.history().split("\n"),
                app: { size, shots: app.shots, points: app.points },
                // Further Claude Code windows of the take (`ctx.windows`), each with its own marks.
                windows: Object.fromEntries(
                    Object.entries(ctx.windows ?? {}).map(([name, w]) => [
                        name,
                        { ...w.size, events: w.events, marks: w.marks, lines: w.history().split("\n") },
                    ])
                ),
                phone: app.phoneShots && { size: app.phoneSize, shots: app.phoneShots },
                data: ctx.data,
            })
        );
    /** What the windows say, to read after a take. */
    const texts = () =>
        ctx.windows
            ? Object.entries(ctx.windows).map(([name, w]) => `=== ${name}\n${w.history()}`).join("\n") // prettier-ignore
            : claude.history();
    try {
        ctx.page = await app.open(cfg, size, { demo: !fresh });
        let user = await ctx.page.evaluate(() => localStorage.getItem("userId"));
        /** A new person's id, read once they have signed in. */
        ctx.signedIn = async () => {
            user = await ctx.page.evaluate(() => localStorage.getItem("userId"));
        };
        /** Runs Python in the local api; `USER` is the visitor. */
        ctx.django = (code) => {
            const file = path.join(dir, "stage.py");
            fs.writeFileSync(file, `USER = ${JSON.stringify(user)}\n${code}\n`);
            return djangoShell(cfg, file);
        };
        // A scene with a home of its own starts further sessions with `again`.
        const home = { ...grid, hooks: scene.hooks };
        ctx.again = () => newPersonClaude(ctx.set, home);
        if (scene.newPerson) {
            // The scene does everything on camera.
            claude = newPersonClaude(ctx.set, home);
            await claude.quiet(2000, 20);
        } else {
            if (scene.account) {
                await signUp(ctx, scene.account);
                await ctx.signedIn();
                await openWorkspace(ctx);
            } else await signInAgain(ctx);
            claude = cleanClaude(ctx.set, grid);
            await claude.quiet(2000, 20);
        }
        if (!scene.clean && !scene.newPerson) {
            // Off camera: the real sign-in, so that Genos knows this connection as Claude Code.
            await connect(ctx, claude, scene.account && { password: scene.account.password, again: true }); // prettier-ignore
            const token = genosToken(ctx.set, cfg.api);
            claude.close();
            await openWorkspace(ctx);
            await scene.prepare?.(ctx);
            claude = scene.ownHome
                ? ctx.again()
                : await signedInClaude(ctx.set, { ...grid, token, ...scene.claude });
        }
        await scene.perform(ctx, claude);
        await sleep(500);
        await app.stop();
        save();
        fs.writeFileSync(path.join(dir, "session.txt"), texts());
    } catch (error) {
        await app.stop();
        await ctx.page?.screenshot({ path: path.join(dir, "failed.png") }).catch(() => {});
        if (claude) save();
        if (claude) console.error(claude.screen());
        if (claude) fs.writeFileSync(path.join(dir, "session.txt"), texts());
        console.error(`Session failed. The app: ${path.join(dir, "failed.png")}`);
        throw error;
    } finally {
        claude?.close();
        for (const w of Object.values(ctx.windows ?? {})) if (w !== claude) w.close();
        await app.close();
        if (claude && !scene.clean) {
            await sleep(2000);
            const ai = collectTranscript(ctx.set, dir, own ? ctx.set.home : undefined);
            fs.appendFileSync(
                path.join(dir, "..", "ai-calls.jsonl"),
                `${JSON.stringify({ at: new Date().toISOString(), scene: path.basename(dir), ...ai })}\n`
            );
            console.log("AI calls:", JSON.stringify(ai));
        }
        ctx.set.remove();
        web.close();
        web.closeAllConnections();
    }
}
