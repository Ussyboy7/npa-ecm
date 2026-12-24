"""Child correspondence APIs stay inside the records the caller can open."""

import uuid
from datetime import date

from django.test import TestCase
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from accounts.models import User
from correspondence.models import (
    Correspondence,
    CorrespondenceAccessLog,
    CorrespondenceAttachment,
    CorrespondenceDistribution,
    DispatchRecord,
    Minute,
)
from organization.models import Role


LIST = "api_v1:correspondence-list"
DETAIL = "api_v1:correspondence-detail"
ATTACHMENTS = "api_v1:correspondence-attachment-list"
ATTACHMENT_DETAIL = "api_v1:correspondence-attachment-detail"
ATTACHMENT_DOWNLOAD = "api_v1:correspondence-attachment-download"
MINUTES = "api_v1:minute-list"
MINUTE_DETAIL = "api_v1:minute-detail"
DISTRIBUTION = "api_v1:correspondence-distribution-list"
DISPATCH = "api_v1:dispatch-record-list"
ACCESS_LOGS = "api_v1:correspondence-access-log-list"


class CorrespondenceChildApiScopeTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.owner_role = Role.objects.create(
            name="ChildScopeOwner",
            permissions={"can_view_all_correspondence": True, "can_distribute": True},
        )
        self.staff_role = Role.objects.create(
            name="ChildScopeStaff",
            permissions={"can_distribute": True},
        )
        self.owner = User.objects.create_user(
            username="child_scope_owner",
            password="x",
            system_role=self.owner_role,
        )
        self.outsider = User.objects.create_user(
            username="child_scope_outsider",
            password="x",
            system_role=self.staff_role,
        )
        self.correspondence = Correspondence.objects.create(
            reference_number=f"NPA/CHILD/{uuid.uuid4().hex[:8].upper()}",
            subject="Private registry item",
            sender_name="Sender",
            created_by=self.owner,
            status=Correspondence.Status.IN_PROGRESS,
            priority=Correspondence.Priority.MEDIUM,
        )
        self.attachment = CorrespondenceAttachment.objects.create(
            correspondence=self.correspondence,
            file_name="note.pdf",
            file_type="application/pdf",
            file_size=12,
            file_url="/media/correspondence_attachments/note.pdf",
        )
        self.minute = Minute.objects.create(
            correspondence=self.correspondence,
            user=self.owner,
            minute_text="For filing.",
        )
        self.distribution = CorrespondenceDistribution.objects.create(
            correspondence=self.correspondence,
            recipient_type=CorrespondenceDistribution.RecipientType.USER,
            user=self.owner,
            purpose=CorrespondenceDistribution.Purpose.INFORMATION,
            added_by=self.owner,
        )
        self.dispatch = DispatchRecord.objects.create(
            correspondence=self.correspondence,
            dispatch_mode=DispatchRecord.DispatchMode.INTERNAL,
            dispatched_date=date.today(),
            dispatched_by=self.owner,
        )
        self.access_log = CorrespondenceAccessLog.objects.create(
            correspondence=self.correspondence,
            user=self.owner,
            action=CorrespondenceAccessLog.AccessAction.VIEW,
        )

    def _ids(self, response):
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.content)
        rows = response.data.get("results", response.data)
        return {str(item["id"]) for item in rows}

    def test_owner_can_list_child_records(self):
        self.client.force_authenticate(user=self.owner)
        self.assertIn(str(self.attachment.id), self._ids(self.client.get(reverse(ATTACHMENTS))))
        self.assertIn(str(self.minute.id), self._ids(self.client.get(reverse(MINUTES))))
        self.assertIn(str(self.distribution.id), self._ids(self.client.get(reverse(DISTRIBUTION))))
        self.assertIn(str(self.dispatch.id), self._ids(self.client.get(reverse(DISPATCH))))
        self.assertIn(str(self.access_log.id), self._ids(self.client.get(reverse(ACCESS_LOGS))))

    def test_outsider_cannot_list_or_open_child_records(self):
        self.client.force_authenticate(user=self.outsider)
        self.assertNotIn(str(self.attachment.id), self._ids(self.client.get(reverse(ATTACHMENTS))))
        self.assertNotIn(str(self.minute.id), self._ids(self.client.get(reverse(MINUTES))))
        self.assertNotIn(
            str(self.distribution.id), self._ids(self.client.get(reverse(DISTRIBUTION)))
        )
        self.assertNotIn(str(self.dispatch.id), self._ids(self.client.get(reverse(DISPATCH))))
        self.assertNotIn(str(self.access_log.id), self._ids(self.client.get(reverse(ACCESS_LOGS))))

        self.assertEqual(
            self.client.get(reverse(ATTACHMENT_DETAIL, args=[self.attachment.id])).status_code,
            status.HTTP_404_NOT_FOUND,
        )
        self.assertEqual(
            self.client.get(reverse(ATTACHMENT_DOWNLOAD, args=[self.attachment.id])).status_code,
            status.HTTP_404_NOT_FOUND,
        )
        self.assertEqual(
            self.client.get(reverse(MINUTE_DETAIL, args=[self.minute.id])).status_code,
            status.HTTP_404_NOT_FOUND,
        )
        self.assertEqual(
            self.client.get(reverse(DETAIL, args=[self.correspondence.id])).status_code,
            status.HTTP_404_NOT_FOUND,
        )

    def test_deleted_list_flags_keep_the_same_visibility_boundary(self):
        self.correspondence.delete()
        self.client.force_authenticate(user=self.outsider)

        only_deleted = self.client.get(reverse(LIST), {"only_deleted": "true"})
        include_deleted = self.client.get(reverse(LIST), {"include_deleted": "true"})
        self.assertEqual(only_deleted.status_code, status.HTTP_200_OK, only_deleted.content)
        self.assertEqual(include_deleted.status_code, status.HTTP_200_OK, include_deleted.content)
        deleted_ids = {str(item["id"]) for item in only_deleted.data.get("results", [])}
        included_ids = {str(item["id"]) for item in include_deleted.data.get("results", [])}
        self.assertNotIn(str(self.correspondence.id), deleted_ids)
        self.assertNotIn(str(self.correspondence.id), included_ids)

        self.client.force_authenticate(user=self.owner)
        owner_deleted = self.client.get(reverse(LIST), {"only_deleted": "true"})
        self.assertEqual(owner_deleted.status_code, status.HTTP_200_OK, owner_deleted.content)
        owner_ids = {str(item["id"]) for item in owner_deleted.data.get("results", [])}
        self.assertIn(str(self.correspondence.id), owner_ids)

    def test_outsider_cannot_attach_or_log_access_by_uuid(self):
        self.client.force_authenticate(user=self.outsider)
        access = self.client.post(
            reverse(ACCESS_LOGS),
            {
                "correspondence": str(self.correspondence.id),
                "action": CorrespondenceAccessLog.AccessAction.VIEW,
            },
            format="json",
        )
        distribution = self.client.post(
            reverse(DISTRIBUTION),
            {
                "correspondence": str(self.correspondence.id),
                "recipient_type": CorrespondenceDistribution.RecipientType.USER,
                "user": str(self.outsider.id),
                "purpose": CorrespondenceDistribution.Purpose.INFORMATION,
            },
            format="json",
        )
        self.assertEqual(access.status_code, status.HTTP_400_BAD_REQUEST, access.content)
        self.assertIn(
            distribution.status_code,
            (status.HTTP_400_BAD_REQUEST, status.HTTP_403_FORBIDDEN),
            distribution.content,
        )
        self.assertFalse(
            CorrespondenceDistribution.objects.filter(
                correspondence=self.correspondence, user=self.outsider
            ).exists()
        )
