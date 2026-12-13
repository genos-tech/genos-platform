# After ../runway/stage.py: the due dates spread over the Workload's due windows, one of them past.
from datetime import date

from django.core.cache import cache

from origin.models.task.task_models import TaskMaster

root = (
    TaskMaster.objects.filter(title="Billing & Plans Revamp", is_deleted=False)
    .order_by("-task_id")
    .first()
)
tasks = TaskMaster.objects.filter(milestone=root.milestone, is_deleted=False)
for title, due in (
    ("Receipt emails", date(2026, 12, 14)),  # today
    ("Upgrade flow", date(2026, 12, 11)),  # overdue
    ("Connect payments", date(2026, 12, 17)),  # this week
):
    tasks.filter(title=title).update(due_date=due)
cache.clear()
