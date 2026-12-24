"""Access for correspondence addressed to an office seat or a unit (CC).

A record routed to an office, or distributed to an office/division, belongs to
that office's seat holders (principal, acting, secretariat). They must be able
to open it, see it in My Inbox, and count it in the sidebar — while staff
members, who cannot act for the office, must not.
"""

import uuid

from django.test import TestCase
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from accounts.models import User
from correspondence.models import Correspondence, CorrespondenceDistribution, Minute
from organization.models import Directorate, Division, Office, OfficeMembership, Role

DETAIL = "api_v1:correspondence-detail"
MY_INBOX = "api_v1:correspondence-my-inbox"
OFFICE_INBOX = "api_v1:correspondence-office-inbox"
SIDEBAR = "api_v1:correspondence-sidebar-counts"
MINUTES = "api_v1:minute-list"
PARALLEL_ROUTE = "api_v1:minute-parallel-route"


class SeatAddressedAccessTests(TestCase):
    def setUp(self):
        self.client = APIClient()

        self.md = User.objects.create_superuser(
            username="seat_md", password="x", grade_level="MDCS"
        )
        self.client.force_authenticate(user=self.md)

        self.owner_office = Office.objects.create(name="MD Office", code="MD-OWN")
        OfficeMembership.objects.create(
            user=self.md,
            office=self.owner_office,
            is_active=True,
            assignment_role=OfficeMembership.AssignmentRole.PRINCIPAL,
            is_primary=True,
        )

        # Staff hold the same correspondence permissions; the office seat, not
        # the role, is what makes a record theirs.
        self.role = Role.objects.create(
            name="SeatAccessTest",
            permissions={
                "can_minute_correspondence": True,
                "can_treat_correspondence": True,
            },
        )

        self.office_a = Office.objects.create(name="Audit Division", code="AUD-DIV")
        self.principal_a = User.objects.create_user(
            username="seat_principal_a", password="x", system_role=self.role
        )
        OfficeMembership.objects.create(
            user=self.principal_a,
            office=self.office_a,
            is_active=True,
            assignment_role=OfficeMembership.AssignmentRole.PRINCIPAL,
            is_primary=True,
        )
        self.secretariat_a = User.objects.create_user(
            username="seat_secretariat_a", password="x", system_role=self.role
        )
        OfficeMembership.objects.create(
            user=self.secretariat_a,
            office=self.office_a,
            is_active=True,
            assignment_role=OfficeMembership.AssignmentRole.SECRETARIAT,
        )
        self.staff_a = User.objects.create_user(
            username="seat_staff_a", password="x", system_role=self.role
        )
        OfficeMembership.objects.create(
            user=self.staff_a,
            office=self.office_a,
            is_active=True,
            assignment_role=OfficeMembership.AssignmentRole.STAFF,
        )

        self.office_b = Office.objects.create(name="Finance Division", code="FIN-DIV")
        self.principal_b = User.objects.create_user(
            username="seat_principal_b", password="x", system_role=self.role
        )
        OfficeMembership.objects.create(
            user=self.principal_b,
            office=self.office_b,
            is_active=True,
            assignment_role=OfficeMembership.AssignmentRole.PRINCIPAL,
            is_primary=True,
        )

        self.correspondence = Correspondence.objects.create(
            reference_number=f"NPA/SEAT/{uuid.uuid4().hex[:8].upper()}",
            subject="Seat addressed access",
            sender_name="Sender",
            created_by=self.md,
            owning_office=self.owner_office,
            current_office=self.owner_office,
            status=Correspondence.Status.IN_PROGRESS,
            priority=Correspondence.Priority.MEDIUM,
        )

    def _parallel_route(self, offices):
        # Separate assignments need at least two recipients; office B is the
        # sibling branch that must stay hidden from office A's seat holders.
        recipients = [
            {"office_id": str(office.id), "purpose": "action", "minute_text": f"Branch {office.code}."}
            for office in offices
        ]
        response = self.client.post(
            reverse(PARALLEL_ROUTE),
            {
                "correspondence_id": str(self.correspondence.id),
                "merge_strategy": "all",
                "recipients": recipients,
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.content)
        return response

    def _detail_status(self, user):
        self.client.force_authenticate(user=user)
        response = self.client.get(reverse(DETAIL, args=[self.correspondence.id]))
        return response.status_code

    def _inbox_refs(self, user):
        self.client.force_authenticate(user=user)
        response = self.client.get(reverse(MY_INBOX))
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.content)
        return {item["reference_number"] for item in response.data.get("results", [])}

    def _sidebar_my_inbox(self, user):
        self.client.force_authenticate(user=user)
        response = self.client.get(reverse(SIDEBAR), {"refresh": "1"})
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.content)
        return response.data["myInbox"]

    def _office_inbox_refs(self, user):
        self.client.force_authenticate(user=user)
        response = self.client.get(reverse(OFFICE_INBOX))
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.content)
        return {item["reference_number"] for item in response.data.get("results", [])}

    def test_staff_membership_does_not_open_the_office_tray(self):
        self.correspondence.owning_office = self.office_a
        self.correspondence.current_office = self.office_a
        self.correspondence.save(update_fields=["owning_office", "current_office"])

        self.assertEqual(self._detail_status(self.principal_a), status.HTTP_200_OK)
        self.assertEqual(self._detail_status(self.secretariat_a), status.HTTP_200_OK)
        self.assertEqual(self._detail_status(self.staff_a), status.HTTP_404_NOT_FOUND)

    def test_office_branch_opens_for_seat_holders_but_not_staff(self):
        self._parallel_route([self.office_a, self.office_b])

        self.assertEqual(self._detail_status(self.principal_a), status.HTTP_200_OK)
        self.assertEqual(self._detail_status(self.secretariat_a), status.HTTP_200_OK)
        self.assertEqual(self._detail_status(self.staff_a), status.HTTP_404_NOT_FOUND)

    def test_sibling_parallel_branch_minutes_stay_hidden_from_branch_recipient(self):
        self._parallel_route([self.office_a, self.office_b])
        branch_a = Minute.objects.get(
            correspondence=self.correspondence, to_office=self.office_a, is_parallel_branch=True
        )
        branch_b = Minute.objects.get(
            correspondence=self.correspondence, to_office=self.office_b, is_parallel_branch=True
        )

        self.client.force_authenticate(user=self.principal_a)
        response = self.client.get(reverse(MINUTES), {"correspondence": str(self.correspondence.id)})
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.content)
        ids = {minute["id"] for minute in response.data.get("results", [])}

        self.assertIn(str(branch_a.id), ids)
        self.assertNotIn(str(branch_b.id), ids)

    def test_office_branch_is_in_office_inbox_but_not_personal_inbox(self):
        self._parallel_route([self.office_a, self.office_b])

        self.assertIn(
            self.correspondence.reference_number,
            self._office_inbox_refs(self.principal_a),
        )
        self.assertNotIn(self.correspondence.reference_number, self._inbox_refs(self.principal_a))
        self.assertEqual(self._sidebar_my_inbox(self.principal_a), 0)
        # Listed for the office, but still openable by its seat holders.
        self.assertEqual(self._detail_status(self.principal_a), status.HTTP_200_OK)

        self.assertNotIn(self.correspondence.reference_number, self._inbox_refs(self.staff_a))
        self.assertEqual(self._sidebar_my_inbox(self.staff_a), 0)

    def test_personal_assignment_keeps_record_in_my_inbox(self):
        self._parallel_route([self.office_a, self.office_b])
        CorrespondenceDistribution.objects.create(
            correspondence=self.correspondence,
            recipient_type=CorrespondenceDistribution.RecipientType.USER,
            user=self.principal_a,
            purpose=CorrespondenceDistribution.Purpose.INFORMATION,
            added_by=self.md,
        )

        self.assertIn(self.correspondence.reference_number, self._inbox_refs(self.principal_a))
        self.assertEqual(self._sidebar_my_inbox(self.principal_a), 1)

    def test_office_distribution_opens_for_seat_holders_but_not_staff(self):
        CorrespondenceDistribution.objects.create(
            correspondence=self.correspondence,
            recipient_type=CorrespondenceDistribution.RecipientType.OFFICE,
            office=self.office_a,
            purpose=CorrespondenceDistribution.Purpose.INFORMATION,
            added_by=self.md,
        )

        self.assertEqual(self._detail_status(self.principal_a), status.HTTP_200_OK)
        self.assertEqual(self._detail_status(self.staff_a), status.HTTP_404_NOT_FOUND)
        self.assertIn(self.correspondence.reference_number, self._inbox_refs(self.principal_a))

    def test_division_distribution_opens_for_that_divisions_general_manager(self):
        directorate = Directorate.objects.create(name="Operations", code="OPS")
        division = Division.objects.create(
            directorate=directorate, name="Special Duties", code="SD"
        )
        other_division = Division.objects.create(
            directorate=directorate, name="Finance", code="FIN"
        )
        gm = User.objects.create_user(
            username="seat_gm",
            password="x",
            grade_level="MSS1",
            division_id=division.id,
            system_role=self.role,
        )
        other_gm = User.objects.create_user(
            username="seat_other_gm",
            password="x",
            grade_level="MSS1",
            division_id=other_division.id,
            system_role=self.role,
        )
        CorrespondenceDistribution.objects.create(
            correspondence=self.correspondence,
            recipient_type=CorrespondenceDistribution.RecipientType.DIVISION,
            division=division,
            purpose=CorrespondenceDistribution.Purpose.INFORMATION,
            added_by=self.md,
        )

        self.assertEqual(self._detail_status(gm), status.HTTP_200_OK)
        self.assertEqual(self._detail_status(other_gm), status.HTTP_404_NOT_FOUND)

    def _branches(self, user):
        self.client.force_authenticate(user=user)
        response = self.client.get(
            reverse("api_v1:correspondence-parallel_branches", args=[self.correspondence.id])
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.content)
        return response.data

    def test_supervisor_sees_every_branch_but_recipient_sees_only_theirs(self):
        self._parallel_route([self.office_a, self.office_b])
        owner_seat = User.objects.create_user(
            username="seat_owner_secretariat", password="x", system_role=self.role
        )
        OfficeMembership.objects.create(
            user=owner_seat,
            office=self.owner_office,
            is_active=True,
            assignment_role=OfficeMembership.AssignmentRole.SECRETARIAT,
        )

        for supervisor in (self.md, owner_seat):
            branches = self._branches(supervisor)
            self.assertEqual(len(branches), 2)
            self.assertTrue(all(branch["can_manage"] for branch in branches))

        mine = self._branches(self.principal_a)
        self.assertEqual([branch["target_id"] for branch in mine], [self.office_a.id])
        self.assertFalse(mine[0]["can_manage"])

    def test_cc_viewer_without_a_branch_sees_no_assignments(self):
        self._parallel_route([self.office_a, self.office_b])
        cc_office = Office.objects.create(name="Registry", code="REG-CC")
        cc_seat = User.objects.create_user(
            username="seat_cc_principal", password="x", system_role=self.role
        )
        OfficeMembership.objects.create(
            user=cc_seat,
            office=cc_office,
            is_active=True,
            assignment_role=OfficeMembership.AssignmentRole.PRINCIPAL,
        )
        CorrespondenceDistribution.objects.create(
            correspondence=self.correspondence,
            recipient_type=CorrespondenceDistribution.RecipientType.OFFICE,
            office=cc_office,
            purpose=CorrespondenceDistribution.Purpose.INFORMATION,
            added_by=self.md,
        )

        self.assertEqual(self._branches(cc_seat), [])

    def test_branch_recipient_detail_offers_only_their_open_branch(self):
        self._parallel_route([self.office_a, self.office_b])

        self.client.force_authenticate(user=self.principal_a)
        detail = self.client.get(reverse(DETAIL, args=[self.correspondence.id]))
        self.assertEqual(detail.status_code, status.HTTP_200_OK, detail.content)
        self.assertEqual(len(detail.data["parallel_branches"]), 1)
        self.assertEqual(detail.data["my_parallel_branch"]["target_id"], self.office_a.id)
        self.assertFalse(detail.data["my_parallel_branch"]["can_manage"])

        self.client.force_authenticate(user=self.md)
        supervisor_detail = self.client.get(reverse(DETAIL, args=[self.correspondence.id]))
        self.assertEqual(len(supervisor_detail.data["parallel_branches"]), 2)
        self.assertIsNone(supervisor_detail.data["my_parallel_branch"])

    def test_branch_recipient_can_record_the_response_their_branch_expects(self):
        self._parallel_route([self.office_a, self.office_b])

        self.client.force_authenticate(user=self.principal_a)
        response = self.client.post(
            reverse("api_v1:minute-list"),
            {
                "correspondence": str(self.correspondence.id),
                "action_type": "minute",
                "minute_text": "Reviewed; assessment attached.",
                "user_id": str(self.principal_a.id),
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.content)

        branches = self._branches(self.principal_a)
        self.assertEqual(branches[0]["status"], "completed")
        detail = self.client.get(reverse(DETAIL, args=[self.correspondence.id]))
        self.assertIsNone(detail.data["my_parallel_branch"])

    def test_branch_recipient_cannot_remind_or_force_complete(self):
        self._parallel_route([self.office_a, self.office_b])
        branch_a = Minute.objects.get(
            correspondence=self.correspondence, to_office=self.office_a, is_parallel_branch=True
        )

        self.client.force_authenticate(user=self.principal_a)
        remind = self.client.post(
            reverse("api_v1:correspondence-remind_branch", args=[self.correspondence.id]),
            {"minute_id": str(branch_a.id)},
            format="json",
        )
        force = self.client.post(
            reverse("api_v1:correspondence-force_complete_branch", args=[self.correspondence.id]),
            {"minute_id": str(branch_a.id)},
            format="json",
        )

        self.assertEqual(remind.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(force.status_code, status.HTTP_403_FORBIDDEN)

    def test_parallel_route_notifies_only_office_seat_holders(self):
        from notifications.models import Notification

        self._parallel_route([self.office_a, self.office_b])

        recipients = set(
            Notification.objects.filter(
                related_object_id=str(self.correspondence.id)
            ).values_list("recipient_id", flat=True)
        )
        self.assertIn(self.principal_a.id, recipients)
        self.assertIn(self.secretariat_a.id, recipients)
        self.assertNotIn(self.staff_a.id, recipients)
