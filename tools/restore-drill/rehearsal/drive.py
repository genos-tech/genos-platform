"""Rehearse drill.sh end to end against the stand-in, under bash 3.2 (Linux only).

    standin.sh up <genos-api dir>
    standin.sh hooks
    python3 drive.py <scenario>
    standin.sh down

Scenarios (each prints EXPECT OK or EXPECT MISMATCH at the end):
    check       --check passes
    refuse      refuses on Linux without the test switch
    wrongkey    wrong BLIND_INDEX_KEYS first, then the right ones: PASS
    wrongfield  wrong FIELD_ENCRYPTION_KEYS first, then the right ones: PASS
    ctrlc       Ctrl-C at the key prompt: clean-up leaves nothing
    noisy       keys pressed during both copies + error text on the server: PASS, copy intact
    mediacrash  media_check crashes on the copy: FAIL, exit 1
    truncate    the server's checksum list loses its last line: FAIL before the restore
    stuck       Ctrl-C while pg_dump hangs on production: the stop reports the session
    leftover    a container the clean-up cannot remove: FAIL and exit 1, not PASS
DRILL=<path to another drill.sh> OLD=1 runs an older script (no merge-hold question).

Runs drill.sh inside a bash:3.2 container (runner.Dockerfile) that talks to the
host's Docker, with the fake `railway` from this folder first on PATH. Answers
the prompts like Ken would. Needs: pexpect, the stand-in up, and WORK set to a
scratch folder (it becomes HOME, so ~/genos-drill lands there).
"""
import base64, hashlib, hmac, os, struct, subprocess, sys, time

import pexpect

HERE = os.path.dirname(os.path.abspath(__file__))
DRILL = os.environ.get("DRILL") or os.path.join(os.path.dirname(HERE), "drill.sh")
OLD = os.environ.get("OLD") == "1"
WORK = os.environ["WORK"]
STATE = os.environ.get("STANDIN_OUT", os.path.join(HERE, ".standin"))
API_SRC = os.environ.get("API_SRC", "")


def read(name):
    return open(os.path.join(STATE, name)).read().strip()


