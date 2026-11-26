"""Deactivation guards for the bulk account synchronisers."""

import tempfile
import uuid
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from django.core.management import call_command
from django.test import TestCase

from accounts.models import User
from correspondence.models import Correspondence
from integrations.hrms_service import HRMSSyncService
from integrations.models import HRMSConnector


class DeactivationGuardTests(TestCase):
    def setUp(self):
        self.blocked = User.objects.create_user(
            username="blocked.staff",
            email="blocked.staff@npa.gov.ng",
            password="x",
            employee_id="E-100",
            first_name="BLOCKED",
            last_name="STAFF",
        )
        self.free = User.objects.create_user(
            username="free.staff",
            email="free.staff@npa.gov.ng",
            password="x",
            employee_id="E-200",
            first_name="FREE",
            last_name="STAFF",
        )
        self.correspondence = Correspondence.objects.create(
            reference_number=f"NPA/GUARD/{uuid.uuid4().hex[:8].upper()}",
            subject="Guard test",
            sender_name="Test",
            created_by=self.blocked,
            current_approver=self.blocked,
            status=Correspondence.Status.IN_PROGRESS,
            priority=Correspondence.Priority.MEDIUM,
        )

    def _workbook(self, path: Path):
        from openpyxl import Workbook

        workbook = Workbook()
        sheet = workbook.active
        sheet.append(
            [
                "Employee Number",
                "Person No.",
                "Title",
                "Surname",
                "First Name",
                "Middle Name",
                "Grade Level",
                "Designation",
                "Email Address",
            ]
        )
        sheet.append(
            [
                "9999",
                "A9999",
                "Mr.",
                "NEWPERSON",
                "ADA",
                "NGOZI",
                "SSS2",
                "OFFICER II",
                "ada.newperson@nigerianports.gov.ng",
            ]
        )
        workbook.save(path)

    def test_nominal_roll_leaves_blocked_accounts_active(self):
        with tempfile.TemporaryDirectory() as tmp:
            workbook_path = Path(tmp) / "roll.xlsx"
            links_path = Path(tmp) / "links.csv"
            self._workbook(workbook_path)

            out = StringIO()
            call_command(
                "import_nominal_roll",
                str(workbook_path),
                "--apply",
                "--deactivate-missing",
                "--first-login-out",
                str(links_path),
                "--first-login-base-url",
                "https://ecm.example.gov.ng",
                stdout=out,
            )

        self.blocked.refresh_from_db()
        self.free.refresh_from_db()
        self.assertTrue(self.blocked.is_active)
        self.assertFalse(self.free.is_active)
        output = out.getvalue()
        self.assertIn("kept active", output)
        self.assertIn("1 open approval(s)", output)

    def test_hrms_sync_leaves_blocked_accounts_active(self):
        connector = HRMSConnector.objects.create(
            name="Test HRMS",
            base_url="https://hrms.example",
            deactivate_exited_staff=True,
        )
        payload = {
            "staff": [
                {
                    "employee_id": "E-100",
                    "email": "blocked.staff@npa.gov.ng",
                    "status": "retired",
                },
                {
                    "employee_id": "E-200",
                    "email": "free.staff@npa.gov.ng",
                    "status": "retired",
                },
            ]
        }

        with patch(
            "integrations.hrms_service.get_json", return_value=(200, payload)
        ):
            result = HRMSSyncService.sync_staff(str(connector.id))

        self.assertTrue(result["success"])
        self.assertEqual(result["staff_deactivation_blocked"], 1)
        self.assertEqual(result["staff_deactivated"], 1)
        self.blocked.refresh_from_db()
        self.free.refresh_from_db()
        self.assertTrue(self.blocked.is_active)
        self.assertFalse(self.free.is_active)
