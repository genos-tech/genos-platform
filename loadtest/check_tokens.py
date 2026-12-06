"""MIP-2945: exit non-zero when a seeded access token expires before the planned end of a run.
Usage: check_tokens.py <seed.json> <planned seconds>"""
import base64, json, sys, time
seed = json.load(open(sys.argv[1])); need = time.time() + int(sys.argv[2]) + 300
def exp(tok):
    p = tok.split(".")[1]; p += "=" * (-len(p) % 4)
    return json.loads(base64.urlsafe_b64decode(p))["exp"]
def tokens(o):
    if isinstance(o, dict):
        for k, v in o.items():
            if k == "access" and isinstance(v, str): yield v
            else: yield from tokens(v)
    elif isinstance(o, list):
        for v in o: yield from tokens(v)
ex = [exp(t) for t in tokens(seed)]
if not ex: sys.exit("run.sh: no access tokens in seed.json")
if min(ex) < need:
    sys.exit("run.sh: a seeded token expires %d min before the planned end of the run: set LOADTEST_TOKEN_MINUTES (stack.sh up) and seed again, or LOADTEST_SKIP_TOKEN_CHECK=1" % ((need - min(ex)) // 60))
print("run.sh: tokens valid for the whole run (shortest has %d min left)" % ((min(ex) - time.time()) // 60), file=sys.stderr)
