# Local demo data only: a second company, already connected to the visitor's team, with one person
# who can sign in. Prints "MATE Carol <email>" and "TEAM <name>".
from django.core.cache import cache

from origin.models.common.team_models import TeamMaster, TeamMembers
from origin.models.common.user_models import CustomUser
from origin.services import team_connection as connections

visitor = (
    CustomUser.objects.filter(is_demo=True, username="Sam Taylor").order_by("-ts_created_at").first()
)
ours = TeamMembers.objects.filter(attendee=visitor).first().team
# Once per database: a kept stack is filmed again with the same second company.
# The address is stored encrypted, so it is not what the row is looked up by.
carol, new = CustomUser.objects.get_or_create(
    username="Carol Reed", defaults={"email": "carol@example.com", "is_email_verified": True}
)
if new:
    carol.set_password("local-film-only")
    carol.save()
theirs, _ = TeamMaster.objects.get_or_create(
    team_name="Northwind Studio",
    defaults={"team_email": "northwind@example.com", "owner": carol, "plan": "pro"},
)
TeamMembers.objects.get_or_create(team=theirs, attendee=carol)
row = connections.request_connection(ours.team_id, theirs.team_id, visitor)
connections.respond_to_connection(row, carol, True)
cache.clear()
print("TEAM", theirs.team_name)
print("MATE Carol", "carol@example.com")
