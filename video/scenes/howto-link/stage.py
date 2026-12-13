# Film set for how-to H5: the dates of the Line map clip (line-map/stage.py) without its added
# link, so that the scene has a link to make. Local demo data only.
from datetime import date

from django.core.cache import cache

from origin.models.task.task_models import TaskMaster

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
cache.clear()
print("ROOT", root.project_id, root.task_id)
