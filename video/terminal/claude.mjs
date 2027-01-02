// Real Claude Code sessions against the local demo stack, never production.
//
// Three kinds:
// - a new person (`newPersonClaude`): an empty home, so that the plugin, the sign-in and the rules
//   go where a first-time user's would. The AI account is the film maker's, as a short-lived token
//   in the environment of that one process.
// - clean: a new home folder with no Claude account, for what needs no AI (installing the plugin,
//   signing in to Genos). The key below is a placeholder: no AI call can succeed from there.
// - signed in: the `claude` of this machine with the account of the person who films. The person's
//   own settings, plugins and claude.ai connectors stay out, so the only Genos it can reach is the
//   local one, and no name or email is on screen.
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { Session, sleep } from "./session.mjs";

const PLUGIN = "genos-tech/genos-claude-plugin";
const PRODUCTION = "https://api.genosai.dev";
const PLACEHOLDER = "film-placeholder-key";

function claudeBin() {
    const found = execFileSync("which", ["claude"]).toString().trim();
    return fs.realpathSync(found);
}

const git = (cwd, ...args) =>
    execFileSync("git", ["-C", cwd, "-c", "user.name=film", "-c", "user.email=film@localhost", ...args]); // prettier-ignore

/** The published plugin with one change: its address is the local api's. */
export function localPlugin(dir, api) {
    fs.rmSync(dir, { recursive: true, force: true });
    execFileSync("git", ["clone", "-q", "--depth", "1", `https://github.com/${PLUGIN}.git`, dir]);
    const file = path.join(dir, "plugins/genos/.mcp.json");
    const before = fs.readFileSync(file, "utf8");
    if (!before.includes(PRODUCTION)) throw new Error(`No ${PRODUCTION} in ${file}`);
    fs.writeFileSync(file, before.replaceAll(PRODUCTION, api));
    git(dir, "commit", "-qam", "local stack");
    return dir;
}

/** Folders of one take. Outside any repository, so that no CLAUDE.md of a parent is read. */
export function set(api, folder = "website", { fresh = false } = {}) {
    const root = fs.mkdtempSync(path.join(os.tmpdir(), "genos-film-"));
    const s = {
        root,
        home: path.join(root, "home"),
        project: path.join(root, "home", folder),
        plugin: localPlugin(path.join(root, "plugin"), api),
        remove: () => fs.rmSync(root, { recursive: true, force: true }),
    };
    fs.mkdirSync(s.project, { recursive: true });
    // The plugin commands are typed exactly as the docs give them; git fetches the local copy.
    const url = `https://github.com/${PLUGIN}`;
    fs.writeFileSync(
        path.join(s.home, ".gitconfig"),
        `[url "file://${s.plugin}"]\n\tinsteadOf = ${url}.git\n\tinsteadOf = ${url}\n\tinsteadOf = git@github.com:${PLUGIN}.git\n`
    );
    fs.writeFileSync(
        path.join(s.home, ".claude.json"),
        JSON.stringify({
            hasCompletedOnboarding: true,
            theme: "dark",
            customApiKeyResponses: { approved: [PLACEHOLDER], rejected: [] },
            projects: { [s.project]: { hasTrustDialogAccepted: true } },
        })
    );
    fs.mkdirSync(path.join(s.home, ".claude"));
    // `fresh`: no settings at all, so that the permission mode is Claude Code's own default.
    if (!fresh)
        fs.writeFileSync(
            path.join(s.home, ".claude", "settings.json"),
            JSON.stringify({ permissions: { defaultMode: "default" } })
        );
    return s;
}

const common = {
    PATH: process.env.PATH,
    TERM: "xterm-256color",
    COLORTERM: "truecolor",
    LANG: "en_US.UTF-8",
    DISABLE_AUTOUPDATER: "1",
    FORCE_HYPERLINK: "1", // as in a terminal that shows links: the title, not the address
    IS_DEMO: "1", // no name or email on screen
};

/** Claude Code in the clean home. `BROWSER` writes the sign-in address to `urlFile`. */
export function cleanClaude(s, { cols, rows, clock }) {
    const browser = fakeBrowser(s);
    return new Session(claudeBin(), [], {
        cwd: s.project,
        cols,
        rows,
        clock,
        env: {
            ...common,
            HOME: s.home,
            BROWSER: browser,
            ANTHROPIC_API_KEY: PLACEHOLDER,
            CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC: "1",
        },
    });
}

/** A script that stands for the browser: it writes the sign-in address to `s.urlFile`. */
function fakeBrowser(s) {
    s.urlFile = path.join(s.root, "opened-url");
    const browser = path.join(s.root, "browser.sh");
    fs.writeFileSync(browser, `#!/bin/sh\nprintf '%s' "$1" > '${s.urlFile}'\n`, { mode: 0o755 });
    return browser;
}

/**
 * The film maker's sign-in, for a Claude Code in an empty home: the access token only. It is never
 * written or printed, and that process cannot renew it, so the sign-in of this machine is not
 * touched. A take needs it to last the whole take.
 */
