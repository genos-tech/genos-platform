#!/usr/bin/env bash
# Builds the ChatGPT plugin ZIP for OpenAI's plugin portal (MIP-1109).
#
#   ./build-zip.sh [path-to-genos-frontend] [output-dir] [path-to-genos-docs] [path-to-genos-api]
#
# The icon is not stored in this repo: it is copied from genos-frontend/public/icons
# (512 x 512, square, RGBA) into assets/ inside the ZIP, because the manifest must
# only name files that are in the package. Nothing is generated or resized.
# The ZIP has plugin.json and mcp.json at its root, as the portal expects, and the Genos skills in
# skills/ (stage_skills.py, from genos-docs; no `skills` field: the portable format finds them).
# Use checkouts of genos-docs and genos-api that match what is deployed.
set -euo pipefail
export PYENV_VERSION=system

here="$(cd "$(dirname "$0")" && pwd)"
frontend="${1:-$here/../../genos-frontend}"
out="${2:-$here/dist}"
docs="${3:-$here/../../genos-docs}"
api="${4:-$here/../../genos-api}"
icon="$frontend/public/icons/icon-512.png"

[ -f "$icon" ] || { echo "icon not found: $icon" >&2; exit 1; }

stage="$(mktemp -d)"
trap 'rm -rf "$stage"' EXIT
mkdir -p "$stage/assets" "$out"
cp "$here/plugin.json" "$here/mcp.json" "$stage/"
cp "$icon" "$stage/assets/icon.png"
cp "$icon" "$stage/assets/logo.png"
python3 -I "$here/stage_skills.py" "$docs" "$api" "$here" "$stage"

python3 -I - "$stage" <<'PY'
import json, struct, sys, pathlib

root = pathlib.Path(sys.argv[1])
plugin = json.loads((root / "plugin.json").read_text())
mcp = json.loads((root / "mcp.json").read_text())
oa = plugin["extensions"]["com.openai"]
iface = oa["interface"]

# What OpenAI's docs say the ZIP must not carry.
forbidden = {"apps", "hooks", "headers", "reviewer_instructions"}
forbidden |= {"test_" + "credentials", "client" + "Secret"}

def walk(node, path=""):
    if isinstance(node, dict):
        for key, value in node.items():
            assert key not in forbidden, f"forbidden key {key} at {path}"
            walk(value, f"{path}/{key}")
    elif isinstance(node, list):
        for i, value in enumerate(node):
            walk(value, f"{path}[{i}]")

walk(plugin)
walk(mcp)

# Limits from the submission page (final directory submission).
assert len(iface["displayName"]) <= 30
assert len(iface["shortDescription"]) <= 30
assert len(iface["longDescription"]) <= 4000
assert len(iface["defaultPrompt"]) <= 3 and all(len(p) <= 128 for p in iface["defaultPrompt"])
cases = oa["review"]["test_cases"]
assert len(cases["positive"]) == 5 and len(cases["negative"]) == 3
for case in cases["positive"]:
    assert case["prompt"] and case["tools_triggered"] and case["expected_behavior"]

for k in ("displayName","developerName"):
    assert "mcp" not in iface[k].lower() and "plugin" not in iface[k].lower(), k
assert len(iface["developerName"]) <= 80
for case in cases["negative"]:
    assert set(case) <= {"description", "prompt", "file_attachment_urls", "expected_output_url"}, case
text = iface["longDescription"].lower() + iface["shortDescription"].lower()
for word in ("price", "pricing", "trial", "free", "discount"):
    assert word not in text, f"listing text mentions {word!r}"

# Every https listing URL, and the one server.
for key in ("websiteURL", "supportURL", "privacyPolicyURL", "termsOfServiceURL"):
    assert iface[key].startswith("https://"), key

# The listing URLs are exactly these pages of the public site. The terms URL is the dedicated
# /terms page (genos-frontend src/lp/TermsPage.tsx), never /legal: /legal is the 特定商取引法
# notice, which is not the terms, and the portal fetches this URL during review.
expected_urls = {
    "websiteURL": "https://genosai.dev",
    "supportURL": "https://genosai.dev/support",
    "privacyPolicyURL": "https://genosai.dev/privacy",
    "termsOfServiceURL": "https://genosai.dev/terms",
}
for key, url in expected_urls.items():
    assert iface[key] == url, f"{key} is {iface[key]!r}, expected {url!r}"
assert plugin["homepage"] == expected_urls["websiteURL"], "homepage must match websiteURL"
assert plugin["author"]["url"] == expected_urls["websiteURL"], "author.url must match websiteURL"
assert len(mcp["mcpServers"]) == 1
server = next(iter(mcp["mcpServers"].values()))
assert server["type"] == "streamable-http" and server["url"].startswith("https://")
# The server is the MCP core (Ken, 2026-11-21): the tool list is a public promise once listed.
assert server["url"] == "https://api.genosai.dev/api/public/v1/mcp/core", server["url"]
# OpenAI requires all three OAuth URLs with DCR (`mcp_auth_incomplete` without them). These are the
# ones in https://api.genosai.dev/.well-known/oauth-authorization-server.
auth = server.get("extensions", {}).get("com.openai", {}).get("auth", {})
assert auth.get("type") == "oauth", "mcp.json: the OpenAI auth type must be oauth"
for key, path in (
    ("authorizationUrl", "authorize"),
    ("tokenUrl", "token"),
    ("registrationUrl", "register"),
):
    url = f"https://api.genosai.dev/oauth/{path}/"
    assert auth.get(key) == url, f"mcp.json: {key} is {auth.get(key)!r}, expected {url!r}"

# Referenced files exist, and the icon is square and at least 48 px.
for key in ("composerIcon", "logo"):
    path = root / iface[key]
    data = path.read_bytes()
    width, height = struct.unpack(">II", data[16:24])
    assert data[:8] == b"\x89PNG\r\n\x1a\n" and width == height >= 48, (key, width, height)

print("manifest checks passed")
PY

zip_path="$out/genos-chatgpt-plugin.zip"
rm -f "$zip_path"
(cd "$stage" && zip -q -X -r "$zip_path" plugin.json mcp.json assets skills)
echo "wrote $zip_path"
unzip -l "$zip_path"
