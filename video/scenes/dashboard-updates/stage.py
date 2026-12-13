# Local demo data only: a weekly dashboard of Website Redesign, run once through the app's own
# schedule service ("last week's page"). The plain page: no AI.
from django.conf import settings

from origin.models.common.team_models import TeamMembers
from origin.models.common.user_models import CustomUser
from origin.models.task.task_models import TaskMaster
from origin.search_engine.agent.tools.base import ToolContext
from origin.services import schedules

visitor = (
    CustomUser.objects.filter(is_demo=True, username="Sam Taylor").order_by("-ts_created_at").first()
)
team = TeamMembers.objects.filter(attendee=visitor).first().team
project = TaskMaster.objects.filter(
    team=team, title__startswith="Investigate slow homepage"
).first().project_id
ctx = ToolContext(team_id=str(team.team_id), user_id=str(visitor.id))
settings.SCHEDULE_RUN_NOW_MODE = "sync"  # this process ends before a child could
sched = schedules.create(
    ctx,
    name="Website dashboard",
    job="ai_dashboard",
    params={"kind": "project", "project_id": getattr(project, "pk", project), "period": "month"},
    frequency="weekly",
    weekdays=[0],
    time_of_day="09:00",
)
print("STAGE", schedules.run_now(ctx, sched.pk))
