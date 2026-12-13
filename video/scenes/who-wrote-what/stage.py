# Finds the demo's "Book the demo room": part of it was written by a connected Claude app, part by
# the visitor in Genos (origin/services/demo_launch_plan.py). Nothing is changed.
from origin.models.task.task_models import TaskMaster

task = TaskMaster.objects.filter(title="Book the demo room", is_deleted=False).latest("task_id")
print("TASK", task.project_id, task.task_id)
