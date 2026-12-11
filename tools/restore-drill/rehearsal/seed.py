# Runs inside the stand-in api (manage.py shell): a password + two-factor user
# on the seeded demo workspace, one task note and one uploaded file.
from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.apps import apps
from origin.services import mfa, totp

User = get_user_model()
u = User.objects.with_email("drill-owner@example.test").first()
u.set_password("standin-pass-123")
u.is_email_verified = True
u.save()
if not getattr(getattr(u, "mfa", None), "is_enabled", False):
    secret, _ = mfa.begin_setup(u)
    mfa.confirm_setup(u, totp.totp(secret))
    open("/tmp/totp_secret", "w").write(secret)

Task = apps.get_model("origin", "TaskMaster")
Note = apps.get_model("origin", "TaskNoteMaster")
Att = apps.get_model("origin", "TaskAttachments")
team_ids = list(Task.objects.values_list("team_id", flat=True).distinct())
task = Task.objects.filter(team_id__in=team_ids).order_by("task_id").first()
note = Note.objects.filter(team_id=task.team_id).first() or Note.objects.create(
    team_id=task.team_id, project_id=task.project_id, owner=u, task=task, title="Stand-in note"
)
if not Att.objects.exists():
    a = Att(task=task, attachment_id=1, original_filename="standin.txt")
    a.attached_file.save("standin.txt", ContentFile(b"stand-in upload\n" * 100), save=True)
print("IDS", task.task_id, note.note_id)
