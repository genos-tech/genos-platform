# Local demo data only: indexes the newest demo visitor's workspace, so that the search under the
# ask box finds it. The local stack holds no AI key, so every chunk gets the same placeholder
# vector in this shell process: matches then come from keywords, and nothing is billed.
from django.core.management import call_command

from origin.models.common.team_models import TeamMembers
from origin.models.common.user_models import CustomUser
from origin.search_engine import ingestion
from origin.search_engine.embeddings import get_active_embedding_dimensions

size = get_active_embedding_dimensions()
ingestion.embed_texts = lambda texts: [[1.0] + [0.0] * (size - 1) for _ in texts]

visitor = (
    CustomUser.objects.filter(is_demo=True, username="Sam Taylor").order_by("-ts_created_at").first()
)
team = TeamMembers.objects.filter(attendee=visitor).first().team
call_command("opensearch_setup")
call_command("opensearch_reindex", "--team-id", str(team.team_id))
print("INDEXED")
