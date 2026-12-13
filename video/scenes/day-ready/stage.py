# Local demo data only: of the visitor's own open tasks, one is overdue and two are due today.
from datetime import timedelta

from django.core.cache import cache

from origin.models.common.user_models import CustomUser
from origin.models.task.task_models import TaskMaster
from origin.services.user_time import user_today

visitor = (
    CustomUser.objects.filter(is_demo=True, username="Sam Taylor").order_by("-ts_created_at").first()
)
today = user_today(visitor)
# Not the milestone's own row: a day plan is about tasks.
mine = list(
    TaskMaster.objects.filter(assignee=visitor, is_deleted=False, status__in=["Open", "WIP"])
    .exclude(title__startswith="v1.0")
    .order_by("due_date", "pk")[:3]
)
for task, day in zip(mine, [today - timedelta(days=2), today, today]):
    task.due_date = day
    task.save(update_fields=["due_date"])
    print("STAGE", task.title, day)
cache.clear()
