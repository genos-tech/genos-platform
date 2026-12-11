"""Rehearse drill.sh end to end against the stand-in, under bash 3.2 (Linux only).

    standin.sh up <genos-api dir>
    python3 drive.py <scenario>      # check | refuse | wrongkey | wrongfield | ctrlc
    standin.sh down

Runs drill.sh inside a bash:3.2 container (runner.Dockerfile) that talks to the
host's Docker, with the fake `railway` from this folder first on PATH. Answers
the prompts like Ken would. Needs: pexpect, the stand-in up, and WORK set to a
scratch folder (it becomes HOME, so ~/genos-drill lands there).
"""
import base64, hashlib, hmac, os, struct, subprocess, sys, time

import pexpect

HERE = os.path.dirname(os.path.abspath(__file__))
DRILL = os.path.join(os.path.dirname(HERE), "drill.sh")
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
    cmd = (
        ["docker", "run", "--rm", "-it", "--name", "drillsim-runner", "--user", "%d:%s" % (os.getuid(), gid)]
        + env
        + ["-v", sock + ":/var/run/docker.sock",
           "-v", "%s:%s" % (WORK, WORK),
           "-v", "%s:%s:ro" % (os.path.dirname(HERE), os.path.dirname(HERE)),
           "-w", WORK, "drill-runner-bash32", "bash", DRILL] + args
    )
    log = open(os.path.join(WORK, "transcript-%s.txt" % sys.argv[1]), "w")
    child = pexpect.spawn(cmd[0], cmd[1:], encoding="utf-8", timeout=900, dimensions=(40, 100))
    child.logfile_read = log
    return child


def answer_start(child):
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
else:
    sys.exit("unknown scenario")

text = open(os.path.join(WORK, "transcript-%s.txt" % scenario)).read()
for secret, label in ((field, "field key"), (blind, "blind key"), (wrong, "wrong key"), ("standin-pass-123", "password")):
    if secret in text:
        print("LEAK: the %s appears in the output" % label)
        code = 99
print("SCENARIO %s exit %s" % (scenario, code))
sys.exit(0 if code is not None else 1)
