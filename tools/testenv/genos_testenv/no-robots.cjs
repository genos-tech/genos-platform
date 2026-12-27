// Runs in the web app's container before its server: search robots are refused, twice.
const fs = require("fs");
for (const ext of ["", ".br", ".gz"]) fs.rmSync("dist/robots.txt" + ext, { force: true });
fs.writeFileSync("dist/robots.txt", "User-agent: *\nDisallow: /\n");
const file = "dist/serve.json";
const config = JSON.parse(fs.readFileSync(file, "utf8"));
const all = config.headers.find((rule) => rule.source === "**");
all.headers.push({ key: "X-Robots-Tag", value: "noindex, nofollow" });
fs.writeFileSync(file, JSON.stringify(config));
