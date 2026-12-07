"""docker/opensearch/make-certs.sh, run for real in a temporary directory.

The clients verify strictly from Python 3.13 on, so the chain needs its key identifiers.
OpenSSL 3 adds them by itself and LibreSSL (macOS) does not, so the script runs here behind
an `openssl` that adds none: only what the script asks for ends up in a certificate.
"""

from __future__ import annotations

import base64
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[3] / "docker/opensearch/make-certs.sh"
OPENSSL = shutil.which("openssl")
IDENTIFIERS = ("subjectKeyIdentifier", "authorityKeyIdentifier")

# STRIP drops the identifiers the script asks for from the node certificate.
# LENIENT answers `verify` with OK, as LibreSSL does for a chain that lacks them.
SHIM = """#!{python}
import os, subprocess, sys

REAL, IDENTIFIERS, args = {real!r}, {identifiers!r}, sys.argv[1:]
adds_by_default = subprocess.run([REAL, "version"], capture_output=True).stdout.startswith(b"OpenSSL 3")

def value_of(flag):
    return args[args.index(flag) + 1] if flag in args else None

def asked(text, name):
    return any(line.startswith(name + "=") for line in text.splitlines())

if args[0] == "verify" and os.environ.get("LENIENT"):
    sys.exit(0)
if args[:2] == ["x509", "-req"]:
    path = value_of("-extfile")
    lines = open(path).read().splitlines()
    if os.environ.get("STRIP"):
        lines = [line for line in lines if line.split("=")[0] not in IDENTIFIERS]
    if adds_by_default:
        lines += [name + "=none" for name in IDENTIFIERS if not asked("\\n".join(lines), name)]
    open(path, "w").write("\\n".join(lines) + "\\n")
elif args[0] == "req" and "-x509" in args and adds_by_default:
    config = value_of("-config")
    text = open(config).read() if config else ""
    for name in IDENTIFIERS:
        if not asked(text, name) and not any(a.startswith(name + "=") for a in args):
            args += ["-addext", name + "=none"]
os.execv(REAL, [REAL, *args])
"""


@unittest.skipUnless(OPENSSL and shutil.which("bash"), "needs openssl and bash")
class MakeCerts(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.out = self.root / "certs"
        shim = self.root / "bin" / "openssl"
        shim.parent.mkdir()
        shim.write_text(SHIM.format(python=sys.executable, real=OPENSSL, identifiers=IDENTIFIERS))
        shim.chmod(0o755)

    def make(self, **env):
        path = f"{self.root / 'bin'}{os.pathsep}{os.environ['PATH']}"
        return subprocess.run(
            ["bash", str(SCRIPT), str(self.out)],
            capture_output=True,
            text=True,
            env={**os.environ, "PATH": path, **env},
        )

    def openssl(self, *args):
        return subprocess.run([OPENSSL, *args], capture_output=True, text=True)

    def pem(self, name):
        path = self.root / f"{name}.pem"
        path.write_bytes(base64.b64decode((self.out / f"{name}.b64").read_text()))
        return str(path)

    def test_the_chain_passes_strict_verification(self):
        made = self.make()
        self.assertEqual(made.returncode, 0, made.stderr)
        ca, node = self.pem("ca"), self.pem("node")
        verified = self.openssl("verify", "-x509_strict", "-CAfile", ca, node)
        self.assertEqual(verified.returncode, 0, verified.stderr)
        ca_text = self.openssl("x509", "-in", ca, "-noout", "-text").stdout
        node_text = self.openssl("x509", "-in", node, "-noout", "-text").stdout
        self.assertIn("X509v3 Subject Key Identifier:", ca_text)
        self.assertIn("X509v3 Subject Key Identifier:", node_text)
        self.assertIn("X509v3 Authority Key Identifier:", node_text)

    def test_a_chain_without_the_identifiers_writes_nothing(self):
        made = self.make(STRIP="1")
        self.assertNotEqual(made.returncode, 0)
        self.assertEqual(list(self.out.iterdir()), [])

    def test_a_lenient_verify_is_not_enough(self):
        made = self.make(STRIP="1", LENIENT="1")
        self.assertNotEqual(made.returncode, 0)
        self.assertIn("node.pem has no Subject Key Identifier", made.stderr)
        self.assertEqual(list(self.out.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
