from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("squads", "0005_remove_membership_unique_active_membership_per_user_and_more"),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name="membership",
            name="unique_active_membership_user",
        ),
        migrations.AddConstraint(
            model_name="membership",
            constraint=models.UniqueConstraint(
                condition=models.Q(is_active=True),
                fields=("user",),
                name="unique_active_membership_per_user",
            ),
        ),
    ]
