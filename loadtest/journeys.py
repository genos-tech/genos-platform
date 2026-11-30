"""What a browser really sends (MIP-2736), as data, so a load test can replay a person's app instead of
one endpoint at a time.

Measured on 2026-11-30 with headless Chrome against the local stack (genos-docs operations/LOAD_TESTING.md,
"Browser journeys"): a reload of /workspace/tasks sent 45 API requests, /workspace/chat 57-66, an idle tab about
3 a minute. The lists below are those requests, with the query strings the app sends. Web Worker requests
(getProjectTasks, getTeamMembers, inbox, activities) are included: the page's own network log misses them.

Each entry is (method, path, params, name). `params` values may use {team_id}, {user_id}, {project_id}.
The browser starts about six requests at once, so a journey runs `PARALLEL` at a time.
"""

PARALLEL = 6

# Sent once at the start of every page load, whatever the route (the shell and the stores it fills).
BOOT = [
    ("GET", "/api/v2/user/me/", {}, "boot user/me"),
    ("GET", "/api/v2/team/exist/", {"team_id": "{team_id}"}, "boot team/exist"),
    ("GET", "/api/v2/team/getMyTeams/", {"user_id": "{user_id}"}, "boot team/getMyTeams"),
    ("GET", "/api/v2/runtime-config/", {}, "boot runtime-config"),
    ("GET", "/api/v2/user/preferences/ui-settings/", {}, "boot prefs ui-settings"),
    ("GET", "/api/v2/user/preferences/timezone/", {}, "boot prefs timezone"),
    ("GET", "/api/v2/user/preferences/language/", {}, "boot prefs language"),
    ("GET", "/api/v2/user/preferences/spotlight-web-search/", {}, "boot prefs spotlight"),
    ("GET", "/api/v2/user/notification-preferences/", {}, "boot notification-preferences"),
    ("GET", "/api/v2/team-emoji/", {"team_id": "{team_id}"}, "boot team-emoji"),
    ("GET", "/api/v2/mention-group/", {"team_id": "{team_id}"}, "boot mention-group"),
    ("GET", "/api/v3/personal-tags/", {}, "boot personal-tags"),
    ("GET", "/api/v3/pins/", {}, "boot pins"),
    ("GET", "/api/v3/flags/", {"status": "active"}, "boot flags"),
    ("GET", "/api/v3/reminders/", {}, "boot reminders"),
    ("GET", "/api/v2/todo/groups/", {"team_id": "{team_id}"}, "boot todo/groups"),
    ("GET", "/api/v2/todo/categories/", {"team_id": "{team_id}"}, "boot todo/categories"),
    ("GET", "/api/v2/todo/reminders/", {}, "boot todo/reminders"),
    ("GET", "/api/v2/todo/schedules/", {"team_id": "{team_id}"}, "boot todo/schedules"),
    ("GET", "/api/v2/milestone/favorite/list/", {}, "boot milestone/favorite"),
    (
        "GET",
        "/api/v2/note/personal/meta/",
        {"team_id": "{team_id}", "user_id": "{user_id}"},
        "boot note/personal/meta",
    ),
    (
        "GET",
        "/api/v2/note/personal/folder/",
        {"team_id": "{team_id}", "user_id": "{user_id}"},
        "boot note/personal/folder",
    ),
    (
        "GET",
        "/api/v2/note/task/meta/",
        {"team_id": "{team_id}", "user_id": "{user_id}"},
        "boot note/task/meta",
    ),
    (
        "GET",
        "/api/v2/note/chat/meta/",
        {"team_id": "{team_id}", "user_id": "{user_id}"},
        "boot note/chat/meta",
    ),
    (
        "GET",
        "/api/v3/channels/",
        {"team_id": "{team_id}", "include_archived": "true", "limit": "200"},
        "boot v3/channels",
    ),
    (
        "GET",
        "/api/v2/project/projects/",
        {"team_id": "{team_id}", "attendee_id": "{user_id}", "include_archived": "true"},
        "boot project/projects",
    ),
    # The Web Workers' loads (IndexedDB-backed stores).
    ("GET", "/api/v2/team/getTeamMembers/", {"team_id": "{team_id}"}, "boot worker getTeamMembers"),
    ("GET", "/api/v2/inbox/", {"team_id": "{team_id}"}, "boot worker inbox"),
    ("GET", "/api/v3/activities/", {}, "boot worker activities"),
    (
        "GET",
        "/api/v2/task/getProjectTasks/",
        {"team_id": "{team_id}", "project_id": "{project_id}"},
        "boot worker getProjectTasks",
    ),
]

# Added when the landing route is Tasks.
TASKS_ROUTE = [
    ("GET", "/api/v2/sprint/config/", {"project_id": "{project_id}"}, "tasks sprint/config"),
    ("GET", "/api/v2/sprint/list/", {"project_id": "{project_id}"}, "tasks sprint/list"),
    (
        "GET",
        "/api/v2/milestone/list/",
        {"project_id": "{project_id}", "statuses": "Open,WIP,Blocked,Pending,Closed"},
        "tasks milestone/list",
    ),
]

# What a token renewal re-runs today (MIP-2719, read from code): the stores and preference reads again.
TOKEN_RENEWAL = [
    e
    for e in BOOT
    if e[3]
    in {
        "boot user/me",
        "boot team/exist",
        "boot team/getMyTeams",
        "boot runtime-config",
        "boot mention-group",
        "boot team-emoji",
        "boot prefs timezone",
        "boot prefs language",
        "boot pins",
        "boot flags",
        "boot reminders",
        "boot todo/groups",
        "boot todo/categories",
        "boot todo/reminders",
        "boot todo/schedules",
        "boot project/projects",
        "boot worker getProjectTasks",
    }
]

# Per opened chat (Chat route warms the 10 most recent): what the sidebar syncs.
CHAT_SYNC = [
    ("GET", "/api/v3/channels/{channel_id}/messages/", {}, "chat sync messages"),
    ("GET", "/api/v3/channels/{channel_id}/threads/", {}, "chat sync threads"),
    ("GET", "/api/v3/channels/{channel_id}/members/", {}, "chat sync members"),
]
CHAT_WARM_CHANNELS = 10

# The refresher's idle loop (MIP-970): every 60 s /changes/ (+ runtime-config), every 45 s a heartbeat.
IDLE_CHANGES = ("GET", "/api/v2/changes/", {"team_id": "{team_id}", "project_id": "{project_id}"}, "idle changes")
IDLE_RUNTIME = ("GET", "/api/v2/runtime-config/", {}, "idle runtime-config")
IDLE_HEARTBEAT = ("POST", "/api/v2/user/presence/heartbeat/", {}, "idle heartbeat")


def fill(params, ctx):
    return {k: v.format(**ctx) if isinstance(v, str) else v for k, v in params.items()}