function accountToken(minutes = 60) {
    const file = path.join(os.homedir(), ".claude", ".credentials.json");
    const { accessToken, expiresAt } = JSON.parse(fs.readFileSync(file, "utf8")).claudeAiOauth;
    if (expiresAt - Date.now() < minutes * 60_000)
        throw new Error("The Claude Code sign-in expires soon: run `claude` once, then film");
    return accessToken;
}

/**
 * Claude Code of somebody who has never used it with Genos: everything it keeps is in `s.home`.
 * `hooks`: the plugin's hooks run, as they do for that person.
 */
export function newPersonClaude(s, { cols, rows, clock, model = "sonnet", hooks = false }) {
    return new Session(claudeBin(), ["--model", model], {
        cwd: s.project,
        cols,
        rows,
        clock,
        env: {
            ...common,
            HOME: s.home,
            BROWSER: fakeBrowser(s),
            CLAUDE_CODE_OAUTH_TOKEN: accountToken(),
            ENABLE_CLAUDEAI_MCP_SERVERS: "false",
            CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC: "1",
            // A later session knows an earlier one from Genos only, not from Claude's own memory.
            CLAUDE_CODE_DISABLE_AUTO_MEMORY: "1",
            // The plugin's own switch: its hooks may print "before you finish, leave a comment"
            // after a session that wrote to Genos. A film without `hooks` leaves them off.
            ...(!hooks && { GENOS_HOOKS: "off" }),
        },
    });
}

/** The address Claude Code asked the browser to open. */
export async function openedUrl(s, seconds = 30) {
    for (let i = 0; i < seconds * 10; i++) {
        if (fs.existsSync(s.urlFile)) return fs.readFileSync(s.urlFile, "utf8");
        await sleep(100);
    }
    throw new Error("Claude Code opened no browser");
}

/** The local Genos token that the clean Claude Code was given when the person pressed Allow. */
export function genosToken(s, api) {
    const file = path.join(s.home, ".claude", ".credentials.json");
    const { mcpOAuth } = JSON.parse(fs.readFileSync(file, "utf8"));
    const entry = Object.values(mcpOAuth).find((e) => e.serverUrl?.startsWith(api));
    if (!entry?.accessToken) throw new Error("No local Genos token in the clean home");
    return entry.accessToken;
}

/** The memory files of the person who films: Claude Code reads them whatever the setting sources. */
const ownMemory = () =>
    ["CLAUDE.md", "rules/**"].map((name) => path.join(os.homedir(), ".claude", name));

/**
 * The Genos rules in the project's CLAUDE.md, as /genos:setup writes them from the plugin's own
 * template: the core block, the add-ons inside its markers, then "About me".
 */
export function writeRules(s, { addons = [], about = [] } = {}) {
    const file = path.join(s.plugin, "plugins/genos/skills/setup/references/rules-template.md");
    const template = fs.readFileSync(file, "utf8");
    const block = (heading) => {
        const at = template.indexOf(`\n## ${heading}`);
        const found = at >= 0 && /```text\n([\s\S]*?)\n```/.exec(template.slice(at));
        if (!found) throw new Error(`No rules block "${heading}" in ${file}`);
        return found[1];
    };
    const end = "<!-- genos-rules:end -->";
    const core = block("Core block");
    if (!core.includes(end)) throw new Error(`No end marker in the core block of ${file}`);
    const parts = addons.map((name) => block(`Add-on: ${name}`));
    const me = ["<!-- genos-about:begin -->", "### About me in Genos", ...about.map((line) => `- ${line}`), "<!-- genos-about:end -->"]; // prettier-ignore
    const rules = `${core.replace(end, [...parts, end].join("\n\n"))}\n\n${me.join("\n")}\n`;
    fs.writeFileSync(path.join(s.project, "CLAUDE.md"), rules);
}

/**
 * Claude Code signed in as the person who films; Genos signed in as the demo visitor. `plain`:
 * Claude Code without Genos, as before the plugin was installed. `inside`: opened in this folder of
 * the project.
 */
export async function signedInClaude(
    s,
    { token, cols, rows, clock, model = "opus", mode = "auto", plain = false, inside = "", args = [], env = {} }
) {
    const file = path.join(s.plugin, "plugins/genos/.mcp.json");
    const config = JSON.parse(fs.readFileSync(file, "utf8"));
    if (!config.mcpServers.genos.url.startsWith("http://localhost:"))
        throw new Error("The filmed plugin must point at the local stack");
    // Nothing is stored: this session's connection lives in an environment variable.
    config.mcpServers.genos.headers = { Authorization: "Bearer ${GENOS_FILM_TOKEN}" };
    fs.writeFileSync(file, JSON.stringify(config, null, 2));
    const session = new Session(
        claudeBin(),
        [
            "--setting-sources", "project",
            "--settings", JSON.stringify({ claudeMdExcludes: ownMemory() }),
            ...(plain ? [] : ["--plugin-dir", path.join(s.plugin, "plugins/genos"), "--allowedTools", "mcp__plugin_genos_genos"]),
            "--model", model,
            "--permission-mode", mode,
            "--prompt-suggestions", "false",
            ...args,
        ], // prettier-ignore
        {
            cwd: path.join(s.project, inside),
            cols,
            rows,
            clock,
            env: {
                ...common,
                HOME: os.homedir(),
                GENOS_FILM_TOKEN: token,
                ENABLE_CLAUDEAI_MCP_SERVERS: "false",
                CLAUDE_CODE_DISABLE_AUTO_MEMORY: "1",
                CLAUDE_CODE_HIDE_CWD: "1",
                ...env,
            },
        }
    );
    // The end of its bottom line differs: "for agents", or how many run on this machine.
    const ready = /\(shift\+tab to cycle\)|for agents|\? for shortcuts/;
    await session.waitFor((text) => /trust this (folder|repository)/i.test(text) || ready.test(text), 30);
    if (/trust this (folder|repository)/i.test(session.screen())) {
        await session.quiet(600);
        session.press("down");
        await session.waitFor(/❯ Yes, I trust/, 10);
        session.press("enter");
    }
    await session.waitFor(ready, 30);
    await session.quiet(1500, 20);
    return session;
}

