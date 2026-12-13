# After ../runway/stage.py: the later tasks of the chain lose their due dates, so Genos estimates
# them in the project's working days, across a weekend.
from django.core.cache import cache

from origin.models.task.task_models import TaskMaster

root = (
    TaskMaster.objects.filter(title="Billing & Plans Revamp", is_deleted=False)
    .order_by("-task_id")
    .first()
)
tasks = TaskMaster.objects.filter(milestone=root.milestone, is_deleted=False)
tasks.filter(title__in=("Connect payments", "Count usage", "Upgrade flow")).update(due_date=None)
cache.clear()
