# Film set for the Runway clip, and the start of the sets of the Workload, Graph and Working days
# clips: the demo's "Billing & Plans Revamp" milestone with short titles, four people, dates and
# links. A change here shows in all four. Local demo data only. The dates are fixed: the scenes set
# the app's "today" beside them (Monday 14 December 2026).
from datetime import date

from django.core.cache import cache

from origin.models.project.prj_models import ProjectMembers
from origin.models.task.task_models import TaskDependency, TaskMaster

root = (
    TaskMaster.objects.filter(title="Billing & Plans Revamp", is_deleted=False)
    .order_by("-task_id")
    .first()
)
rows = list(
    TaskMaster.objects.filter(milestone=root.milestone, is_deleted=False, is_milestone=False)
    .order_by("task_id")
)
me = root.reporter
bots = sorted(
    (m.attendee for m in ProjectMembers.objects.filter(project=root.project) if m.attendee != me),
    key=lambda u: u.email,
)[:3]
ana, ben, cleo = bots

SET = [  # seeded title, short title, person, status, effort, due, start
    ("Define billing plans and entitlements matrix", "Agree on the plans", ana, "WIP", "Moderate", date(2026, 12, 16), date(2026, 12, 14)),
    ("Integrate payment provider sandbox", "Connect payments", ben, "Blocked", "Extensive", date(2026, 12, 23), None),
    ("Usage metering pipeline for plan limits", "Count usage", ben, "Blocked", "High", date(2026, 12, 30), None),
    ("Build subscription upgrade and downgrade flow", "Upgrade flow", ben, "Blocked", "Extensive", date(2026, 12, 29), None),
    ("Billing admin dashboard for support", "Support dashboard", cleo, "Open", "Low", date(2026, 12, 28), None),
    ("Invoice PDF and receipt email templates", "Receipt emails", me, "Open", "Moderate", date(2026, 12, 29), None),
]
kids = []
for old, new, who, status, effort, due, start in SET:
    task = TaskMaster.objects.get(pk__in=[r.pk for r in rows], title__in=(old, new))
    TaskMaster.objects.filter(pk=task.pk).update(
        title=new, assignee=who, status=status, effort_level=effort, due_date=due, start_date=start
    )
    kids.append(task)
TaskDependency.objects.filter(blocked_task__in=rows).delete()
TaskDependency.objects.filter(blocker_task__in=rows).delete()
for blocker, blocked in ((0, 1), (1, 2), (1, 3)):
    TaskDependency.objects.create(
        blocker_task=kids[blocker], blocked_task=kids[blocked], team=root.team, created_by=me
    )
# Other seeded rows of the milestone would only add noise.
TaskMaster.objects.filter(pk__in=[r.pk for r in rows]).exclude(pk__in=[k.pk for k in kids]).update(
    is_deleted=True
)
end = date(2026, 12, 30)
TaskMaster.objects.filter(pk=root.pk).update(due_date=end)
type(root.milestone).objects.filter(pk=root.milestone.pk).update(due_date=end)
cache.clear()
print("ROOT", root.project_id, root.task_id)
print("PEOPLE", [u.username for u in (me, *bots)])
