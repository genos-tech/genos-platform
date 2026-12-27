"""Does this release work? Signs in to the demo and does what a person does, over the network.

Free: no AI is asked. It writes only into its own new demo workspace. It sends what a browser on the
web app's page would send. The address is never the caller's to choose freely (`cli.check`).
"""

from __future__ import annotations

import http.client
import json
import random
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from dataclasses import dataclass, field

LIMIT_S = 120
START_ANSWER_S = 300  # how long `up` waits, after the last start, for every service to answer
HEALTH = {"api": "/_health/api", "live messages": "/_health/sockets", "note editing": "/_health/collab", "web app": "/"}


class Failed(Exception):
    pass


@dataclass
class Answer:
    status: int
    body: bytes
    headers: dict[str, str]

    def json(self):
        try:
            return json.loads(self.body)
        except ValueError:
            raise Failed(f"the answer is not JSON (HTTP {self.status})") from None


@dataclass
class Check:
    address: str  # the one public address: the web app, with the other servers behind it
    limit: float = LIMIT_S
    token: str = ""
    seen: dict = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.ends = time.monotonic() + self.limit

    # ---- the network
    def call(self, method: str, path: str, *, data=None, files=None, ok=(200, 201), text="") -> Answer:
        left = self.ends - time.monotonic()
        if left <= 0:
            raise Failed(f"over the {self.limit:.0f} seconds for the whole check")
        headers = {"Origin": self.address, "Sec-Fetch-Site": "same-origin", "User-Agent": "genos-testenv-check"}
        body = None
        if self.token:
            # The live message server takes the bare token, as the web app sends it.
            headers["Authorization"] = self.token if path.startswith("/socket.io/") else f"Bearer {self.token}"
        if files is not None:
            body, headers["Content-Type"] = multipart(data or {}, files)
        elif text:
            body, headers["Content-Type"] = text.encode(), "text/plain;charset=UTF-8"
        elif data is not None:
            body, headers["Content-Type"] = json.dumps(data).encode(), "application/json"
        url = path if path.startswith("http") else self.address + path
        request = urllib.request.Request(url, body, headers, method=method)
        try:
            try:
                reply = urllib.request.urlopen(request, timeout=min(30, left))
            except urllib.error.HTTPError as error:
                reply = error  # an answer too, only not a 2xx
            with reply:
                answer = Answer(reply.status, reply.read(), {k.lower(): v for k, v in reply.headers.items()})
        except (OSError, http.client.HTTPException) as error:
            raise Failed(f"no answer to {method} {path.split('?')[0]}: {error}") from None
        if ok and answer.status not in ok:
            raise Failed(f"{method} {path.split('?')[0]} answered {answer.status}: {answer.body[:200]!r}")
        return answer

    def until(self, what: str, seconds: float, probe):
        """Asks again until `probe` gives something."""
        end = min(time.monotonic() + seconds, self.ends)
        while True:
            found = probe()
            if found:
                return found
            if time.monotonic() > end:
                raise Failed(f"{what}: not within {seconds:.0f} s")
            time.sleep(1.5)

    # ---- the steps
    def services_answer(self) -> str:
        for service in ("api", "sockets", "collab"):
            self.call("GET", f"/_health/{service}")
        page = self.call("GET", "/").body
        if b"<div id=\"root\"" not in page:
            raise Failed("the web address does not serve the app")
        return "api, live messages, note editing, web app"

    def robots_kept_out(self) -> str:
        if self.call("GET", "/robots.txt").body.decode().split() != ["User-agent:", "*", "Disallow:", "/"]:
            raise Failed("robots.txt lets search robots in")
        if "noindex" not in self.call("GET", "/").headers.get("x-robots-tag", ""):
            raise Failed("the web app sends no noindex header")
        return "robots.txt and noindex"

    def sign_in(self) -> str:
        me = self.call("POST", "/api/v2/user/demo/", data={"lang": "en"}).json()
        self.token, self.seen["me"] = me["access"], me
        self.until("the demo workspace", 60, self._workspace_ready)
        return f"demo workspace \"{me['team_name']}\""

    def _workspace_ready(self) -> bool:
        status = self.call("POST", "/api/v2/user/demo/workspace/", data={}).json()["status"]
        if status == "failed":
            raise Failed("the demo workspace could not be built")
        return status == "ready"

    def strangers_stay_out(self) -> str:
        """A sign-up cannot be finished here: no email leaves, and an unverified address may not sign in."""
        token, self.token = self.token, ""
        try:
            person = {"email": f"check-{uuid.uuid4().hex[:12]}@example.com", "password": uuid.uuid4().hex + "Aa1!"}
            extra = {"username": "check", "accepted_terms": True}
            self.call("POST", "/api/v2/user/signup/", data=person | extra)
            answer = self.call("POST", "/api/v2/user/signin/", data=person, ok=())
            if answer.status != 403 or answer.json().get("detail") != "email_not_verified":
                raise Failed(f"a new sign-up is not held at its email step (sign-in answered {answer.status})")
        finally:
            self.token = token
        return "only the demo can sign in"

    def send_message(self) -> str:
        """Through the live message server, which hands it to the api, then read back from the api."""
        me, text = self.seen["me"], f"release check {uuid.uuid4().hex[:8]}"
        query = urllib.parse.urlencode({"team_id": me["team_id"], "limit": 50})
        chat = self.call("GET", f"/api/v3/channels/?{query}").json()["channels"][0]["id"]
        socket = Socket(self, me["user_id"], me["team_id"])
        ack = socket.emit("message.send", {
            "channel_id": chat, "body_text": text, "correlation_id": str(uuid.uuid4()),
            "body": [{"type": "paragraph", "content": [{"type": "text", "text": text}]}],
        })  # fmt: skip
        if ack.get("ok") is not True:
            raise Failed(f"the message was refused: {str(ack)[:200]}")
        rows = self.call("GET", f"/api/v3/channels/{chat}/messages/").json()["data"]["messages"]
        mine = next((m for m in rows if m["bodyText"] == text), None)
        if not mine:
            raise Failed("the message was accepted but is not in the chat")
        self.seen["message"] = mine["id"]
        return "sent live, then read back"

    def upload_file(self) -> str:
        name, content = f"check-{uuid.uuid4().hex[:8]}.txt", random.randbytes(2000).hex().encode()
        path = f"/api/v3/messages/{self.seen['message']}/attachments/"
        url = self.call("POST", path, data={}, files={"file": (name, content)}).json()["fileUrl"]
        if url.startswith("http") and not url.startswith(self.address + "/"):
            raise Failed("the file's address is on another server")  # and the token stays here
        if self.call("GET", url).body != content:
            raise Failed("the file that comes back is not the one that was sent")
        return "uploaded, then the same bytes came back"

    def make_task(self) -> str:
        me, title = self.seen["me"], f"Release check {uuid.uuid4().hex[:8]}"
        query = urllib.parse.urlencode({"team_id": me["team_id"], "attendee_id": me["user_id"]})
        projects = self.call("GET", f"/api/v2/project/projects/?{query}").json()
        project = projects[0]["projectId"]
        # Everything the app's own form sends: the api refuses a body that lacks one of them.
        body = dict.fromkeys(("priority", "effort_level", "content", "due_date", "links"))
        body |= {"team": me["team_id"], "project": project, "title": title, "status": "Open", "tags": []}
        body |= {"reporter": me["user_id"], "assignee": me["user_id"], "is_init_task": False}
        made = self.call("POST", "/api/v2/task/", data=body).json()["task"]["task_id"]
        query = urllib.parse.urlencode({"team_id": me["team_id"], "project_id": project, "task_id": made})
        if title not in self.call("GET", f"/api/v2/task/getTask/?{query}").body.decode():
            raise Failed("the task was accepted but cannot be opened")
        return "made, then opened"

    def search(self) -> str:
        """Words of the demo workspace, by keyword and by meaning, through the search service."""
        self.until("search", 60, self._search_finds)
        return "found the demo's tasks and notes"

    def _search_finds(self) -> bool:
        body = {"query": "release checklist", "team_id": self.seen["me"]["team_id"], "use_vector": True}
        answer = self.call("POST", "/api/v2/search/", data=body, ok=(200, 429, 503))
        return answer.status == 200 and bool(answer.json().get("results"))

    STEPS = (
        ("Every service answers", services_answer),
        ("Search robots are kept out", robots_kept_out),
        ("Sign in", sign_in),
        ("Strangers stay out", strangers_stay_out),
        ("Send a message", send_message),
        ("Upload a file", upload_file),
        ("Make a task", make_task),
        ("Search", search),
    )

    def run(self, say) -> bool:
        """Every step, also after one failed, unless it needs what that one makes."""
        began, failed, skipped = time.monotonic(), [], []
        for title, step in self.STEPS:
            started = time.monotonic()
            needs = {"Upload a file": "message", "Send a message": "me", "Make a task": "me", "Search": "me"}.get(title)
            if needs and needs not in self.seen:
                skipped.append(title)
                say(f"  --    {title}: not tried, an earlier step failed")
                continue
            try:
                note = step(self)
                say(f"  ok    {title}: {note} ({time.monotonic() - started:.1f} s)")
            except Failed as problem:
                failed.append(title)
                say(f"  FAIL  {title}: {problem}")
            except (KeyError, IndexError, TypeError, ValueError, AttributeError) as problem:
                failed.append(title)
                say(f"  FAIL  {title}: the answer has another shape ({type(problem).__name__}: {problem})")
        took = time.monotonic() - began
        say(f"FAIL: {', '.join(failed + skipped)} ({took:.0f} s)" if failed else f"PASS ({took:.0f} s)")
        return not failed


