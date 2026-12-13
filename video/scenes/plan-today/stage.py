# Local demo data only: the visitor starts with no to-dos, so the film can start the day's list
# and fill it with a student's lines in place of the demo's product-team ones.
from django.core.cache import cache

from origin.models.chat.todo_models import ToDoCategory, ToDoGroup, ToDoSchedule
from origin.models.common.user_models import CustomUser

visitor = (
    CustomUser.objects.filter(is_demo=True, username="Sam Taylor").order_by("-ts_created_at").first()
)
for model in (ToDoSchedule, ToDoGroup, ToDoCategory):
    model.objects.filter(user=visitor).delete()
cache.clear()
