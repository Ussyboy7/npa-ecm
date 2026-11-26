"""Tests for office acting appointment seat succession."""

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.test import APIRequestFactory, force_authenticate

from correspondence.models import Correspondence
from correspondence.services import find_office_recipient
from organization.acting_services import (
    appoint_acting,
    end_acting,
    get_active_appointment_for_office,
    return_item_to_principal,
)
from organization.acting_views import ActingAppointmentViewSet
from organization.models import Office, OfficeMembership
from organization.serializers import OfficeMembershipSerializer
from organization.office_access import get_office_queue_office_ids

User = get_user_model()


class ActingAppointmentServiceTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(
            username="admin_acting",
            email="admin_acting@example.com",
            password="pass12345",
        )
        self.principal = User.objects.create_user(
            username="fatima",
            email="fatima@example.com",
            password="pass12345",
            first_name="Fatima",
            last_name="AGM",
        )
        self.acting = User.objects.create_user(
            username="ahmed",
            email="ahmed@example.com",
            password="pass12345",
            first_name="Ahmed",
            last_name="PM",
        )
        self.office = Office.objects.create(name="AGM HR", code="AGM-HR", is_active=True)
        OfficeMembership.objects.create(
            office=self.office,
            user=self.principal,
            assignment_role=OfficeMembership.AssignmentRole.PRINCIPAL,
            is_active=True,
            is_primary=True,
            can_approve=True,
        )
        OfficeMembership.objects.create(
            office=self.office,
            user=self.acting,
            assignment_role=OfficeMembership.AssignmentRole.STAFF,
            is_active=True,
            can_approve=True,
        )
        self.open_item = Correspondence.objects.create(
            reference_number="HR-ACT-001",
            subject="Open seat item",
            status=Correspondence.Status.IN_PROGRESS,
            priority=Correspondence.Priority.MEDIUM,
            current_office=self.office,
            owning_office=self.office,
            current_approver=self.principal,
            created_by=self.admin,
        )
        self.own_item = Correspondence.objects.create(
            reference_number="PM-OWN-001",
            subject="Ahmed own item",
            status=Correspondence.Status.IN_PROGRESS,
            priority=Correspondence.Priority.MEDIUM,
            current_office=self.office,
            current_approver=self.acting,
            created_by=self.admin,
        )

    def test_appoint_marks_seat_and_end_reclaims(self):
        appointment = appoint_acting(
            office=self.office,
            principal=self.principal,
            acting_user=self.acting,
            appointed_by=self.admin,
            reason="Leave",
        )
        self.open_item.refresh_from_db()
        self.own_item.refresh_from_db()

        self.assertTrue(appointment.is_active)
        # Office-only acting keeps the principal as the personal approver; the
        # acting user reaches the seat item through the office queue.
        self.assertEqual(self.open_item.current_approver_id, self.principal.id)
        self.assertEqual(self.open_item.acting_appointment_id, appointment.id)
        self.assertEqual(self.open_item.acting_original_approver_id, self.principal.id)
        self.assertEqual(self.own_item.current_approver_id, self.acting.id)
        self.assertIsNone(self.own_item.acting_appointment_id)

        active = get_active_appointment_for_office(self.office)
        self.assertEqual(active.id, appointment.id)

        recipient, is_acting = find_office_recipient(self.office, None)
        self.assertEqual(recipient.id, self.acting.id)
        self.assertTrue(is_acting)

        recipient, is_acting = find_office_recipient(self.office, self.principal)
        self.assertEqual(recipient.id, self.acting.id)
        self.assertTrue(is_acting)

        end_acting(appointment, ended_by=self.admin, reason="Returned")
        self.open_item.refresh_from_db()
        self.own_item.refresh_from_db()
        appointment.refresh_from_db()

        self.assertFalse(appointment.is_active)
        self.assertEqual(self.open_item.current_approver_id, self.principal.id)
        self.assertIsNone(self.open_item.acting_appointment_id)
        self.assertEqual(self.own_item.current_approver_id, self.acting.id)

    def test_cannot_create_second_active_appointment(self):
        appoint_acting(
            office=self.office,
            principal=self.principal,
            acting_user=self.acting,
            appointed_by=self.admin,
        )
        with self.assertRaises(ValidationError):
            appoint_acting(
                office=self.office,
                principal=self.principal,
                acting_user=self.acting,
                appointed_by=self.admin,
            )

    def test_appoint_api(self):
        factory = APIRequestFactory()
        view = ActingAppointmentViewSet.as_view({"post": "appoint"})
        request = factory.post(
            "/api/v1/organization/acting-appointments/appoint/",
            {
                "office": str(self.office.id),
                "principal": str(self.principal.id),
                "acting_user": str(self.acting.id),
                "reason": "Emergency",
            },
            format="json",
        )
        force_authenticate(request, user=self.admin)
        response = view(request)
        self.assertEqual(response.status_code, 201)
        self.open_item.refresh_from_db()
        self.assertEqual(self.open_item.current_approver_id, self.principal.id)
        self.assertIsNotNone(self.open_item.acting_appointment_id)


