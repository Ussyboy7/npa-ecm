"""Tests for the account handover command and deactivation guard."""

import uuid
from datetime import timedelta
from io import StringIO

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from accounts.handover import build_handover_plan, deactivation_blockers
from accounts.models import User
from audit.models import ActivityLog
from correspondence.models import (
    Correspondence,
    CorrespondenceDelegation,
    CorrespondenceDistribution,
    Delegation,
    Minute,
)
from organization.models import (
    ActingAppointment,
    Department,
    Directorate,
    Division,
    Office,
    OfficeMembership,
    Role,
)
from organization.office_access import get_office_queue_office_ids
from workflow.models import ApprovalTask


class HandoverUserTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.directorate = Directorate.objects.create(
            name="Handover Directorate", code="HND_DIR"
        )
        self.division = Division.objects.create(
            name="Handover Division", code="HND_DIV", directorate=self.directorate
        )
        self.department = Department.objects.create(
            name="Handover Department", code="HND_DEPT", division=self.division
        )
        self.office = Office.objects.create(
            name="Handover Office",
            code="HND-OFF",
            office_type=Office.OfficeTier.GENERAL_MANAGER,
            division=self.division,
            department=self.department,
            directorate=self.directorate,
        )
        self.gm_role, _ = Role.objects.get_or_create(
            name="General Manager",
            defaults={"permissions": {"can_manage_users": True}},
        )
        self.agm_role, _ = Role.objects.get_or_create(
            name="Assistant General Manager",
            defaults={"permissions": {"can_manage_users": True}},
        )
        self.staff_role, _ = Role.objects.get_or_create(
            name="Handover Staff",
            defaults={"permissions": {"can_manage_users": True}},
        )

        def make_user(username, **overrides):
            values = {
                "username": username,
                "email": f"{username}@example.com",
                "password": "x",
                "grade_level": "MSS1",
                "system_role": self.gm_role,
                "directorate": self.directorate,
                "division": self.division,
            }
            values.update(overrides)
            return User.objects.create_user(**values)

        self.make_user = make_user
        self.departing = make_user("old.gm")
        self.successor = make_user("new.gm")
        self.assistant = make_user(
            "assistant.one", grade_level="SSS1", system_role=self.staff_role
        )
        self.acting_user = make_user(
            "acting.one", grade_level="SSS1", system_role=self.staff_role
        )
        self.admin = User.objects.create_superuser(
            username="handover.admin",
            email="handover.admin@example.com",
            password="x",
        )

        OfficeMembership.objects.create(
            user=self.departing,
            office=self.office,
            assignment_role=OfficeMembership.AssignmentRole.PRINCIPAL,
            is_primary=True,
            is_active=True,
        )
        OfficeMembership.objects.create(
            user=self.successor,
            office=self.office,
            assignment_role=OfficeMembership.AssignmentRole.STAFF,
            is_primary=False,
            is_active=True,
        )
        self.division.general_manager = self.departing
        self.division.save(update_fields=["general_manager"])

        self.correspondence = Correspondence.objects.create(
            reference_number=f"NPA/HND/{uuid.uuid4().hex[:8].upper()}",
            subject="Handover test",
            sender_name="Test",
            created_by=self.departing,
            owning_office=self.office,
            current_office=self.office,
            current_approver=self.departing,
            status=Correspondence.Status.IN_PROGRESS,
            priority=Correspondence.Priority.MEDIUM,
            division=self.division,
        )
        self.minute = Minute.objects.create(
            correspondence=self.correspondence,
            user=self.departing,
            action_type="minute",
            minute_text="Please handle",
            from_office=self.office,
            to_user=self.departing,
            step_number=1,
        )
        self.distribution = CorrespondenceDistribution.objects.create(
            correspondence=self.correspondence,
            recipient_type=CorrespondenceDistribution.RecipientType.USER,
            user=self.departing,
            added_by=self.departing,
            purpose=CorrespondenceDistribution.Purpose.ACTION,
            is_active=True,
        )
        self.delegation = Delegation.objects.create(
            principal=self.departing,
            assistant=self.assistant,
            active=True,
        )
        self.correspondence_delegation = CorrespondenceDelegation.objects.create(
            correspondence=self.correspondence,
            principal=self.departing,
            assistant=self.assistant,
            status=CorrespondenceDelegation.Status.ACTIVE,
        )
        self.task = ApprovalTask.objects.create(
            correspondence=self.correspondence,
            assignee=self.departing,
            status=ApprovalTask.Status.PENDING,
        )
        self.acting = ActingAppointment.objects.create(
            office=self.office,
            principal=self.departing,
            acting_user=self.acting_user,
            starts_at=timezone.now() - timedelta(days=1),
            is_active=True,
        )
        self.history = ActivityLog.objects.create(
            user=self.departing,
            action=ActivityLog.ActionType.CORRESPONDENCE_MINUTED,
            object_type="correspondence",
            object_id=str(self.correspondence.id),
            description="Historical action by the departing user",
        )

    def _run(self, **options):
        out = StringIO()
        call_command(
            "handover_user",
            from_username="old.gm",
            to_username="new.gm",
            stdout=out,
            **options,
        )
        return out.getvalue()

    def test_dry_run_changes_nothing(self):
        output = self._run()

        self.assertIn("Dry run: nothing written", output)
        self.correspondence.refresh_from_db()
        self.assertEqual(self.correspondence.current_approver_id, self.departing.id)
        self.assertTrue(
            OfficeMembership.objects.get(
                user=self.departing, office=self.office
            ).is_active
        )

    def test_apply_moves_every_category(self):
        output = self._run(apply=True, actor_username="handover.admin")

        self.assertIn("Handed over work", output)
        self.correspondence.refresh_from_db()
        self.minute.refresh_from_db()
        self.distribution.refresh_from_db()
        self.delegation.refresh_from_db()
        self.correspondence_delegation.refresh_from_db()
        self.task.refresh_from_db()
        self.acting.refresh_from_db()
        self.division.refresh_from_db()

        self.assertEqual(self.correspondence.current_approver_id, self.successor.id)
        self.assertEqual(self.minute.to_user_id, self.successor.id)
        self.assertEqual(self.distribution.user_id, self.successor.id)
        self.assertEqual(self.delegation.principal_id, self.successor.id)
        self.assertEqual(
            self.correspondence_delegation.principal_id, self.successor.id
        )
        self.assertEqual(self.task.assignee_id, self.successor.id)
        self.assertEqual(self.acting.principal_id, self.successor.id)
        self.assertEqual(self.division.general_manager_id, self.successor.id)

        old_seat = OfficeMembership.objects.get(
            user=self.departing, office=self.office
        )
        new_seat = OfficeMembership.objects.get(
            user=self.successor, office=self.office
        )
        self.assertFalse(old_seat.is_active)
        self.assertEqual(
            new_seat.assignment_role, OfficeMembership.AssignmentRole.PRINCIPAL
        )
        self.assertTrue(new_seat.is_active)

        entries = ActivityLog.objects.filter(object_type="UserHandover")
        self.assertGreaterEqual(entries.count(), 6)
        self.assertTrue(
            entries.filter(metadata__category="open_approvals").exists()
        )
        self.assertTrue(entries.filter(user=self.admin).exists())

        self.history.refresh_from_db()
        self.assertEqual(self.history.user_id, self.departing.id)
        self.assertEqual(
            self.history.description, "Historical action by the departing user"
        )

    def test_handover_refuses_while_a_vacancy_acting_appointment_covers_the_seat(self):
        self.acting.is_active = False
        self.acting.save(update_fields=["is_active"])
        ActingAppointment.objects.create(
            office=self.office,
            principal=None,
            acting_user=self.acting_user,
            starts_at=timezone.now() - timedelta(days=1),
            is_active=True,
        )

        with self.assertRaises(CommandError) as raised:
            self._run(apply=True)

        message = str(raised.exception)
        self.assertIn("acting appointment", message)
        self.assertIn("vacant", message)
        self.assertTrue(
            OfficeMembership.objects.get(
                user=self.departing, office=self.office
            ).is_active
        )

    def test_handover_reports_a_vacancy_acting_seat_it_must_end(self):
        vacancy_office = Office.objects.create(
            name="Vacancy Acting Office",
            code="HND-VAC-ACT",
            office_type=Office.OfficeTier.GENERAL_MANAGER,
            division=self.division,
            directorate=self.directorate,
        )
        ActingAppointment.objects.create(
            office=vacancy_office,
            principal=None,
            acting_user=self.departing,
            starts_at=timezone.now() - timedelta(days=1),
            is_active=True,
        )

        with self.assertRaises(CommandError) as raised:
            self._run(apply=True)

        self.assertIn("vacant seat", str(raised.exception))

    def test_second_run_is_a_no_op(self):
        self._run(apply=True)

        output = self._run(apply=True)
        self.assertIn("Nothing to hand over", output)

    def test_deactivation_guard_clears_after_handover(self):
        self.assertIn("open approval(s)", " ".join(deactivation_blockers(self.departing)))
        self.assertTrue(build_handover_plan(self.departing).principal_seats)

        self._run(apply=True)

        self.assertEqual(deactivation_blockers(self.departing), [])

    def test_bulk_deactivate_refuses_while_open_work_remains(self):
        self.client.force_authenticate(self.admin)
        response = self.client.post(
            "/api/v1/accounts/users/bulk-deactivate/",
            {"user_ids": [self.departing.id]},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("users", response.data["details"])
        self.departing.refresh_from_db()
        self.assertTrue(self.departing.is_active)

    def test_patch_deactivate_refuses_while_open_work_remains(self):
        self.client.force_authenticate(self.admin)
        response = self.client.patch(
            f"/api/v1/accounts/users/{self.departing.id}/",
            {"is_active": False},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.departing.refresh_from_db()
        self.assertTrue(self.departing.is_active)

    def test_successor_from_another_division_keeps_their_own_organisation(self):
        other_directorate = Directorate.objects.create(
            name="Other Directorate", code="HND_OTHER_DIR"
        )
        other_division = Division.objects.create(
            name="Other Division",
            code="HND_OTHER_DIV",
            directorate=other_directorate,
        )
        self.successor.division = other_division
        self.successor.directorate = other_directorate
        self.successor.save(update_fields=["division", "directorate"])

        self._run(apply=True)

        self.successor.refresh_from_db()
        self.assertEqual(self.successor.division_id, other_division.id)
        self.assertEqual(self.successor.directorate_id, other_directorate.id)
        self.assertFalse(
            ActivityLog.objects.filter(
                object_type="UserHandover",
                metadata__category="successor_alignment",
            ).exists()
        )
        self.assertTrue(
            OfficeMembership.objects.filter(
                user=self.successor,
                office=self.office,
                assignment_role=OfficeMembership.AssignmentRole.PRINCIPAL,
                is_active=True,
            ).exists()
        )

    def test_successor_with_wrong_grade_and_role_is_refused(self):
        self.successor.grade_level = "MSS2"
        self.successor.system_role = self.agm_role
        self.successor.save(update_fields=["grade_level", "system_role"])

        with self.assertRaises(CommandError) as raised:
            self._run(apply=True)

        message = str(raised.exception)
        self.assertIn("cannot exercise", message)
        self.assertIn("MSS1", message)
        self.correspondence.refresh_from_db()
        self.assertEqual(self.correspondence.current_approver_id, self.departing.id)

    def test_empty_office_is_allowed_on_deactivation(self):
        vacant_division = Division.objects.create(
            name="Vacant Division",
            code="HND_VAC_DIV",
            directorate=self.directorate,
        )
        vacant_office = Office.objects.create(
            name="Vacant Office",
            code="HND-VAC-OFF",
            office_type=Office.OfficeTier.GENERAL_MANAGER,
            division=vacant_division,
            directorate=self.directorate,
        )
        vacant_user = self.make_user("vacant.gm")
        membership = OfficeMembership.objects.create(
            user=vacant_user,
            office=vacant_office,
            assignment_role=OfficeMembership.AssignmentRole.PRINCIPAL,
            is_primary=True,
            is_active=True,
        )
        vacant_division.general_manager = vacant_user
        vacant_division.save(update_fields=["general_manager"])

        self.assertEqual(deactivation_blockers(vacant_user), [])

        self.client.force_authenticate(self.admin)
        response = self.client.post(
            "/api/v1/accounts/users/bulk-deactivate/",
            {"user_ids": [vacant_user.id]},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        vacant_user.refresh_from_db()
        membership.refresh_from_db()
        vacant_division.refresh_from_db()
        self.assertFalse(vacant_user.is_active)
        self.assertFalse(membership.is_active)
        self.assertIsNone(vacant_division.general_manager_id)


class OfficeSeatHandoverAccessTests(TestCase):
    """A vacant office opens only to the person explicitly given its seat."""

    def setUp(self):
        self.client = APIClient()
        self.directorate = Directorate.objects.create(
            name="SA&DM Directorate", code="SADM_DIR"
        )
        self.division = Division.objects.create(
            name="SA&DM Division", code="SADM_DIV", directorate=self.directorate
        )
        self.department = Department.objects.create(
            name="SA&DM Department", code="SADM_DEPT", division=self.division
        )
        self.office = Office.objects.create(
            name="AGM SA&DM",
            code="AGM-SADM",
            office_type=Office.OfficeTier.ASSISTANT_GENERAL_MANAGER,
            division=self.division,
            department=self.department,
            directorate=self.directorate,
        )
        self.other_department = Department.objects.create(
            name="ICT Department", code="SADM_ICT_DEPT", division=self.division
        )
        self.other_office = Office.objects.create(
            name="AGM ICT",
            code="AGM-ICT-SADM",
            office_type=Office.OfficeTier.ASSISTANT_GENERAL_MANAGER,
            division=self.division,
            department=self.other_department,
            directorate=self.directorate,
        )
        self.foreign_directorate = Directorate.objects.create(
            name="Foreign Directorate", code="SADM_FOREIGN_DIR"
        )
        self.foreign_division = Division.objects.create(
            name="Foreign Division",
            code="SADM_FOREIGN_DIV",
            directorate=self.foreign_directorate,
        )
        self.foreign_department = Department.objects.create(
            name="Foreign Department",
            code="SADM_FOREIGN_DEPT",
            division=self.foreign_division,
        )
        self.foreign_office = Office.objects.create(
            name="Foreign AGM Office",
            code="AGM-FOREIGN-SADM",
            office_type=Office.OfficeTier.ASSISTANT_GENERAL_MANAGER,
            division=self.foreign_division,
            department=self.foreign_department,
            directorate=self.foreign_directorate,
        )
        self.agm_role, _ = Role.objects.get_or_create(
            name="Assistant General Manager", defaults={"permissions": {}}
        )

        def principal(username, *, office, department, division, directorate):
            user = User.objects.create_user(
                username=username,
                email=f"{username}@example.com",
                password="x",
                grade_level="MSS2",
                system_role=self.agm_role,
                directorate=directorate,
                division=division,
                department=department,
            )
            OfficeMembership.objects.create(
                user=user,
                office=office,
                assignment_role=OfficeMembership.AssignmentRole.PRINCIPAL,
                is_primary=True,
                is_active=True,
                can_approve=True,
            )
            return user

        self.departing = principal(
            "agm.sadm",
            office=self.office,
            department=self.department,
            division=self.division,
            directorate=self.directorate,
        )
        # Two principal managers who could cover the office, neither seated in it.
        self.candidate_a = principal(
            "pm.foreign",
            office=self.foreign_office,
            department=self.foreign_department,
            division=self.foreign_division,
            directorate=self.foreign_directorate,
        )
        self.candidate_b = principal(
            "pm.ict",
            office=self.other_office,
            department=self.other_department,
            division=self.division,
            directorate=self.directorate,
        )
        self.item = Correspondence.objects.create(
            reference_number="NPA/AGM-SADM/001",
            subject="SA&DM seat item",
            sender_name="Headquarters",
            created_by=self.departing,
            owning_office=self.office,
            current_office=self.office,
            status=Correspondence.Status.IN_PROGRESS,
            division=self.division,
        )
        self.admin = User.objects.create_superuser(
            username="seat.admin", email="seat.admin@example.com", password="x"
        )

    def _handover(self, *, to, office=None, apply=False):
        out = StringIO()
        kwargs = {"office": office} if office is not None else {}
        call_command(
            "handover_user",
            from_username=self.departing.username,
            to_username=to,
            stdout=out,
            apply=apply,
            **kwargs,
        )
        return out.getvalue()

    def _office_inbox_refs(self, user):
        self.client.force_authenticate(user=user)
        response = self.client.get(reverse("api_v1:correspondence-office-inbox"))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        return {row["reference_number"] for row in response.data.get("results", [])}

    def test_peer_principals_have_no_office_access_before_handover(self):
        for user in (self.candidate_a, self.candidate_b):
            self.assertNotIn(self.office.id, get_office_queue_office_ids(user))
            self.assertNotIn(self.item.reference_number, self._office_inbox_refs(user))
        self.assertIn(self.office.id, get_office_queue_office_ids(self.departing))
        self.assertIn(self.item.reference_number, self._office_inbox_refs(self.departing))

    def test_handover_grants_the_office_only_to_the_named_successor(self):
        before_profile = (
            self.candidate_a.division_id,
            self.candidate_a.department_id,
            self.candidate_a.directorate_id,
        )

        output = self._handover(to="pm.foreign", office="AGM-SADM", apply=True)

        self.assertIn("Handed over work", output)
        self.candidate_a.refresh_from_db()
        self.assertEqual(
            (
                self.candidate_a.division_id,
                self.candidate_a.department_id,
                self.candidate_a.directorate_id,
            ),
            before_profile,
            "the successor's organisational fields must not be rewritten",
        )
        self.assertIn(self.office.id, get_office_queue_office_ids(self.candidate_a))
        self.assertIn(
            self.item.reference_number, self._office_inbox_refs(self.candidate_a)
        )

        self.assertNotIn(self.office.id, get_office_queue_office_ids(self.candidate_b))
        self.assertNotIn(
            self.item.reference_number, self._office_inbox_refs(self.candidate_b)
        )
        self.assertFalse(
            ActivityLog.objects.filter(
                object_type="UserHandover",
                metadata__category="successor_alignment",
            ).exists()
        )

    def test_handover_keeps_leadership_outside_the_named_office(self):
        self.division.general_manager = self.departing
        self.division.save(update_fields=["general_manager"])
        self.foreign_division.general_manager = self.departing
        self.foreign_division.save(update_fields=["general_manager"])

        self._handover(to="pm.foreign", office="AGM-SADM", apply=True)

        self.division.refresh_from_db()
        self.foreign_division.refresh_from_db()
        self.assertEqual(self.division.general_manager_id, self.candidate_a.id)
        self.assertEqual(
            self.foreign_division.general_manager_id,
            self.departing.id,
            "leadership of another division must not move with this office's seat",
        )

    def test_deactivation_leaves_the_office_vacant_with_peers_still_out(self):
        self.client.force_authenticate(user=self.admin)
        response = self.client.post(
            "/api/v1/accounts/users/bulk-deactivate/",
            {"user_ids": [self.departing.id]},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertFalse(
            OfficeMembership.objects.filter(
                office=self.office,
                assignment_role=OfficeMembership.AssignmentRole.PRINCIPAL,
                is_active=True,
            ).exists()
        )
        for user in (self.candidate_a, self.candidate_b):
            self.assertNotIn(self.office.id, get_office_queue_office_ids(user))
            self.assertNotIn(self.item.reference_number, self._office_inbox_refs(user))

    def test_handover_requires_one_named_office_when_the_holder_has_several(self):
        OfficeMembership.objects.create(
            user=self.departing,
            office=self.other_office,
            assignment_role=OfficeMembership.AssignmentRole.PRINCIPAL,
            is_active=True,
            can_approve=True,
        )

        with self.assertRaises(CommandError) as raised:
            self._handover(to="pm.foreign", apply=True)

        self.assertIn("--office", str(raised.exception))
        self.assertTrue(
            OfficeMembership.objects.get(
                user=self.departing, office=self.office
            ).is_active
        )
        self.assertFalse(
            OfficeMembership.objects.filter(
                user=self.candidate_a, office=self.office
            ).exists()
        )

    def test_handover_moves_only_the_named_office_seat(self):
        second_seat = OfficeMembership.objects.create(
            user=self.departing,
            office=self.other_office,
            assignment_role=OfficeMembership.AssignmentRole.PRINCIPAL,
            is_active=True,
            can_approve=True,
        )

        self._handover(to="pm.foreign", office="AGM-SADM", apply=True)

        second_seat.refresh_from_db()
        self.assertTrue(second_seat.is_active)
        self.assertFalse(
            OfficeMembership.objects.filter(
                user=self.candidate_a, office=self.other_office
            ).exists()
        )
        self.assertFalse(
            OfficeMembership.objects.get(
                user=self.departing, office=self.office
            ).is_active
        )
        self.assertTrue(
            OfficeMembership.objects.filter(
                user=self.candidate_a,
                office=self.office,
                assignment_role=OfficeMembership.AssignmentRole.PRINCIPAL,
                is_active=True,
            ).exists()
        )
