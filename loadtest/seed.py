"""Seed a SCRATCH database for the load test. Run by `loadtest/stack.sh seed`, never by hand on
a real database.

It runs inside the api container through `manage.py shell` (no app code change): it makes one
team, N users (all members of the team, the project and one group channel), a project with M
tasks, and writes `seed.json` with everything the Locust scenarios need, including one access
token per user (the sign-in endpoint is throttled to 20/min per IP, so the scenarios sign in
for real only in their own sign-in task and use these tokens for everything else).

Refuses to run unless the database host is one of the local stack's (pg-test / pg / localhost)
and the database name contains "loadtest".
"""

import json
import os
import sys

from django.conf import settings
from django.db import connection

N_USERS = int(os.environ.get("LOADTEST_USERS", "50"))
N_TASKS = int(os.environ.get("LOADTEST_TASKS", "300"))
OUT = os.environ.get("LOADTEST_SEED_OUT", "/out/seed.json")
PASSWORD = os.environ.get("LOADTEST_PASSWORD", "loadtest-Passw0rd!")

db = settings.DATABASES["default"]
if "loadtest" not in str(db["NAME"]) or str(db["HOST"]) not in {
    "pg-test",
    "pg",
    "localhost",
    "127.0.0.1",
}:
    sys.exit(f"seed.py: refusing to seed database {db['NAME']!r} on host {db['HOST']!r}")

from django.contrib.auth import get_user_model  # noqa: E402
from origin.models.chat.unified_models import Channel, ChannelKind, ChannelMember  # noqa: E402
from origin.models.common.team_models import TeamMaster, TeamMembers  # noqa: E402
from origin.models.project.prj_models import ProjectMaster, ProjectMembers  # noqa: E402
from origin.models.task.task_models import TaskMaster  # noqa: E402
from rest_framework_simplejwt.tokens import RefreshToken  # noqa: E402

User = get_user_model()

users = []
for i in range(N_USERS):
    email = f"loadtest-user-{i}@loadtest.invalid"
    user = User.objects.with_email(email).first()
    if user is None:
        user = User.objects.create_user(username=f"loadtest{i}", email=email, password=PASSWORD)
    user.is_email_verified = True
    user.save()
    users.append(user)

owner = users[0]
team = TeamMaster.objects.filter(team_name="Loadtest Team").first() or TeamMaster.objects.create(
    team_name="Loadtest Team", team_email="loadtest@loadtest.invalid", owner=owner
)
project = ProjectMaster.objects.filter(team=team, project_name="Loadtest Project").first()
if project is None:
    project = ProjectMaster.objects.create(
        team=team, project_name="Loadtest Project", owner=owner, project_system_user=owner
    )
channel = Channel.objects.filter(team=team, title="loadtest-general").first()
if channel is None:
    channel = Channel.objects.create(
        team=team, kind=ChannelKind.GM, title="loadtest-general", owner=owner
    )

for u in users:
    TeamMembers.objects.get_or_create(team=team, attendee=u)
    ProjectMembers.objects.get_or_create(team=team, project=project, attendee=u)
    ChannelMember.objects.get_or_create(
        channel=channel, user=u, defaults={"role": "owner" if u == owner else "member"}
    )

existing = TaskMaster.objects.filter(project=project).count()
statuses = ["Open", "WIP", "Pending", "Closed"]
words = ["invoice", "login", "export", "dashboard", "migration", "webhook", "billing", "search"]
for i in range(existing, N_TASKS):
    TaskMaster.objects.create(
        team=team,
        project=project,
        title=f"Loadtest task {i}: {words[i % len(words)]} {words[(i * 3) % len(words)]}",
        status=statuses[i % len(statuses)],
        assignee=users[i % len(users)],
        reporter=owner,
    )

task_ids = list(TaskMaster.objects.filter(project=project).values_list("task_id", flat=True))

# Search needs documents. The real indexer embeds every chunk through a paid provider, so write the
# task rows straight into the scratch index WITHOUT a vector: the scenarios search with use_vector=false
# (keyword lane only), which is what is measured. No AI call is made.
from opensearchpy import helpers  # noqa: E402
from origin.search_engine.opensearch_client import get_client, get_index_alias  # noqa: E402

alias = get_index_alias()
if "loadtest" not in alias:
    sys.exit(f"seed.py: refusing to write to the search index {alias!r}")
user_ids = [str(u.id) for u in users]
actions = [
    {
        "_index": alias,
        "_id": f"task:{t.task_id}:title_content",
        "_source": {
            "chunk_id": f"task:{t.task_id}:title_content",
            "entity_type": "task",
            "entity_id": f"task:{t.task_id}",
            "chunk_type": "title_content",
            "team_id": str(team.team_id),
            "acl_user_ids": user_ids,
            "task_id": str(t.task_id),
            "project_id": str(project.project_id),
            "task_status": t.status,
            "title": t.title,
            "search_text": f"{t.title}. Body text about {t.title.split(': ')[-1]} for the load test.",
        },
    }
    for t in TaskMaster.objects.filter(project=project)
]
helpers.bulk(get_client(), actions, refresh=True)
print(f"seed.py: indexed {len(actions)} task documents (no vectors) into {alias}")
payload = {
    "password": PASSWORD,
    "team_id": str(team.team_id),
    "project_id": project.project_id,
    "channel_id": str(channel.id),
    "task_ids": task_ids,
    "users": [
        {
            "email": f"loadtest-user-{i}@loadtest.invalid",
            "access": str(RefreshToken.for_user(u).access_token),
        }
        for i, u in enumerate(users)
    ],
    "db": {"name": db["NAME"], "host": db["HOST"]},
}
os.makedirs(os.path.dirname(OUT), exist_ok=True)
with open(OUT, "w") as fh:
    json.dump(payload, fh)
print(
    f"seed.py: {len(users)} users, {len(task_ids)} tasks, team {team.team_id}, "
    f"channel {channel.id} -> {OUT} (db {connection.settings_dict['NAME']})"
)
