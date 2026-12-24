from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("organization", "0017_role_is_system"),
    ]

    operations = [
        migrations.AlterField(
            model_name="actingappointment",
            name="principal",
            field=models.ForeignKey(
                blank=True,
                help_text="The absent office holder; empty when the office is vacant.",
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="acting_appointments_as_principal",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
    ]
