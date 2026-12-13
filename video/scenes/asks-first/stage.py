# The filmed person is an ordinary member, not a demo visitor: a visitor's AI is fixed to one
# provider and a small budget. Low effort keeps the few real calls of a take cheap.
from django.core.cache import cache

from origin.models.task.task_models import TaskMaster

task = TaskMaster.objects.filter(title="Draft the announcement", is_deleted=False).latest("task_id")
member = task.team.owner
member.is_demo = False
member.preferred_llm_provider = "claude"
member.preferred_llm_effort = "low"
member.save()
cache.clear()
print("TASK", task.project_id, task.task_id)
