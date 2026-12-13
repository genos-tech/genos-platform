# Gives the demo visitor a second, private team, so that there is something to choose, and a
# password: Genos asks for it before an app is connected, and a demo visitor has none.
from django.contrib.auth import get_user_model
from django.core.cache import cache

from origin.models.common.team_models import TeamMaster, TeamMembers

team = TeamMaster.objects.filter(is_demo=True).latest("ts_created_at")
team.owner.set_password("film-demo-visitor")
team.owner.save()
TeamMaster.objects.filter(team_name="Family").delete()
family = TeamMaster.objects.create(
    team_name="Family", team_email="family@example.com", owner=team.owner, is_demo=True, plan="pro"
)
TeamMembers.objects.create(team=family, attendee=team.owner)
cache.clear()
print("VISITOR", team.owner.email, team.team_id, family.team_id)
print("TEAM", team.team_name)