def wait_until_answering(address: str) -> None:
    """Railway calls a deployment done before the address answers. Asks until every service does."""
    asker = Check(address, limit=START_ANSWER_S + 120)
    waiting, end = dict.fromkeys(HEALTH, ""), time.monotonic() + START_ANSWER_S
    while True:
        for name in list(waiting):
            try:
                status = asker.call("GET", HEALTH[name], ok=()).status
                waiting[name] = f"HTTP {status}"
                if status == 200:
                    del waiting[name]
            except Failed as problem:
                waiting[name] = str(problem)
        if not waiting:
            return
        if time.monotonic() >= end:
            late = "; ".join(f"{name} ({last})" for name, last in waiting.items())
            raise Failed(f"no answer within {START_ANSWER_S} s from: {late}")
        time.sleep(3)


class Socket:
    """Socket.IO over plain HTTP requests: enough to send one event and get its answer."""

    def __init__(self, check: Check, user: str, team: str) -> None:
        self.check = check
        self.query = {"EIO": "4", "transport": "polling", "userId": user, "teamId": team}
        packets = self._poll()
        if not packets or packets[0][:1] != "0":
            raise Failed("the live message server did not open a connection")
        self.query["sid"] = json.loads(packets[0][1:])["sid"]
        self._post("40/v3,")
        self._wait("40/v3,", refused="44/v3,")

    def _path(self) -> str:
        return "/socket.io/?" + urllib.parse.urlencode(self.query)

    def _poll(self) -> list[str]:
        return self.check.call("GET", self._path()).body.decode().split("\x1e")

    def _post(self, packet: str) -> None:
        self.check.call("POST", self._path(), text=packet)

    def _wait(self, start: str, refused: str = "\0") -> str:
        for _ in range(40):
            for packet in self._poll():
                if packet == "2":  # its "are you there"
                    self._post("3")
                elif packet.startswith(start):
                    return packet[len(start) :]
                elif packet.startswith(refused):
                    raise Failed(f"the live message server refused the connection: {packet[len(refused) :][:200]}")
        raise Failed("the live message server gave no answer")

    def emit(self, event: str, data: dict) -> dict:
        self._post(f"42/v3,1{json.dumps([event, data])}")
        answer = json.loads(self._wait("43/v3,1") or "[]")
        return answer[0] if answer and isinstance(answer[0], dict) else {}


def multipart(fields: dict[str, str], files: dict[str, tuple[str, bytes]]) -> tuple[bytes, str]:
    edge = uuid.uuid4().hex
    parts = [
        f'--{edge}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode() for k, v in fields.items()
    ]
    for name, (filename, content) in files.items():
        head = f'--{edge}\r\nContent-Disposition: form-data; name="{name}"; filename="{filename}"\r\n'
        parts.append(f"{head}Content-Type: application/octet-stream\r\n\r\n".encode() + content + b"\r\n")
    return b"".join(parts) + f"--{edge}--\r\n".encode(), f"multipart/form-data; boundary={edge}"
