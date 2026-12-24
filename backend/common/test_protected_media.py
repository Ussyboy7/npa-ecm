"""Protected media is authenticated and authorized for the requested file."""

import os
import tempfile
import uuid

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from rest_framework import status
from rest_framework.test import APIClient

from accounts.models import DocumentSeal, User
from correspondence.models import Correspondence
from organization.models import Role


class ProtectedMediaAccessTests(TestCase):
    def setUp(self):
        self.media_root = tempfile.mkdtemp()
        self.override = override_settings(MEDIA_ROOT=self.media_root)
        self.override.enable()
        self.addCleanup(self.override.disable)

        self.owner_role = Role.objects.create(
            name="MediaOwner",
            permissions={"can_view_all_correspondence": True},
        )
        self.owner = User.objects.create_user(
            username="media_owner", password="x", system_role=self.owner_role
        )
        self.other = User.objects.create_user(username="media_other", password="x")
        self.client = APIClient()

        self.signature_rel = f"signatures/private/{self.owner.id}_abcd1234.png"
        self.profile_rel = f"accounts/profiles/{self.owner.id}/photo.jpg"
        self._write(self.signature_rel, b"signature-bytes")
        self._write(self.profile_rel, b"profile-bytes")

        self.correspondence = Correspondence.objects.create(
            reference_number=f"NPA/MEDIA/{uuid.uuid4().hex[:8].upper()}",
            subject="Sealed item",
            sender_name="Sender",
            created_by=self.owner,
            status=Correspondence.Status.IN_PROGRESS,
        )
        self.seal = DocumentSeal.objects.create(
            sealed_by=self.owner,
            correspondence=self.correspondence,
            serial_number=f"NPA-MEDIA-{uuid.uuid4().hex[:8].upper()}",
            seal_hash="media-access-test",
            office_name="NIGERIAN PORTS AUTHORITY",
            office_title="OFFICE OF THE MANAGING DIRECTOR",
            seal_image=SimpleUploadedFile("seal.png", b"seal-bytes", content_type="image/png"),
        )
        self.addCleanup(self.seal.seal_image.delete, save=False)

    def _write(self, relative, payload):
        path = os.path.join(self.media_root, relative)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as handle:
            handle.write(payload)

    def _get(self, user, relative):
        self.client.force_authenticate(user=user)
        return self.client.get(f"/api/v1/platform/protected-media/{relative}")

    def test_unauthenticated_request_is_rejected(self):
        response = self.client.get(
            f"/api/v1/platform/protected-media/{self.signature_rel}"
        )
        self.assertIn(
            response.status_code,
            (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN),
        )

    def test_owner_can_read_their_signature_and_others_cannot(self):
        owner = self._get(self.owner, self.signature_rel)
        other = self._get(self.other, self.signature_rel)
        self.assertEqual(owner.status_code, status.HTTP_200_OK)
        self.assertEqual(other.status_code, status.HTTP_404_NOT_FOUND)

    def test_directory_profile_photos_stay_readable_to_signed_in_colleagues(self):
        response = self._get(self.other, self.profile_rel)
        self.assertEqual(response.status_code, status.HTTP_200_OK)

    def test_seal_image_follows_correspondence_visibility(self):
        seal_path = self.seal.seal_image.name
        owner = self._get(self.owner, seal_path)
        other = self._get(self.other, seal_path)
        self.assertEqual(owner.status_code, status.HTTP_200_OK, getattr(owner, "content", b""))
        self.assertEqual(other.status_code, status.HTTP_404_NOT_FOUND)