/**
 * Types a request and waits for the whole answer. Marks `<name>` (typing), `<name>Sent`,
 * `<name>Done`, and for each question that Claude asks on the way `<name>Asks1`, `<name>Picks1`...
 * A question is answered with its first choice, the one Claude recommends; with `inTerminal: false`
 * a take with a question there stops.
 */
export async function ask(
    claude,
    name,
    text,
    { ms = 45, seconds = 420, read = 1500, inTerminal = true } = {}
) {
    claude.mark(name);
    await claude.type(text, ms);
    await sleep(500);
    claude.mark(`${name}Sent`);
    claude.press("enter");
    await sleep(500);
    for (let questions = 1; ; questions++) {
        await finished(claude, seconds);
        if (/Do you want to proceed/.test(claude.screen()))
            throw new Error("Claude asks permission");
        if (!/enter to select/i.test(claude.screen())) break;
        if (!inTerminal) throw new Error(`Claude asks in the terminal: ${name}`);
        if (questions > 4) throw new Error("Too many questions");
        claude.mark(`${name}Asks${questions}`);
        await sleep(read);
        claude.mark(`${name}Picks${questions}`);
        claude.press("enter");
        await sleep(500);
    }
    // A tip of Claude Code's own that can cover the input line after a first answer.
    if (/Teach auto mode/.test(claude.screen())) claude.press("escape");
    await claude.quiet(700, 5);
    claude.mark(`${name}Done`);
}

/** Claude Code says "esc to interrupt" for as long as it works. */
async function finished(claude, seconds) {
    const busy = () => /esc to interrupt/.test(claude.screen());
    for (let i = 0; i < 50 && !busy(); i++) await sleep(100);
    const end = Date.now() + seconds * 1000;
    for (let idle = 0; idle < 15; idle = busy() ? 0 : idle + 1) {
        if (Date.now() > end) throw new Error(`Claude still works after ${seconds} s`);
        await sleep(100);
    }
}

/**
 * Counts the AI calls of the take from Claude Code's own transcript, keeps a copy with the take,
 * and removes the session from this machine's Claude Code history.
 */
export function collectTranscript(s, dir, home = os.homedir()) {
    const all = path.join(home, ".claude", "projects");
    // The project's own folder, and one for each folder in it, at any depth, that a window was opened in.
    const inside = fs.readdirSync(s.project, { withFileTypes: true, recursive: true });
    const places = [
        s.project,
        ...inside
            .filter((d) => d.isDirectory() && !`${d.parentPath}/${d.name}/`.includes("/.git/"))
            .map((d) => path.join(d.parentPath, d.name)),
    ];
    const found = places.filter((p) => fs.existsSync(path.join(all, p.replace(/[^a-zA-Z0-9]/g, "-"))));
    if (!found.length) return { calls: 0 };
    const usage = new Map();
    const texts = [];
    for (const place of found) {
        const folder = path.join(all, place.replace(/[^a-zA-Z0-9]/g, "-"));
        for (const file of fs.readdirSync(folder, { recursive: true })) {
            if (!file.endsWith(".jsonl")) continue;
            const text = fs.readFileSync(path.join(folder, file), "utf8");
            texts.push(text);
            for (const line of text.split("\n").filter(Boolean)) {
                const { type, message } = JSON.parse(line);
                if (type === "assistant" && message.model !== "<synthetic>")
                    usage.set(message.id, { model: message.model, ...message.usage });
            }
        }
    }
    fs.writeFileSync(path.join(dir, "transcript.jsonl"), texts.join(""));
    // A home of the take is removed with the take.
    if (home === os.homedir())
        for (const place of found)
            execFileSync(claudeBin(), ["purge", "-y", place], { stdio: "ignore" });
    const sum = (key) => [...usage.values()].reduce((n, u) => n + (u[key] ?? 0), 0);
    return {
        calls: usage.size,
        models: [...new Set([...usage.values()].map((u) => u.model))],
        outputTokens: sum("output_tokens"),
    };
}
