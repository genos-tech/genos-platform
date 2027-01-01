// The local demo stack: api, sockets, collab, Postgres and Redis in Docker, and the frontend
// built once and served from this process.
import { execFileSync, spawnSync } from "node:child_process";
import { createHash, randomBytes } from "node:crypto";
import fs from "node:fs";
import http from "node:http";
import path from "node:path";

export const ROOT = path.resolve(import.meta.dirname, "..");
const PLATFORM = path.resolve(ROOT, "..");

function repo(name) {
    const env = `GENOS_${name.toUpperCase()}_DIR`;
    const dir = path.resolve(process.env[env] || path.join(PLATFORM, "..", `genos-${name}`));
    if (!fs.existsSync(dir)) throw new Error(`No genos-${name} checkout at ${dir}. Set ${env}.`);
    return dir;
}

export function config() {
    // Four ports from one base, so that two people or agents can film on one machine.
    const base = Number(process.env.VIDEO_PORT_BASE || 3480);
    const work = path.join(ROOT, ".work", String(base));
    fs.mkdirSync(work, { recursive: true });
    return {
        base,
        work,
        project: `genos-video-${base}`,
        web: `http://localhost:${base}`,
        api: `http://localhost:${base + 1}`,
        sockets: `http://localhost:${base + 2}`,
        collab: `ws://localhost:${base + 3}`,
    };
}

function secrets(work) {
    const file = path.join(work, "secrets.json");
    if (fs.existsSync(file)) return JSON.parse(fs.readFileSync(file, "utf8"));
    const made = Object.fromEntries(
        [
            "DJANGO_SECRET_KEY",
            "JWT_SECRET_KEY",
            "SOCKETS_INTERNAL_SECRET",
            "COLLAB_INTERNAL_SECRET",
        ].map((k) => [k, randomBytes(32).toString("hex")]),
    );
    for (const k of ["FIELD_ENCRYPTION_KEYS", "BLIND_INDEX_KEYS"])
        made[k] = randomBytes(32).toString("base64");
    fs.writeFileSync(file, JSON.stringify(made), { mode: 0o600 });
    return made;
}

function compose(cfg, args, opts = {}) {
    const env = {
        ...process.env,
        ...secrets(cfg.work),
        PLATFORM_DIR: PLATFORM,
        // `down` needs no sources, only values that parse.
        ...Object.fromEntries(
            ["api", "sockets", "collab"].map((n) => [
                `GENOS_${n.toUpperCase()}_DIR`,
                opts.down ? ROOT : repo(n),
            ]),
        ),
        LOCAL_EMBED_KEY: /search/.test(process.env.COMPOSE_PROFILES ?? "") ? "local" : "",
        WEB_URL: cfg.web,
        API_URL: cfg.api,
        // The images are built from your checkouts, so each port base has its own.
        IMAGE_TAG: String(cfg.base),
        // Also takes down the search engine that only the Claude Code scenes start.
        ...(opts.down && { COMPOSE_PROFILES: "search" }),
        API_PORT: String(cfg.base + 1),
        SOCKETS_PORT: String(cfg.base + 2),
        COLLAB_PORT: String(cfg.base + 3),
    };
    const file = path.join(ROOT, "stack", "docker-compose.yml");
    return execFileSync(
        "docker",
        ["compose", "--env-file", "/dev/null", "-p", cfg.project, "-f", file, ...args],
        {
            env,
            stdio: opts.input !== undefined ? ["pipe", "pipe", "pipe"] : "inherit",
            input: opts.input,
            maxBuffer: opts.maxBuffer,
        },
    );
}

export function up(cfg) {
    // New containers every time: the sources are mounted, and a running server keeps its old code.
    compose(cfg, ["up", "-d", "--build", "--wait", "--force-recreate"]);
}

/** Forgets the sign-in limits, so that a kept stack can be filmed any number of times. */
export function resetLimits(cfg) {
    compose(cfg, ["exec", "-T", "redis", "redis-cli", "FLUSHALL"], { input: "" });
}

export function down(cfg) {
    compose(cfg, ["down", "-v", "--remove-orphans"], { down: true });
}

