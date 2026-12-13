# Local demo data only: "tomorrow morning" arrives now, and the reminder is delivered by the same
# service the scheduled job runs.
from datetime import timedelta

from django.core.cache import cache
from django.utils import timezone

from origin.models.chat.unified_models import MessageReminder
from origin.services.message_reminders import fire_due

MessageReminder.objects.filter(fired_at__isnull=True).update(
    remind_at=timezone.now() - timedelta(minutes=1)
)
print("STAGE", fire_due())
cache.clear()
