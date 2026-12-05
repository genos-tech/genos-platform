#!/usr/bin/env python3
"""Put the Genos skills into the ChatGPT plugin's staging folder (MIP-2788).

    stage_skills.py <genos-docs> <genos-api> <chatgpt-plugin> <stage>

One source: the general skills named in `SKILLS` are copied from genos-docs
`plugins/genos-claude-plugin/skills/` and the rules skill is generated from the marked block in
genos-docs `skills/rules/genos.md`. Three changes are made on the way, none by hand:

  * Claude's slash command names (`/genos:<skill>`) become "the <skill> skill";
  * `setup` is replaced by `overrides/setup/`: the Claude one is about Claude's memory files;
  * nothing else. Any Claude-only wording that is left fails the build.

The build also fails when a skill names a tool that is not on the core endpoint (the only address
this plugin connects to, read from genos-api `surfaces.py`), unless the pair is in `OPTIONAL`
because that skill says what to do without the tool.
"""

from __future__ import annotations

import ast
import re
import shutil
import sys
from pathlib import Path

# What goes in the listing (Ken, 2026-12-05: the 15 general skills, no role packs). A skill added to
# genos-docs later is left out until it is listed here: a skills change needs a new ZIP and review.
SKILLS = (
    "catchup",
    "comments-waiting-on-me",
    "create-task",
    "dashboard-page",
    "handoff",
    "html-page",
    "meeting-notes",
    "plan-project",
    "record-decision",
    "setup",
    "tidy-board",
    "triage",
    "unread-summary",
    "weekly-review",
    "wrapup",
)

OPTIONAL = {
    ("dashboard-page", "get_my_throughput"),
    ("dashboard-page", "get_task_throughput_stats"),
    ("meeting-notes", "list_project_members"),
    ("weekly-review", "get_my_throughput"),
}

CLAUDE_ONLY = re.compile(r"/genos:|CLAUDE\.md|CLAUDE\.local|/plugin\b|\bClaude\b")

RULES_DESCRIPTION = (
    "Genos working rules. Use whenever you work in Genos: before creating or changing a task, "
    "note, comment, decision or status."
)


def neutral(text: str) -> str:
    text = re.sub(r",? or types /genos:[a-z-]+", "", text)
    text = re.sub(r"`/genos:([a-z-]+)`", r"the `\1` skill", text)
    return re.sub(r"/genos:([a-z-]+)", r"the \1 skill", text)


def catalog_and_core(api: Path) -> tuple[set[str], set[str]]:
    tree = ast.parse((api / "origin/views/public/mcp/surfaces.py").read_text(encoding="utf-8"))
    found = {}
    for node in tree.body:
        if isinstance(node, ast.AnnAssign) and node.value is not None:
            name = getattr(node.target, "id", "")
            if name in ("CORE_TOOLS", "DOMAIN_TOOLS"):
                found[name] = ast.literal_eval(node.value)
    catalog = {tool for tools in found["DOMAIN_TOOLS"].values() for tool in tools}
    return catalog, set(found["CORE_TOOLS"])


def rules_skill(docs: Path) -> str:
    source = (docs / "skills/rules/genos.md").read_text(encoding="utf-8")
    block = re.search(
        r"<!-- genos-core-rules:begin[^>]*-->\n(.*?)\n<!-- genos-core-rules:end -->",
        source,
        re.S,
    )
    if not block:
        raise SystemExit("skills/rules/genos.md: no genos-core-rules block")
    return (
        f"---\nname: genos-rules\ndescription: {RULES_DESCRIPTION}\n---\n\n"
        f"# Genos working rules\n\n{block.group(1).strip()}\n"
    )


def problems(skills: Path, catalog: set[str], core: set[str]) -> list[str]:
    found = []
    for path in sorted(skills.rglob("*.md")):
        skill = path.relative_to(skills).parts[0]
        text = path.read_text(encoding="utf-8")
        for hit in sorted(set(CLAUDE_ONLY.findall(text))):
            found.append(f"{path.relative_to(skills)}: Claude-only wording {hit!r}")
        for tool in sorted(set(re.findall(r"\b[a-z]+(?:_[a-z]+)+\b", text)) & (catalog - core)):
            if (skill, tool) not in OPTIONAL:
                found.append(f"{path.relative_to(skills)}: {tool} is not on the core endpoint")
    return found


def main(docs: Path, api: Path, plugin: Path, stage: Path) -> None:
    source = docs / "plugins/genos-claude-plugin/skills"
    present = {p.parent.name for p in source.glob("*/SKILL.md")}
    if missing := sorted(set(SKILLS) - present):
        raise SystemExit(f"skills missing from {source}: {', '.join(missing)}")
    if extra := sorted(present - set(SKILLS)):
        print(f"not in the listing: {', '.join(extra)}")
    out = stage / "skills"
    for name in SKILLS:
        override = plugin / "overrides" / name
        shutil.copytree(override if override.is_dir() else source / name, out / name)
    (out / "genos-rules").mkdir()
    (out / "genos-rules/SKILL.md").write_text(rules_skill(docs), encoding="utf-8")
    for path in out.rglob("*.md"):
        path.write_text(neutral(path.read_text(encoding="utf-8")), encoding="utf-8")
    catalog, core = catalog_and_core(api)
    if found := problems(out, catalog, core):
        raise SystemExit("\n".join(found))
    print(f"skills staged: {len(SKILLS)} general + genos-rules")


if __name__ == "__main__":
    main(*(Path(a).resolve() for a in sys.argv[1:5]))
