# Film set: gives the demo's "Billing & Plans Revamp" milestone dates and links that read well on
# camera. Local demo data only. The dates are fixed: scene.mjs sets the app's "today" beside them.
from datetime import date

from django.core.cache import cache

from origin.models.task.task_models import TaskDependency, TaskMaster

root = (
    TaskMaster.objects.filter(title="Billing & Plans Revamp", is_deleted=False)
    .order_by("-task_id")
    .first()
)


def kid(*titles):
    return TaskMaster.objects.get(milestone=root.milestone, is_deleted=False, title__in=titles)


SET = [  # seeded title, short title, status, effort, due
    ("Define billing plans and entitlements matrix", "Agree on the plans", "WIP", "Moderate", date(2026, 12, 16)),
    ("Integrate payment provider sandbox", "Connect payments", "Blocked", "High", date(2026, 12, 21)),
    ("Usage metering pipeline for plan limits", "Count usage", "Blocked", "High", date(2026, 12, 23)),
    ("Build subscription upgrade and downgrade flow", "Upgrade flow", "Blocked", "High", date(2026, 12, 28)),
    ("Billing admin dashboard for support", "Support dashboard", "Blocked", "High", date(2026, 12, 31)),
    ("Invoice PDF and receipt email templates", "Receipt emails", "Blocked", "Moderate", date(2026, 12, 25)),
]
kids = []
for old, new, status, effort, due in SET:
    task = kid(old, new)
    TaskMaster.objects.filter(pk=task.pk).update(
        title=new, status=status, effort_level=effort, due_date=due
    )
    kids.append(task)
TaskMaster.objects.filter(pk=root.pk).update(due_date=date(2027, 1, 4))
milestone = root.milestone
for field in ("due_date", "target_date", "end_date"):
    if hasattr(milestone, field):
        type(milestone).objects.filter(pk=milestone.pk).update(**{field: date(2027, 1, 4)})
TaskDependency.objects.get_or_create(
    blocker_task=kids[2],
    blocked_task=kids[5],
    defaults={"team": root.team, "created_by": root.reporter},
)
cache.clear()
print("ROOT", root.project_id, root.task_id)
