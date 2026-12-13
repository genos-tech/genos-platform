# Local demo data only: a week of work passes, three of the project's tasks are closed.
from django.core.cache import cache

from origin.models.common.user_models import CustomUser
from origin.models.task.task_models import TaskMaster

visitor = (
    CustomUser.objects.filter(is_demo=True, username="Sam Taylor").order_by("-ts_created_at").first()
)
project = TaskMaster.objects.filter(
    assignee__isnull=False, title__startswith="Investigate slow homepage", reporter=visitor
).first().project_id
for start in ("Implement responsive", "Set up Plausible", "Investigate slow homepage"):
    task = TaskMaster.objects.get(project_id=getattr(project, "pk", project), title__startswith=start)
    task.status = "Closed"
    task.save()
    print("STAGE closed", task.title)
cache.clear()
