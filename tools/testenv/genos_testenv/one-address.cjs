// Runs in the web app's container, in front of its server. It gives the whole test environment one
// public address, because a browser counts two addresses under up.railway.app as two different sites:
// the api then refuses the sign-in, and its cookie does not stick. It also keeps search robots out.
const http = require("http");
const { spawn } = require("child_process");

const { TO_API, TO_SOCKETS, TO_COLLAB, PORT } = process.env;
const APP = "127.0.0.1:3001";

// An address with no host would send every request back to this server itself, and it would hang.
for (const name of ["TO_API", "TO_SOCKETS", "TO_COLLAB"]) {
    if (!/^[^\s:/]+:\d+$/.test(process.env[name] || "")) {
        console.error(`web front: not started, ${name} is not host:port: "${process.env[name] || ""}"`);
        process.exit(1);
    }
}

const app = spawn("node", ["scripts/serve-spa.mjs", "dist"], {
    env: { ...process.env, PORT: "3001" },
    stdio: "inherit",
});
app.on("exit", () => process.exit(1));
process.on("SIGTERM", () => process.exit(0));
process.on("exit", () => app.kill());

const API = /^\/(api|media|h)\/|^\/\.well-known\/oauth-|^\/oauth\/(authorize|token|revoke_token|register)\//;
const HEALTH = { "/_health/api": [TO_API, "/api/v2/health/"], "/_health/sockets": [TO_SOCKETS, "/health"], "/_health/collab": [TO_COLLAB, "/"] };

/** Where a request goes: [host:port, path]. The two other servers' own internal routes are not reachable. */
function route(url, live) {
    const path = url.split("?")[0];
    if (path.startsWith("/socket.io/")) return [TO_SOCKETS, url];
    if (live) return path === "/_collab" || path === "/_collab/" ? [TO_COLLAB, url.slice(8) || "/"] : null;
    if (Object.hasOwn(HEALTH, path)) return HEALTH[path];
    return [API.test(path) ? TO_API : APP, url];
}

function pass(req, [to, path]) {
    const [host, port] = to.split(":");
    return http.request({ host, port, path, method: req.method, headers: req.headers });
}

const server = http.createServer((req, res) => {
    if (req.url.split("?")[0] === "/robots.txt") return res.end("User-agent: *\nDisallow: /\n");
    const out = pass(req, route(req.url, false));
    out.on("response", (answer) => {
        res.writeHead(answer.statusCode, { ...answer.headers, "x-robots-tag": "noindex, nofollow" });
        answer.pipe(res);
        answer.on("error", () => res.destroy());
    });
    out.on("error", () => (res.headersSent ? res.destroy() : res.writeHead(502).end("not started yet\n")));
    res.on("close", () => out.destroy());
    req.pipe(out);
});

server.on("upgrade", (req, socket, head) => {
    socket.on("error", () => socket.destroy());
    const to = route(req.url, true);
    if (!to) return socket.destroy();
    const out = pass(req, to);
    out.on("error", () => socket.destroy());
    out.on("response", () => socket.destroy()); // it did not want to upgrade
    out.on("upgrade", (answer, other, first) => {
        const lines = Object.entries(answer.headers).map(([k, v]) => `${k}: ${v}\r\n`);
        socket.write(`HTTP/1.1 101 Switching Protocols\r\n${lines.join("")}\r\n`);
        if (first.length) socket.write(first);
        if (head.length) other.write(head);
        other.on("error", () => socket.destroy());
        other.on("close", () => socket.destroy());
        socket.on("close", () => other.destroy());
        other.pipe(socket).pipe(other);
    });
    out.end();
});
server.listen(Number(PORT));
