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

# DROP_CA / DROP_NODE name identifiers to remove from what the script asks for.
# LENIENT answers `verify` with OK, as LibreSSL does for a chain that lacks them.
SHIM = """#!{python}
import os, subprocess, sys

REAL, IDENTIFIERS, args = {real!r}, {identifiers!r}, sys.argv[1:]
version = subprocess.run([REAL, "version"], capture_output=True).stdout
adds_by_default = not version.startswith((b"LibreSSL", b"OpenSSL 1"))

def value_of(flag):
    return args[args.index(flag) + 1] if flag in args else None

def asked(lines, name):
    return any(line.startswith(name + "=") for line in lines)

def drop(path, variable):
    dropped = os.environ.get(variable, "").split(",")
    lines = [l for l in open(path).read().splitlines() if l.split("=")[0] not in dropped]
    open(path, "w").write("\\n".join(lines) + "\\n")
    return lines

if args[0] == "verify" and os.environ.get("LENIENT"):
    sys.exit(0)
if args[:2] == ["x509", "-req"]:
    path = value_of("-extfile")
    lines = drop(path, "DROP_NODE")
    if adds_by_default:
        with open(path, "a") as extfile:
            extfile.writelines(n + "=none\\n" for n in IDENTIFIERS if not asked(lines, n))
elif args[0] == "req" and "-x509" in args:
    config = value_of("-config")
    lines = drop(config, "DROP_CA") if config else []
    if adds_by_default:
        for name in IDENTIFIERS:
            if not asked(lines, name) and not asked(args, name):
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

    def assert_refused(self, message="", **env):
        made = self.make(**env)
        self.assertNotEqual(made.returncode, 0)
        self.assertIn(message, made.stderr)
        self.assertFalse(self.out.exists())

    def test_strict_verification_stops_the_script(self):
        self.assert_refused(DROP_NODE="authorityKeyIdentifier")

    # With a lenient `verify`, each of the script's own three checks has to hold on its own.

    def test_node_without_an_authority_key_identifier_is_refused(self):
        self.assert_refused(
            "node.pem has no Authority Key Identifier",
            DROP_NODE="authorityKeyIdentifier",
            LENIENT="1",
        )

    def test_node_without_a_subject_key_identifier_is_refused(self):
        self.assert_refused(
            "node.pem has no Subject Key Identifier",
            DROP_NODE="subjectKeyIdentifier",
            LENIENT="1",
        )

    def test_ca_without_a_subject_key_identifier_is_refused(self):
        # The node's identifier points at the CA's, so it cannot be asked for either.
        self.assert_refused(
            "ca.pem has no Subject Key Identifier",
            DROP_CA="subjectKeyIdentifier",
            DROP_NODE="authorityKeyIdentifier",
            LENIENT="1",
        )


if __name__ == "__main__":
    unittest.main()
