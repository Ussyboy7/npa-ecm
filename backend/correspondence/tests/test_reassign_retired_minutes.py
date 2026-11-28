"""Tests for the retired-demo minute reassignment command."""

import uuid
from io import StringIO

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from accounts.models import User
from audit.models import ActivityLog
from correspondence.models import Correspondence, Minute
from organization.models import Directorate, Division, Office, Role


class ReassignRetiredMinutesTests(TestCase):
    def setUp(self):
        self.directorate = Directorate.objects.create(
            name="Command Test Directorate", code="RCMD_DIR"
        )
        self.division = Division.objects.create(
            name="Command Test Division",
            code="RCMD_DIV",
            directorate=self.directorate,
        )
        self.office = Office.objects.create(
            name="Command Test Office",
            code="RCMD-OFF",
            division=self.division,
            directorate=self.directorate,
        )
        role, _ = Role.objects.get_or_create(
            name="Command Test Role",
            defaults={"permissions": {"can_minute_correspondence": True}},
        )
        self.retired = User.objects.create_user(
            username="gmaudit",
            email="gmaudit@example.com",
            password="x",
            grade_level="MSS1",
            system_role=role,
            directorate=self.directorate,
            division=self.division,
            is_active=False,
        )
        self.replacement = User.objects.create_user(
            username="v.gofwan",
            email="v.gofwan@example.com",
            password="x",
            grade_level="MSS1",
            system_role=role,
            directorate=self.directorate,
            division=self.division,
        )
        self.correspondence = Correspondence.objects.create(
            reference_number=f"NPA/RCMD/{uuid.uuid4().hex[:8].upper()}",
            subject="Retired account test",
            sender_name="Test",
            created_by=self.replacement,
            owning_office=self.office,
            current_office=self.office,
            status=Correspondence.Status.IN_PROGRESS,
            priority=Correspondence.Priority.MEDIUM,
            division=self.division,
        )
        self.minute = Minute.objects.create(
            correspondence=self.correspondence,
            user=self.retired,
            action_type="minute",
            minute_text="Minute from the retired demo account",
            from_office=self.office,
            step_number=1,
        )
        self.audit = ActivityLog.objects.create(
            user=self.retired,
            action=ActivityLog.ActionType.CORRESPONDENCE_MINUTED,
            object_type="correspondence",
            object_id=str(self.correspondence.id),
            description="Historical action by the retired account",
        )

    def _run(self, **options):
        out = StringIO()
        call_command("reassign_retired_minutes", stdout=out, **options)
        return out.getvalue()

    def test_default_is_a_dry_run(self):
        output = self._run()

        self.assertIn("Dry run: would reassign 1 minute(s)", output)
        self.minute.refresh_from_db()
        self.assertEqual(self.minute.user_id, self.retired.id)

    def test_apply_reassigns_minutes_and_is_idempotent(self):
        output = self._run(apply=True)

        self.assertIn("Reassigned 1 minute(s)", output)
        self.minute.refresh_from_db()
        self.assertEqual(self.minute.user_id, self.replacement.id)

        second = self._run(apply=True)
        self.assertIn("No minutes to reassign", second)
        self.minute.refresh_from_db()
        self.assertEqual(self.minute.user_id, self.replacement.id)

    def test_audit_history_is_never_modified(self):
        self._run(apply=True)

        self.assertEqual(ActivityLog.objects.count(), 1)
        entry = ActivityLog.objects.get(pk=self.audit.pk)
        self.assertEqual(entry.user_id, self.retired.id)
        self.assertEqual(entry.description, "Historical action by the retired account")

    def test_missing_retired_account_is_skipped(self):
        output = self._run(map=["ghost=somebody"])

        self.assertIn("ghost: retired account not present", output)
        self.minute.refresh_from_db()
        self.assertEqual(self.minute.user_id, self.retired.id)

    def test_missing_replacement_fails_loudly(self):
        with self.assertRaises(CommandError):
            self._run(map=["gmaudit=no.such.user"], apply=True)

        self.minute.refresh_from_db()
        self.assertEqual(self.minute.user_id, self.retired.id)

    def test_active_retired_account_is_refused(self):
        User.objects.filter(pk=self.retired.pk).update(is_active=True)

        with self.assertRaises(CommandError):
            self._run(apply=True)
