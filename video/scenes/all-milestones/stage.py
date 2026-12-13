# Film set for the all-milestones clip: the demo's roadmap project with four milestones, one
# late, one that will miss its date, one on track and one only waiting. Local demo data only. The
# dates are fixed: scene.mjs sets the app's "today" beside them (Monday 14 December 2026).
from datetime import date

from django.core.cache import cache

from origin.models.project.prj_models import ProjectMaster
from origin.models.task.milestone_models import MilestoneMaster
from origin.models.task.task_models import TaskDependency, TaskMaster
from origin.services.demo_seeder import _create_milestone_with_backing_task

billing = (
    TaskMaster.objects.filter(title="Billing & Plans Revamp", is_deleted=False)
    .order_by("-task_id")
    .first()
)
project = billing.project
me = billing.reporter
team = billing.team
ProjectMaster.objects.filter(pk=project.pk).update(project_name="Q4 Roadmap")

# The first milestone is named after the quarter the demo was made in.
discovery = MilestoneMaster.objects.get(project=project, title__endswith="Discovery Sprint")
revamp = MilestoneMaster.objects.get(project=project, title="Billing & Plans Revamp")


def make(title, due):
    milestone, _ = _create_milestone_with_backing_task(
        team,
        project,
        billing.sprint,
        me,
        [],
        {"title": title, "status": "Open", "priority": "Normal", "body": {}},
    )
    return milestone


mobile = make("Mobile app beta", None)
security = make("Security review", None)


def named(milestone, title, due):
    MilestoneMaster.objects.filter(pk=milestone.pk).update(title=title, due_date=due)
    TaskMaster.objects.filter(pk=milestone.task_id).update(title=title, due_date=due, status="Open")


def fill(milestone, specs):
    """Keeps only these tasks in the milestone: (title, status, effort, due)."""
    TaskDependency.objects.filter(blocked_task__milestone=milestone).delete()
    TaskDependency.objects.filter(blocker_task__milestone=milestone).delete()
    TaskMaster.objects.filter(milestone=milestone, is_milestone=False).update(is_deleted=True)
    made = []
    for title, status, effort, due in specs:
        made.append(
            TaskMaster.objects.create(
                team=team,
                project=project,
                sprint=billing.sprint,
                reporter=me,
                assignee=me,
                milestone=milestone,
                parent_task_id=milestone.task_id,
                root_task_id=milestone.task_id,
                title=title,
                status=status,
                priority="Normal",
                effort_level=effort,
                due_date=due,
                content={},
                tags=[],
                mentioned_user_ids=[],
            )
        )
    return made


# Late: the date has passed and work is left.
named(discovery, "Customer research", date(2026, 12, 10))
fill(
    discovery,
    [
        ("Sum up the interviews", "WIP", "Moderate", date(2026, 12, 9)),
        ("Compare competitors", "Open", "Low", date(2026, 12, 10)),
    ],
)
# Will miss: more work in a chain than days left.
named(revamp, "Billing & Plans Revamp", date(2026, 12, 18))
a, b, c = fill(
    revamp,
    [
        ("Connect payments", "WIP", "Extensive", None),
        ("Count usage", "Open", "High", None),
        ("Upgrade flow", "Open", "Extensive", None),
    ],
)
for blocker, blocked in ((a, b), (b, c)):
    TaskDependency.objects.create(
        blocker_task=blocker, blocked_task=blocked, team=team, created_by=me
    )
    TaskMaster.objects.filter(pk=blocked.pk).update(status="Blocked")
# On track.
named(mobile, "Mobile app beta", date(2027, 1, 15))
fill(
    mobile,
    [
        ("Sign-in on phones", "WIP", "Moderate", date(2026, 12, 18)),
        ("Push notifications", "Open", "High", date(2027, 1, 8)),
    ],
)
# Only waiting: every open task is Pending.
named(security, "Security review", date(2027, 1, 22))
fill(
    security,
    [
        ("Wait for the audit report", "Pending", "Moderate", date(2027, 1, 12)),
        ("Sign the vendor contract", "Pending", "Low", date(2027, 1, 14)),
    ],
)
cache.clear()
print("PROJECT", project.pk, discovery.task_id, revamp.task_id)
