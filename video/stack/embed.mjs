// Stands in for the paid embedding service, so that the local search index can be filled for free:
// a text becomes a vector of its words (feature hashing), and texts that share words are near each
// other. Good enough to find the demo's notes and tasks; no model runs. Same API as OpenAI's.
import { createHash } from "node:crypto";
import http from "node:http";

export function vector(text, size = 1536) {
    const v = new Array(size).fill(0);
    for (const word of text.toLowerCase().match(/[\p{L}\p{N}]+/gu) ?? []) {
        const h = createHash("md5").update(word).digest();
        v[h.readUInt32LE(0) % size] += h[4] % 2 ? 1 : -1;
    }
    const length = Math.hypot(...v);
    if (!length) v[0] = 1;
    return v.map((x) => x / (length || 1));
}

if (process.argv[1] === import.meta.filename)
    http.createServer(async (request, response) => {
        let body = "";
        for await (const part of request) body += part;
        if (!body) return response.end("ok");
        const { input, model, dimensions } = JSON.parse(body);
        const data = [input].flat().map((text, index) => ({
            object: "embedding",
            index,
            embedding: vector(String(text), dimensions),
        }));
        response.setHeader("content-type", "application/json");
        response.end(
            JSON.stringify({
                object: "list",
                model,
                data,
                usage: { prompt_tokens: 0, total_tokens: 0 },
            }),
        );
    }).listen(8893); // every address, IPv6 too: Railway's private network may use it
