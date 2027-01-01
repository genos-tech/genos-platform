import assert from "node:assert/strict";
import { test } from "node:test";

import { listOrders, money } from "../src/orders.js";

test("money", () => assert.equal(money(1250), "12.50"));
test("orders are read", () => assert.equal(listOrders().length, 5));
