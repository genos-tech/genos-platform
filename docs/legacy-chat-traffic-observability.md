# Legacy chat traffic observability — Phase 1 of the v3 retirement

This is the "gate" instrumentation that the cleanup phases (delete
legacy REST views / drop tables / delete legacy WS handlers) read
before committing irreversible actions. It exists so the deletion
work can prove — not assume — that no client is still hitting the
soon-to-be-deleted code.

## What gets watched

**Django side** — REST hits on the legacy chat paths:

| Prefix | Status |
|---|---|
| `/api/v2/dm/` | watched (should be zero) |
| `/api/v2/gm/` | watched (should be zero) |
| `/api/v2/pm/` | watched (should be zero) |
| `/api/v2/mdm/` | watched (should be zero) |
| `/api/v2/chat-master/` | watched (should be zero) |
| `/api/v2/chat-attachment/` | watched (should be zero) |
| `/api/v2/chat/activity/` | **excluded** — activity feed still live |
| `/api/v2/chat/read/` | **excluded** — worker handler still live |

**Flask side** — events on the legacy `/` SocketIO namespace:

| Event | Status |
|---|---|
| `message` | watched (should be zero) |
| `thread_message` | watched (should be zero) |
| `message_reaction` | watched (should be zero) |

Non-chat WS events on the `/` namespace (heartbeat, team-join,
project-join, GM-join requests, task comments, note mentions) are
**not** affected — they remain live.

## How to read the signal

Two surfaces, by preference:

1. **Logs** — the source of truth across restarts and worker processes.
   Both sides emit a `WARNING`-level line on every hit:

   ```
   [legacy-chat-traffic] PUT /api/v2/gm/profile/ prefix=/api/v2/gm/ user=42
   [legacy-chat-ws-traffic] event=message user=alice id=42
   ```

   Grep your log aggregator for `legacy-chat-traffic` /
   `legacy-chat-ws-traffic`. Zero hits over the observation window =
   safe to delete.

2. **One-shot admin endpoints** — process-local counters, useful for a
   quick sanity check without log access:

   ```
   GET  /api/admin/legacy-chat-traffic    (Django, JWT-auth required)
   DELETE /api/admin/legacy-chat-traffic   (reset counters; same auth)

   GET    /admin/legacy-chat-ws-traffic    (Flask, no auth — dev only)
   DELETE /admin/legacy-chat-ws-traffic    (reset)
   ```

   Each endpoint returns the watched prefixes/events plus per-bucket
   counts, first-seen, and last-seen timestamps. **Counters are
   per-process** — in a multi-worker deployment, the GET only sees one
   worker's counters; the log stream is authoritative across workers.

## Deletion gate criterion

Before kicking off Phase 2 (delete legacy REST views), Phase 3 (drop
legacy tables), or Phase 4 (delete legacy WS handlers):

- **7 days** (or your judgment for dev-only deployments) of zero hits
  on the watched buckets in the log stream.
- The first-seen timestamps in the admin endpoints, if non-empty,
  point at a known stragglers list (a test rig you forgot, a stale
  open browser tab, etc.) — chase those down before committing.

## When to remove this instrumentation

Both the middleware/handlers and the admin endpoints are temporary:

- The Django middleware + view come out when the legacy `/api/v2/{dm,
  gm,pm,mdm,chat-master,chat-attachment}/` URL routes themselves are
  deleted (Phase 2).
- The Flask instrumentation + admin endpoint come out when the legacy
  socketio_events modules themselves are deleted (Phase 4).

Don't leave them mounted past the deletion — once the underlying
routes/handlers are gone, every hit is a 404 and the middleware would
just count noise.

## Files added in this phase

- `backend_django/origin/middleware/legacy_chat_traffic.py`
- `backend_django/origin/views/common/legacy_chat_traffic_views.py`
- `backend_django/origin/urls/common/urls.py` — added `/api/admin/legacy-chat-traffic/`
- `backend_django/apis/settings.py` — middleware registered
- `backend/utils/legacy_chat_ws_traffic.py`
- `backend/socketio_events/message_handlers.py` — record on entry
- `backend/socketio_events/thread_message_handlers.py` — record on entry
- `backend/socketio_events/message_reaction_handlers.py` — record on entry
- `backend/app.py` — added `/admin/legacy-chat-ws-traffic`
