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
# The clip says they see "only this project", which holds once per database: after an earlier take
# the second company still has that take's share.
if TeamMaster.objects.filter(team_name="Northwind Studio").exists():
    raise SystemExit("Film howto-share on a fresh stack: npm run stack:down")
# The address is stored encrypted, so it is not what the row is looked up by.
carol = CustomUser.objects.create(
    username="Carol Reed", email="carol@example.com", is_email_verified=True
)
carol.set_password("local-film-only")
carol.save()
theirs = TeamMaster.objects.create(
    team_name="Northwind Studio", team_email="northwind@example.com", owner=carol, plan="pro"
)
TeamMembers.objects.create(team=theirs, attendee=carol)
row = connections.request_connection(ours.team_id, theirs.team_id, visitor)
connections.respond_to_connection(row, carol, True)
cache.clear()
print("TEAM", theirs.team_name)
print("MATE Carol", "carol@example.com")
