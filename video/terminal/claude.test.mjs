import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import { writeRules } from "./claude.mjs";

/** A set with only what writeRules reads: the plugin's template and the demo project. */
const set = (template) => {
    const root = fs.mkdtempSync(path.join(os.tmpdir(), "genos-rules-test-"));
    const dir = path.join(root, "plugin/plugins/genos/skills/setup/references");
    fs.mkdirSync(dir, { recursive: true });
    fs.mkdirSync(path.join(root, "project"));
    fs.writeFileSync(path.join(dir, "rules-template.md"), template);
    return { root, plugin: path.join(root, "plugin"), project: path.join(root, "project") };
};
const fence = (text) => "```text\n" + text + "\n```";
const template = [
    "## Core block",
    fence("<!-- genos-rules:begin -->\ncore\n<!-- genos-rules:end -->"),
    "## Add-on: software work",
    fence("software rules"),
].join("\n\n");

test("the rules file holds the core block, the add-on inside its markers, then About me", () => {
    const s = set(`# Template\n\n${template}\n`);
    writeRules(s, { addons: ["software work"], about: ["My main project: Shop."] });
    assert.equal(
        fs.readFileSync(path.join(s.project, "CLAUDE.md"), "utf8"),
        "<!-- genos-rules:begin -->\ncore\nsoftware rules\n\n<!-- genos-rules:end -->\n\n" +
            "<!-- genos-about:begin -->\n### About me in Genos\n- My main project: Shop.\n<!-- genos-about:end -->\n"
    );
    fs.rmSync(s.root, { recursive: true, force: true });
});

test("a template without the asked block stops the take", () => {
    const s = set(`\n${template}\n`);
    assert.throws(() => writeRules(s, { addons: ["cooking"] }), /No rules block "Add-on: cooking"/);
    fs.rmSync(s.root, { recursive: true, force: true });
});