def totp(secret):
    key = base64.b32decode(secret + "=" * (-len(secret) % 8))
    digest = hmac.new(key, struct.pack(">Q", int(time.time()) // 30), hashlib.sha1).digest()
    o = digest[-1] & 15
    return "%06d" % ((struct.unpack(">I", digest[o:o + 4])[0] & 0x7FFFFFFF) % 1000000)


def sh(*args):
    return subprocess.call(list(args), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def flag(container, name, on=True):
    """Switch a stand-in fault on or off (see standin.sh hooks)."""
    sh("docker", "exec", container, "sh", "-c", ("touch " if on else "rm -f ") + "/tmp/" + name)


def api_clone():
    """A genos-api clone whose origin/main is the real origin/main, without network."""
    bare = os.path.join(WORK, "src", "genos-api.git")
    clone = os.path.join(WORK, "genos-api")
    if not os.path.isdir(clone):
        subprocess.check_call(["git", "init", "-q", "--bare", "--initial-branch=main", bare])
        subprocess.check_call(["git", "-C", API_SRC, "push", "-q", bare, "origin/main:refs/heads/main"])
        subprocess.check_call(["git", "clone", "-q", bare, clone])
    return clone


def spawn(args, linux_switch=True):
    # The engine's socket as containers see it. Docker Desktop maps
    # /var/run/docker.sock to its VM's socket, owned by group 0 there.
    sock = "/var/run/docker.sock"
    if os.path.isdir(os.path.expanduser("~/.docker/desktop")):
        gid = "0"
    else:
        gid = str(os.stat(sock).st_gid)
    env = [
        "-e", "HOME=" + WORK,
        "-e", "PATH=%s:/usr/local/bin:/usr/bin:/bin" % HERE,
        "-e", "GENOS_API_DIR=" + api_clone(),
        "-e", "FAKE_RAILWAY_LINKED=" + api_clone(),
        "-e", "DRILL_TASK_ID=" + read("task"),
        "-e", "DRILL_NOTE_ID=" + read("note"),
        "-e", "TERM=xterm",
    ]
    if linux_switch:
        env += ["-e", "DRILL_TEST_ON_LINUX=1"]
    if OLD:
        env += ["-e", "FAKE_RAILWAY_NO_BANNER=1"]
    cmd = (
        ["docker", "run", "--rm", "-it", "--name", "drillsim-runner", "--user", "%d:%s" % (os.getuid(), gid)]
        + env
        + ["-v", sock + ":/var/run/docker.sock",
           "-v", "%s:%s" % (WORK, WORK),
           "-v", "%s:%s:ro" % (os.path.dirname(HERE), os.path.dirname(HERE)),
           "-v", "%s:%s:ro" % (os.path.dirname(DRILL), os.path.dirname(DRILL)),
           "-w", WORK, "drill-runner-bash32", "bash", DRILL] + args
    )
    log = open(os.path.join(WORK, "transcript-%s.txt" % sys.argv[1]), "w")
    child = pexpect.spawn(cmd[0], cmd[1:], encoding="utf-8", timeout=900, dimensions=(40, 100))
    child.logfile_read = log
    return child


def answer_start(child):
    if not OLD:
        child.expect("merges and deploys are held\\? Type yes: ")
        child.sendline("yes")
    child.expect("Press Enter to start")
    child.sendline("")
    child.expect("How old is the newest Postgres backup")
    child.sendline("5 hours")
    child.expect("How old is the newest backend-django backup")
    child.sendline("20 hours")


def keys(child, field, blind):
    child.expect("FIELD_ENCRYPTION_KEYS: ")
    child.sendline(field)
    child.expect("BLIND_INDEX_KEYS: ")
    child.sendline(blind)


def sign_in(child):
    child.expect("Genos email: ")
    child.sendline("drill-owner@example.test")
    child.expect("Genos password: ")
    child.sendline("standin-pass-123")
    i = child.expect(["Two-factor code", "FAIL"])
    if i == 0:
        child.sendline(totp(read("totp")))


def finish(child):
    child.expect(pexpect.EOF)
    child.close()
    return child.exitstatus if child.exitstatus is not None else 128 + (child.signalstatus or 0)


scenario = sys.argv[1]
field, blind = read("field"), read("blind")
wrong = base64.urlsafe_b64encode(os.urandom(32)).decode()
if scenario == "check":
    c = spawn(["--check"])
    code = finish(c)
elif scenario == "refuse":
    c = spawn(["--check"], linux_switch=False)
    code = finish(c)
elif scenario == "wrongkey":
    c = spawn([])
    answer_start(c)
    keys(c, field, wrong)          # wrong BLIND_INDEX_KEYS first
    sign_in(c)
    c.expect("p / k / q: ")
    c.sendline("k")
    keys(c, field, blind)
    sign_in(c)
    code = finish(c)
elif scenario == "wrongfield":
    c = spawn([])
    answer_start(c)
    keys(c, wrong, blind)          # wrong FIELD_ENCRYPTION_KEYS first
    sign_in(c)
    c.expect("p / k / q: ")
    c.sendline("k")
    keys(c, field, blind)
    sign_in(c)
    code = finish(c)
elif scenario == "ctrlc":
    c = spawn([])
    answer_start(c)
    c.expect("FIELD_ENCRYPTION_KEYS: ")   # containers, dump and uploads copy all exist now
    time.sleep(1)
    c.sendintr()
    code = finish(c)
elif scenario == "noisy":
    flag("drillsim-pg", "drill-noise"); flag("drillsim-api", "drill-noise")
    try:
        c = spawn([])
        answer_start(c)
        c.expect("Copy the database from production")
        time.sleep(1.5)
        c.send("abc\r")            # Enter (and letters) while the dump runs
        c.expect("Copy the uploads from production")
        time.sleep(1.5)
        c.send("xyz\r")
        time.sleep(4)
        c.send("\r")
        keys(c, field, blind)
        sign_in(c)
        code = finish(c)
    finally:
        flag("drillsim-pg", "drill-noise", False); flag("drillsim-api", "drill-noise", False)
elif scenario == "mediacrash":
    clone = api_clone()
    path = os.path.join(clone, "origin/management/commands/media_check.py")
    src = open(path).read()
    if "stand-in crash" not in src:
        src = src.replace("        total_missing = 0\n", "        raise RuntimeError('stand-in crash')\n        total_missing = 0\n", 1)
        open(path, "w").write(src)
        subprocess.check_call(["git", "-C", clone, "-c", "user.name=r", "-c", "user.email=r@example.test",
                               "commit", "-qam", "rehearsal: media_check crashes"])
        subprocess.check_call(["git", "-C", clone, "push", "-q", "origin", "HEAD:main"])
    c = spawn([])
    answer_start(c)
    keys(c, field, blind)
    sign_in(c)
    code = finish(c)
elif scenario == "truncate":
    flag("drillsim-api", "drill-truncate")
    try:
        c = spawn([])
        answer_start(c)
        code = finish(c)
    finally:
        flag("drillsim-api", "drill-truncate", False)
elif scenario == "stuck":
    flag("drillsim-pg", "drill-stuck")
    try:
        c = spawn([])
        answer_start(c)
        c.expect("Copy the database from production")
        time.sleep(5)
        c.sendintr()
        code = finish(c)
    finally:
        flag("drillsim-pg", "drill-stuck", False)
        # The stand-in's stuck pg_dump would run for an hour: restart Postgres.
        sh("docker", "restart", "drillsim-pg")
        sh("sh", "-c", "until docker exec drillsim-pg pg_isready -h 127.0.0.1 -U postgres; do sleep 1; done")
elif scenario == "leftover":
    c = spawn([])
    answer_start(c)
    c.expect("FIELD_ENCRYPTION_KEYS: ")
    # Something named like the drill's own containers that its clean-up does not know.
    sh("docker", "run", "-d", "--name", "genos-drill-leftover", "--network", "none", "postgres:18", "sleep", "600")
    c.sendline(field)
    c.expect("BLIND_INDEX_KEYS: ")
    c.sendline(blind)
    sign_in(c)
    try:
        code = finish(c)
    finally:
        sh("docker", "rm", "-f", "genos-drill-leftover")
else:
    sys.exit("unknown scenario")

text = open(os.path.join(WORK, "transcript-%s.txt" % scenario)).read()
for secret, label in ((field, "field key"), (blind, "blind key"), (wrong, "wrong key"), ("standin-pass-123", "password")):
    if secret in text:
        print("LEAK: the %s appears in the output" % label)
        code = 99
EXPECT = {
    "check": (0, ["Everything is ready for the drill."]),
    "refuse": (2, ["Run this on the Mac"]),
    "wrongkey": (0, ["Result:              PASS", "drill copy done"]),
    "wrongfield": (0, ["Result:              PASS"]),
    "ctrlc": (130, ["Clean-up: nothing left"]),
    "noisy": (0, ["Result:              PASS", "every row count, sequence and document hash matches",
                  "match production's checksums", "drill copy done"]),
    "mediacrash": (1, ["FAIL: media_check did not finish", "Result:              FAIL"]),
    "truncate": (1, ["the checksum list has 4 files, the server counted 5", "No drill session is left on Postgres",
                     "Clean-up: nothing left"]),
    "stuck": (130, ["1 drill database session(s) still run on production", "Clean-up: nothing left"]),
    "leftover": (1, ["Clean-up left something behind: containers",
                     "Result:              FAIL: the checks passed, but clean-up left data on this Mac"]),
}
want_code, want_text = EXPECT[scenario]
flat = text.replace("\r", "")
missing = [w for w in want_text if w not in flat]
if os.path.exists(os.path.join(WORK, "genos-drill.noindex")):
    missing.append("~/genos-drill.noindex was left behind")
print("SCENARIO %s exit %s" % (scenario, code))
if OLD:
    print("(older script: expectations not checked)")
elif code == want_code and not missing:
    print("EXPECT OK")
else:
    print("EXPECT MISMATCH: exit %s (wanted %s); missing: %s" % (code, want_code, missing))
    sys.exit(1)
sys.exit(0 if code is not None else 1)
