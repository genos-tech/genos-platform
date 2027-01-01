# Finds the demo's decision note, written by a connected Claude app on the task "Confirm legal
# sign-off" (origin/services/demo_launch_plan.py). Nothing is changed.
from origin.models.note.task_note_models import TaskNoteMaster

note = TaskNoteMaster.objects.filter(title__istartswith="Decision: launch on").latest("note_id")
print("NOTE", note.project_id, note.task_id, note.title)