class VacantOfficeActingTests(TestCase):
    """Acting can be appointed for an office that has no seated principal."""

    def setUp(self):
        self.admin = User.objects.create_superuser(
            username="admin_vacancy",
            email="admin_vacancy@example.com",
            password="pass12345",
        )
        self.office = Office.objects.create(
            name="AGM SA&DM (vacant)", code="AGM-SADM-VAC", is_active=True
        )
        self.officer = User.objects.create_user(
            username="named.officer",
            email="named.officer@example.com",
            password="pass12345",
            first_name="Named",
            last_name="Officer",
        )
        OfficeMembership.objects.create(
            office=self.office,
            user=self.officer,
            assignment_role=OfficeMembership.AssignmentRole.STAFF,
            is_active=True,
        )
        self.peer_office = Office.objects.create(
            name="Peer AGM office", code="AGM-PEER-VAC", is_active=True
        )
        self.peer = User.objects.create_user(
            username="peer.principal",
            email="peer.principal@example.com",
            password="pass12345",
        )
        OfficeMembership.objects.create(
            office=self.peer_office,
            user=self.peer,
            assignment_role=OfficeMembership.AssignmentRole.PRINCIPAL,
            is_active=True,
            is_primary=True,
        )
        self.item = Correspondence.objects.create(
            reference_number="VAC-ACT-001",
            subject="Item sitting on a vacant seat",
            status=Correspondence.Status.IN_PROGRESS,
            priority=Correspondence.Priority.MEDIUM,
            current_office=self.office,
            owning_office=self.office,
            created_by=self.admin,
        )

    def test_appoint_acting_for_vacant_office_grants_only_the_named_officer(self):
        appointment = appoint_acting(
            office=self.office,
            acting_user=self.officer,
            appointed_by=self.admin,
            reason="Seat vacant pending confirmation",
        )

        self.assertIsNone(appointment.principal_id)
        self.item.refresh_from_db()
        self.assertEqual(self.item.acting_appointment_id, appointment.id)
        self.assertIsNone(self.item.acting_original_approver_id)

        self.assertIn(self.office.id, get_office_queue_office_ids(self.officer))
        self.assertNotIn(self.office.id, get_office_queue_office_ids(self.peer))

        recipient, is_acting = find_office_recipient(self.office, None)
        self.assertEqual(recipient.id, self.officer.id)
        self.assertTrue(is_acting)

        from correspondence.serializers import CorrespondenceSerializer

        payload = CorrespondenceSerializer(self.item).data
        self.assertEqual(payload["acting_user_id"], str(self.officer.id))
        self.assertEqual(payload["acting_principal_name"], "")

    def test_ending_vacant_appointment_releases_the_seat(self):
        appointment = appoint_acting(
            office=self.office,
            acting_user=self.officer,
            appointed_by=self.admin,
            reason="Seat vacant pending confirmation",
        )

        end_acting(appointment, ended_by=self.admin, reason="Successor confirmed")

        self.item.refresh_from_db()
        self.assertIsNone(self.item.acting_appointment_id)
        self.assertNotIn(self.office.id, get_office_queue_office_ids(self.officer))
        self.assertFalse(
            OfficeMembership.objects.filter(
                office=self.office,
                user=self.officer,
                assignment_role=OfficeMembership.AssignmentRole.ACTING,
                is_active=True,
            ).exists()
        )

    def test_vacant_appointment_is_refused_when_the_office_has_a_seated_principal(self):
        OfficeMembership.objects.create(
            office=self.office,
            user=self.peer,
            assignment_role=OfficeMembership.AssignmentRole.PRINCIPAL,
            is_active=True,
            is_primary=True,
        )

        with self.assertRaises(ValidationError) as raised:
            appoint_acting(
                office=self.office,
                acting_user=self.officer,
                appointed_by=self.admin,
            )

        self.assertIn("seated principal", str(raised.exception))

    def test_non_admin_cannot_appoint_for_a_vacant_office(self):
        with self.assertRaises(PermissionDenied) as raised:
            appoint_acting(
                office=self.office,
                acting_user=self.officer,
                appointed_by=self.officer,
            )

        self.assertIn("permission", str(raised.exception).lower())

    def test_returning_one_item_from_a_vacant_seat_releases_it_to_the_office(self):
        appoint_acting(
            office=self.office,
            acting_user=self.officer,
            appointed_by=self.admin,
            reason="Seat vacant",
        )
        self.item.refresh_from_db()

        result = return_item_to_principal(
            self.item, returned_by=self.officer, reason="Not for this seat"
        )

        self.item.refresh_from_db()
        self.assertIsNone(self.item.acting_appointment_id)
        self.assertIsNone(self.item.acting_original_approver_id)
        self.assertEqual(self.item.current_office_id, self.office.id)
        self.assertTrue(result["returned"])

    def test_peer_cannot_release_a_vacant_seat_item(self):
        appoint_acting(
            office=self.office,
            acting_user=self.officer,
            appointed_by=self.admin,
            reason="Seat vacant",
        )
        self.item.refresh_from_db()

        with self.assertRaises(PermissionDenied):
            return_item_to_principal(self.item, returned_by=self.peer)

    def test_office_membership_cannot_fill_a_seat_covered_by_vacancy_acting(self):
        appoint_acting(
            office=self.office,
            acting_user=self.officer,
            appointed_by=self.admin,
            reason="Seat vacant",
        )

        serializer = OfficeMembershipSerializer(
            data={
                "office": str(self.office.id),
                "user": str(self.peer.id),
                "assignment_role": OfficeMembership.AssignmentRole.PRINCIPAL,
                "is_active": True,
            }
        )

        self.assertFalse(serializer.is_valid())
        self.assertIn("acting appointment", str(serializer.errors))

    def test_appoint_api_accepts_a_vacant_office(self):
        factory = APIRequestFactory()
        view = ActingAppointmentViewSet.as_view({"post": "appoint"})
        request = factory.post(
            "/api/v1/organization/acting-appointments/appoint/",
            {
                "office": str(self.office.id),
                "acting_user": str(self.officer.id),
                "vacant": True,
                "reason": "Seat vacant",
            },
            format="json",
        )
        force_authenticate(request, user=self.admin)
        response = view(request)

        self.assertEqual(response.status_code, 201)
        self.assertIsNone(response.data["principal"])
        self.item.refresh_from_db()
        self.assertIsNotNone(self.item.acting_appointment_id)
