# Finds the demo's "Draft the announcement", and fills the search index: the box searches while one
# types, and Genos AI searches for the task it is asked about.
from django.core.management import call_command

from origin.models.task.task_models import TaskMaster

task = TaskMaster.objects.filter(title="Draft the announcement", is_deleted=False).latest("task_id")
call_command("opensearch_setup")
call_command("opensearch_reindex", team_id=str(task.team_id))
print("TASK", task.project_id, task.task_id)
