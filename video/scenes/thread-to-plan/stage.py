# A short thread in the team's general chat, ready to become a plan. The filmed person is an
# ordinary member (see scenes/asks-first/stage.py).
from django.core.cache import cache

from origin.models.chat.unified_models import Channel, Message
from origin.models.common.team_models import TeamMaster, TeamMembers
from origin.models.project.prj_models import ProjectMaster, ProjectMembers
from origin.services.demo_blocks import _text_body

team = TeamMaster.objects.filter(is_demo=True).latest("ts_created_at")
member = team.owner
member.is_demo = False
member.preferred_llm_provider = "claude"
member.preferred_llm_effort = "low"
member.save()
people = {m.attendee.username.split()[0]: m.attendee for m in TeamMembers.objects.filter(team=team)}
channel = Channel.objects.get(team=team, title__startswith="general")
seq = Message.objects.filter(channel=channel).order_by("-seq").first().seq


def say(name, text, root=None):
    global seq
    seq += 1
    return Message.objects.create(
        channel=channel, sender=people[name], seq=seq, body=_text_body(text), body_text=text,
        is_thread_reply=root is not None, parent=root, thread_root=root, metadata={},
    )


root = say("Alice", "We open the new shop page on January 15.")
REPLIES = [
    ("Bob", "We need new photos first."),
    ("Carol", "I can write the text."),
    ("Bob", "Then I build the page."),
    ("Alice", "Let's test it on phones."),
    ("Carol", "And tell our customers."),
]
for name, text in REPLIES:
    say(name, text, root)
root.reply_count = len(REPLIES)
root.save(update_fields=["reply_count", "ts_updated_at"])
project = ProjectMaster.objects.create(
    team=team, project_name="Shop page", code="SHOP", owner=member, project_system_user=member,
    is_private=False,
)
ProjectMembers.objects.bulk_create(
    [ProjectMembers(team=team, project=project, attendee=person) for person in people.values()]
)
cache.clear()
print("PROJECT", project.project_id)
