"""Tests for office queue access (principal/acting/secretariat only)."""

import uuid

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from correspondence.models import Correspondence, Minute
from organization.models import Office, OfficeMembership

User = get_user_model()


class OfficeQueueAccessTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.office = Office.objects.create(name="AGM ICT", code="AGM-ICT-Q")

        self.principal = User.objects.create_user(
            username="agm_principal",
            password="testpass123",
        )
        OfficeMembership.objects.create(
            user=self.principal,
            office=self.office,
            is_active=True,
            assignment_role=OfficeMembership.AssignmentRole.PRINCIPAL,
            is_primary=True,
        )

        self.secretariat = User.objects.create_user(
            username="agm_secretariat",
            password="testpass123",
        )
        OfficeMembership.objects.create(
            user=self.secretariat,
            office=self.office,
            is_active=True,
            assignment_role=OfficeMembership.AssignmentRole.SECRETARIAT,
        )

        self.acting = User.objects.create_user(
            username="agm_acting",
            password="testpass123",
        )
        OfficeMembership.objects.create(
            user=self.acting,
            office=self.office,
            is_active=True,
            assignment_role=OfficeMembership.AssignmentRole.ACTING,
        )

        self.staff = User.objects.create_user(
            username="pm_staff",
            password="testpass123",
        )
        OfficeMembership.objects.create(
            user=self.staff,
            office=self.office,
            is_active=True,
            assignment_role=OfficeMembership.AssignmentRole.STAFF,
        )

        self.item = Correspondence.objects.create(
            reference_number=f"NPA/Q/{uuid.uuid4().hex[:8].upper()}",
            subject="Office tray item",
            sender_name="Sender",
            created_by=self.principal,
            owning_office=self.office,
            current_office=self.office,
            status=Correspondence.Status.IN_PROGRESS,
        )

    def _refs(self, response):
        return {item["reference_number"] for item in response.data.get("results", [])}

    def test_staff_office_inbox_empty(self):
        self.client.force_authenticate(user=self.staff)
        url = reverse("api_v1:correspondence-office-inbox")
        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertNotIn(self.item.reference_number, self._refs(response))
        self.assertEqual(response.data.get("count", 0), 0)

    def test_staff_office_sent_empty(self):
        self.client.force_authenticate(user=self.staff)
        url = reverse("api_v1:correspondence-office-sent")
        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data.get("count", 0), 0)
        self.assertEqual(response.data.get("results", []), [])

    def test_principal_sees_office_inbox(self):
        self.client.force_authenticate(user=self.principal)
        url = reverse("api_v1:correspondence-office-inbox")
        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn(self.item.reference_number, self._refs(response))

    def test_secretariat_sees_office_inbox(self):
        self.client.force_authenticate(user=self.secretariat)
        url = reverse("api_v1:correspondence-office-inbox")
        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn(self.item.reference_number, self._refs(response))

    def test_acting_sees_office_inbox(self):
        self.client.force_authenticate(user=self.acting)
        url = reverse("api_v1:correspondence-office-inbox")
        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn(self.item.reference_number, self._refs(response))

    def test_archived_item_leaves_office_inbox(self):
        """Archiving is a separate step after completion, so the tray must not
        take the memo back once its status moves to archived."""
        self.item.status = Correspondence.Status.ARCHIVED
        self.item.save(update_fields=["status"])

        self.client.force_authenticate(user=self.principal)
        url = reverse("api_v1:correspondence-office-inbox")
        response = self.client.get(url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertNotIn(self.item.reference_number, self._refs(response))
        self.assertEqual(response.data.get("count", 0), 0)
        self.assertEqual(response.data["summary"]["total"], 0)

    def test_completed_item_leaves_office_inbox(self):
        self.item.status = Correspondence.Status.COMPLETED
        self.item.save(update_fields=["status"])

        self.client.force_authenticate(user=self.principal)
        url = reverse("api_v1:correspondence-office-inbox")
        response = self.client.get(url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertNotIn(self.item.reference_number, self._refs(response))

    def test_archived_item_not_counted_in_sidebar_badge(self):
        self.item.status = Correspondence.Status.ARCHIVED
        self.item.save(update_fields=["status"])

        self.client.force_authenticate(user=self.principal)
        url = reverse("api_v1:correspondence-sidebar-counts")
        response = self.client.get(url)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["officeInbox"], 0)

    def _parallel_item_for_office(self, assignment_outcome="respond"):
        """A record held by another office, with a branch assigned to this one."""
        other_office = Office.objects.create(name="Audit Division", code="AUD-Q")
        item = Correspondence.objects.create(
            reference_number=f"NPA/B/{uuid.uuid4().hex[:8].upper()}",
            subject="Parallel assignment",
            sender_name="Sender",
            created_by=self.principal,
            owning_office=other_office,
            current_office=other_office,
            status=Correspondence.Status.IN_PROGRESS,
            workflow_state="parallel",
        )
        Minute.objects.create(
            correspondence=item,
            user=self.principal,
            minute_text="Verify and respond",
            action_type=Minute.ActionType.MINUTE,
            direction=item.direction,
            purpose="action",
            routing_type="parallel",
            is_parallel_branch=True,
            assignment_outcome=assignment_outcome,
            from_office=other_office,
            to_office=self.office,
        )
        return item

    def _respond_to_branch(self, item, action_type=Minute.ActionType.MINUTE, **overrides):
        return Minute.objects.create(
            correspondence=item,
            user=overrides.pop("user", self.principal),
            minute_text="Done",
            action_type=action_type,
            direction=item.direction,
            **overrides,
        )

    def test_office_addressed_parallel_branch_is_in_office_inbox(self):
        item = self._parallel_item_for_office()

        self.client.force_authenticate(user=self.principal)
        response = self.client.get(reverse("api_v1:correspondence-office-inbox"))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn(item.reference_number, self._refs(response))

        # The tray already holds self.item; the branch adds the second.
        counts = self.client.get(reverse("api_v1:correspondence-sidebar-counts"), {"refresh": "1"})
        self.assertEqual(counts.data["officeInbox"], 2)

    def test_office_addressed_branch_invisible_to_staff(self):
        item = self._parallel_item_for_office()

        self.client.force_authenticate(user=self.staff)
        response = self.client.get(reverse("api_v1:correspondence-office-inbox"))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertNotIn(item.reference_number, self._refs(response))

        counts = self.client.get(reverse("api_v1:correspondence-sidebar-counts"), {"refresh": "1"})
        self.assertEqual(counts.data["officeInbox"], 0)

    def test_closed_office_branch_leaves_office_inbox(self):
        item = self._parallel_item_for_office()
        item.minutes.filter(is_parallel_branch=True).update(branch_completed_at="2026-11-25T18:00:00Z")

        self.client.force_authenticate(user=self.principal)
        response = self.client.get(reverse("api_v1:correspondence-office-inbox"))
        self.assertNotIn(item.reference_number, self._refs(response))

        # Closed branch: only self.item remains in the tray.
        counts = self.client.get(reverse("api_v1:correspondence-sidebar-counts"), {"refresh": "1"})
        self.assertEqual(counts.data["officeInbox"], 1)

    def test_answered_branch_leaves_office_inbox_before_the_round_merges(self):
        item = self._parallel_item_for_office()
        self.assertEqual(item.workflow_state, "parallel")
        self._respond_to_branch(item)

        self.client.force_authenticate(user=self.principal)
        response = self.client.get(reverse("api_v1:correspondence-office-inbox"))
        self.assertNotIn(item.reference_number, self._refs(response))
        # The round is still open for the sibling branch.
        item.refresh_from_db()
        self.assertEqual(item.workflow_state, "parallel")

        counts = self.client.get(reverse("api_v1:correspondence-sidebar-counts"), {"refresh": "1"})
        self.assertEqual(counts.data["officeInbox"], 1)

    def test_response_that_does_not_satisfy_the_outcome_stays_in_office_inbox(self):
        item = self._parallel_item_for_office(assignment_outcome="treat")
        # A plain minute does not satisfy a Treat assignment.
        self._respond_to_branch(item)

        self.client.force_authenticate(user=self.principal)
        response = self.client.get(reverse("api_v1:correspondence-office-inbox"))
        self.assertIn(item.reference_number, self._refs(response))

    def test_onward_response_does_not_satisfy_a_respond_assignment(self):
        item = self._parallel_item_for_office(assignment_outcome="respond")
        third_office = Office.objects.create(name="Legal", code="LEG-Q")
        self._respond_to_branch(item, to_office=third_office)

        self.client.force_authenticate(user=self.principal)
        response = self.client.get(reverse("api_v1:correspondence-office-inbox"))
        self.assertIn(item.reference_number, self._refs(response))

    def test_completed_parallel_item_leaves_office_inbox(self):
        item = self._parallel_item_for_office()
        item.status = Correspondence.Status.COMPLETED
        item.save(update_fields=["status"])

        self.client.force_authenticate(user=self.principal)
        response = self.client.get(reverse("api_v1:correspondence-office-inbox"))
        self.assertNotIn(item.reference_number, self._refs(response))

    def test_staff_sidebar_office_counts_zero(self):
        self.client.force_authenticate(user=self.staff)
        url = reverse("api_v1:correspondence-sidebar-counts")
        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["officeInbox"], 0)
        self.assertNotIn("officeSent", response.data)
