"""Tests for the office seat holder policy."""

from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase

from organization import seat_holder_policy
from organization.models import Office, OfficeMembership

User = get_user_model()


class SettledSeatHolderTests(TestCase):
    def setUp(self):
        self.office = Office.objects.create(name="Policy Office", code="POL-OFFICE")
        self.holder = User.objects.create_user(
            username="holder", password="test-password"
        )
        self.surplus = User.objects.create_user(
            username="surplus", password="test-password"
        )
        OfficeMembership.objects.create(
            office=self.office,
            user=self.holder,
            assignment_role="principal",
            is_primary=True,
        )
        OfficeMembership.objects.create(
            office=self.office, user=self.surplus, assignment_role="principal"
        )
        self.mapping = {"POL-OFFICE": "holder"}

    def apply(self, mapping=None):
        with patch.dict(
            seat_holder_policy.SETTLED_SEAT_HOLDERS, mapping or self.mapping, clear=True
        ):
            return seat_holder_policy.apply_settled_seat_holders(apply=True)

    def role_of(self, user):
        return OfficeMembership.objects.get(office=self.office, user=user)

    def test_demotes_surplus_principals_and_keeps_the_holder(self):
        result = self.apply()

        self.assertEqual(result["demoted"], 1)
        self.assertEqual(result["deactivated"], 0)
        self.assertEqual(self.role_of(self.holder).assignment_role, "principal")
        self.assertTrue(self.role_of(self.holder).is_active)
        self.assertEqual(self.role_of(self.surplus).assignment_role, "staff")
        self.assertTrue(self.role_of(self.surplus).is_active)

    def test_deactivates_a_surplus_principal_that_already_has_a_staff_row(self):
        staff_row = OfficeMembership.objects.create(
            office=self.office, user=self.surplus, assignment_role="staff"
        )

        result = self.apply()

        self.assertEqual(result["demoted"], 0)
        self.assertEqual(result["deactivated"], 1)
        staff_row.refresh_from_db()
        self.assertTrue(staff_row.is_active)
        self.assertEqual(staff_row.assignment_role, "staff")
        principal_row = OfficeMembership.objects.get(
            office=self.office, user=self.surplus, assignment_role="principal"
        )
        self.assertFalse(principal_row.is_active)

    def test_skips_offices_whose_holder_is_missing(self):
        inactive_office = Office.objects.create(
            name="Inactive Holder Office", code="POL-INACTIVE"
        )
        inactive_user = User.objects.create_user(
            username="inactive-holder", password="test-password", is_active=False
        )
        OfficeMembership.objects.create(
            office=inactive_office, user=inactive_user, assignment_role="principal"
        )

        result = self.apply(
            {
                "NO-SUCH-OFFICE": "holder",
                "POL-OFFICE": "no-such-user",
                "POL-INACTIVE": "inactive-holder",
            }
        )

        self.assertEqual(result["offices"], 0)
        self.assertEqual(result["demoted"], 0)
        self.assertEqual(
            {entry["reason"] for entry in result["skipped"]},
            {"office missing", "user missing", "user inactive"},
        )
        self.assertEqual(
            OfficeMembership.objects.filter(assignment_role="principal").count(), 3
        )

    def test_second_apply_changes_nothing(self):
        first = self.apply()
        second = self.apply()

        self.assertEqual(first["demoted"], 1)
        self.assertEqual(second["demoted"], 0)
        self.assertEqual(second["deactivated"], 0)
        self.assertEqual(
            OfficeMembership.objects.filter(
                office=self.office, assignment_role="principal", is_active=True
            ).count(),
            1,
        )
