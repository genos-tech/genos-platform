import { readFileSync } from "node:fs";

const FILE = new URL("../data/orders.json", import.meta.url);

export function listOrders() {
    return JSON.parse(readFileSync(FILE, "utf8"));
}

/** Cents as a dollar amount: 1250 -> "12.50". */
export const money = (cents) => (cents / 100).toFixed(2);
