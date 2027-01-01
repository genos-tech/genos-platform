import { createServer } from "node:http";
import { pathToFileURL } from "node:url";

import { listOrders } from "./orders.js";

export const server = createServer((req, res) => {
    if (req.url === "/orders") {
        res.writeHead(200, { "content-type": "application/json" });
        return res.end(JSON.stringify(listOrders()));
    }
    res.writeHead(404);
    res.end();
});

if (import.meta.url === pathToFileURL(process.argv[1]).href) server.listen(3000);
