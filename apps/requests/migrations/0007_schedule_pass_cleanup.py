from django.db import migrations
from django.utils import timezone

SCHEDULE_NAME = "Ежедневная очистка данных пропусков"


def schedule_cleanup(apps, schema_editor):
    apps.get_model("django_q", "Schedule").objects.using(schema_editor.connection.alias).get_or_create(
        name=SCHEDULE_NAME,
        defaults={
            "func": "django.core.management.call_command",
            "args": repr("purge_expired_passes"),
            "schedule_type": "D",
            "repeats": -1,
            "next_run": timezone.now(),
        },
    )


def remove_schedule(apps, schema_editor):
    apps.get_model("django_q", "Schedule").objects.using(schema_editor.connection.alias).filter(
        name=SCHEDULE_NAME,
    ).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("requests", "0006_alter_hqrequest_image_and_more"),
        ("django_q", "0019_alter_task_options_alter_ormq_key_alter_ormq_lock_and_more"),
    ]
    operations = [migrations.RunPython(schedule_cleanup, remove_schedule)]
