# Local demo data only: three of the visitor's open tasks get dates, so that the morning plan has
# one overdue and two due today. The report is dated by the server's clock, so these are too.
from datetime import timedelta
from zoneinfo import ZoneInfo

from django.core.cache import cache
from django.utils import timezone

from origin.models.common.user_models import CustomUser
from origin.models.task.task_models import TaskMaster

visitor = (
    CustomUser.objects.filter(is_demo=True, username="Sam Taylor").order_by("-ts_created_at").first()
)
mine = TaskMaster.objects.filter(assignee=visitor, is_deleted=False, is_milestone=False)
tasks = list(mine.exclude(status__in=["Closed", "Rejected"]).order_by("task_id")[:3])
if len(tasks) < 3:
    raise SystemExit(f"the demo gives the visitor only {len(tasks)} open tasks")
today = timezone.localdate(timezone=ZoneInfo("Asia/Tokyo"))
for task, late in zip(tasks, [2, 0, 0]):
    TaskMaster.objects.filter(pk=task.pk).update(due_date=today - timedelta(days=late))
cache.clear()
print("STAGED", len(tasks))
