# Local demo data only: gives the newest demo visitor three skills of their own, so that the `/`
# menu under the ask box has something to pick.
from django.core.cache import cache

from origin.models.common.team_models import TeamMembers
from origin.models.common.user_models import CustomUser
from origin.services.skills import service

visitor = (
    CustomUser.objects.filter(is_demo=True, username="Sam Taylor").order_by("-ts_created_at").first()
)
team = TeamMembers.objects.filter(attendee=visitor).first().team
for title, description in [
    ("Friday review", "What got done, what slipped, and the top five for next week."),
    ("Client update", "Where the work stands, written for a client."),
    ("Customer replies", "A first draft of an answer, from what the team already decided."),
]:
    body = f"# {title}\n\n{description}"
    service.create(
        visitor,
        team.team_id,
        service.Fields(title=title, description=description, body_markdown=body),
    )
cache.clear()
print("SKILLS")