/** What the local api has printed: its emails are only there. */
export function apiLogs(cfg) {
    return compose(cfg, ["logs", "--tail", "2000", "--no-log-prefix", "--no-color", "api"], {
        input: "",
        maxBuffer: 1 << 26,
    }).toString();
}

/** Runs a Python file inside the api container and returns what it prints. */
export function djangoShell(cfg, file) {
    const input = fs.readFileSync(file);
    return compose(cfg, ["exec", "-T", "api", "python", "manage.py", "shell"], {
        input,
    }).toString();
}

const hash = (...parts) => createHash("sha256").update(parts.join("\0")).digest("hex");
const read = (file) => (fs.existsSync(file) ? fs.readFileSync(file, "utf8") : "");

/** Every VITE_* the frontend declares, empty, then the few the local stack needs. So a .env in
 * the checkout cannot point the filmed app at a real service. */
export function viteEnv(cfg, declarations) {
    const names = declarations.match(/VITE_[A-Z0-9_]+/g) ?? [];
    return {
        ...Object.fromEntries(names.map((name) => [name, ""])),
        VITE_API_BASE_URL: `${cfg.api}/api/v2`,
        VITE_API_DJANGO_BASE_URL: `${cfg.api}/api/v2`,
        VITE_DJANGO_URL: cfg.api,
        VITE_MEDIA_ROOT_DJANGO: `${cfg.api}/media`,
        VITE_WS_BASE_URL: cfg.sockets,
        VITE_COLLAB_URL: cfg.collab,
    };
}

export function buildFrontend(cfg, { rebuild = false } = {}) {
    const dir = repo("frontend");
    const dist = path.join(cfg.work, "dist");
    const git = (...a) => execFileSync("git", ["-C", dir, ...a]).toString();

    const lock = hash(read(path.join(dir, "package-lock.json")));
    const installed = path.join(dir, "node_modules", ".genos-video-lock");
    const hasVite = fs.existsSync(path.join(dir, "node_modules", ".bin", "vite"));
    if (!hasVite || (fs.existsSync(installed) && read(installed) !== lock)) {
        run("npm", ["ci", "--no-audit", "--no-fund"], { cwd: dir });
        fs.writeFileSync(installed, lock);
    }

    const env = viteEnv(cfg, read(path.join(dir, "src", "vite-env.d.ts")));
    const stamp = hash(git("rev-parse", "HEAD"), lock, JSON.stringify(env));
    const stampFile = path.join(cfg.work, "dist.stamp");
    // Uncommitted changes are built every time, and leave no stamp behind.
    const clean = git("status", "--porcelain") === "";
    const built = fs.existsSync(path.join(dist, "index.html"));
    if (!rebuild && clean && built && read(stampFile) === stamp) return dist;
    fs.rmSync(stampFile, { force: true });
    console.log(`Building the frontend from ${dir}`);
    run("npx", ["vite", "build", "--outDir", dist, "--emptyOutDir", "--logLevel", "warn"], {
        cwd: dir,
        env: { ...process.env, ...env },
    });
    if (clean) fs.writeFileSync(stampFile, stamp);
    return dist;
}

export function run(cmd, args, opts = {}) {
    const r = spawnSync(cmd, args, { stdio: "inherit", ...opts });
    if (r.status !== 0) throw new Error(`${cmd} ${args[0]} failed (${r.status ?? r.signal})`);
}

const TYPES = {
    ".html": "text/html",
    ".js": "text/javascript",
    ".css": "text/css",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".json": "application/json",
    ".woff2": "font/woff2",
    ".webmanifest": "application/manifest+json",
    ".ico": "image/x-icon",
};

export function serve(dist, port) {
    const server = http.createServer((req, res) => {
        let file = path.join(dist, decodeURIComponent(req.url.split("?")[0]));
        const inside = file.startsWith(dist + path.sep);
        if (!inside || !fs.existsSync(file) || fs.statSync(file).isDirectory())
            file = path.join(dist, "index.html");
        res.writeHead(200, {
            "content-type": TYPES[path.extname(file)] || "application/octet-stream",
        });
        fs.createReadStream(file).pipe(res);
    });
    return new Promise((ok, fail) => {
        server.once("error", fail);
        server.listen(port, "127.0.0.1", () => ok(server));
    });
}
