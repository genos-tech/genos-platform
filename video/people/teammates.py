# Local demo data only: gives the newest demo visitor's teammates a password, so a scene can
# sign one in as a second person. Prints "MATE <first name> <email>".
from django.core.cache import cache

from origin.models.common.team_models import TeamMembers
from origin.models.common.user_models import CustomUser

visitor = (
    CustomUser.objects.filter(is_demo=True, username="Sam Taylor").order_by("-ts_created_at").first()
)
team = TeamMembers.objects.filter(attendee=visitor).first().team
print("TEAM", team.team_name)
for row in TeamMembers.objects.filter(team=team).exclude(attendee=visitor):
    mate = row.attendee
    if not mate.is_demo:
        continue
    # Once: setting a password again signs out whoever is already in.
    if not mate.has_usable_password():
        mate.set_password("local-film-only")
        mate.is_email_verified = True
        mate.save()
    print("MATE", mate.username.split()[0], mate.email)
cache.clear()
