"""Authenticated media serving for allowlisted non-document paths (signatures, seals)."""

from __future__ import annotations

import mimetypes
import os

from django.conf import settings
from django.db.models import Q
from django.http import FileResponse, Http404
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

# Document binaries must use DMS / correspondence attachment endpoints — not this path.
ALLOWED_MEDIA_PREFIXES = (
    "signatures/",
    "seals/",
    "signature_templates/",
    "user_signatures/",
    "accounts/",
)


def user_may_read_protected_media(user, normalized_path: str) -> bool:
    """Return True when ``user`` may download this allowlisted media path."""
    if not user or not getattr(user, "is_authenticated", False):
        return False
    if getattr(user, "is_superuser", False):
        return True

    if normalized_path.startswith("accounts/profiles/"):
        # Internal directory photos are shown to signed-in colleagues.
        return True

    if normalized_path.startswith("accounts/"):
        parts = normalized_path.split("/")
        return len(parts) >= 2 and parts[1] == str(user.id)

    if normalized_path.startswith(("signatures/", "user_signatures/", "signature_templates/")):
        owner_prefix = f"signatures/private/{user.id}_"
        if normalized_path.startswith(owner_prefix):
            return True
        from accounts.models import ExecutiveSignature

        return ExecutiveSignature.objects.filter(
            user=user, signature_image=normalized_path
        ).exists()

    if normalized_path.startswith("seals/"):
        from accounts.models import DocumentSeal
        from correspondence.access import user_can_read_correspondence
        from dms.visibility import documents_visible_to
        from dms.models import Document

        seal = (
            DocumentSeal.objects.filter(
                Q(seal_image=normalized_path) | Q(signature_image_snapshot=normalized_path)
            )
            .select_related("correspondence", "document")
            .first()
        )
        if seal is None:
            return False
        if seal.sealed_by_id == user.id:
            return True
        # Signature snapshots stay on the dedicated seal signature endpoint.
        snapshot_name = getattr(seal.signature_image_snapshot, "name", "") or ""
        if snapshot_name == normalized_path:
            return False
        if seal.correspondence_id and user_can_read_correspondence(user, seal.correspondence):
            return True
        if seal.document_id:
            return documents_visible_to(
                Document.objects.filter(pk=seal.document_id), user
            ).exists()
        return False

    return False


class ProtectedMediaView(APIView):
    """
    Serve allowlisted media files to authenticated users who may read them.

    DMS versions, correspondence attachments, and completion packages are excluded
    so they cannot be fetched via raw path guessing.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request, path: str):
        normalized = (path or "").lstrip("/").replace("\\", "/")
        if ".." in normalized.split("/"):
            raise Http404()
        if not any(normalized.startswith(prefix) for prefix in ALLOWED_MEDIA_PREFIXES):
            raise Http404()
        if not user_may_read_protected_media(request.user, normalized):
            raise Http404()

        root = os.path.realpath(str(settings.MEDIA_ROOT))
        full_path = os.path.realpath(os.path.join(root, normalized))
        if not full_path.startswith(root + os.sep) and full_path != root:
            raise Http404()
        if not os.path.isfile(full_path):
            raise Http404()

        content_type, _ = mimetypes.guess_type(full_path)
        return FileResponse(
            open(full_path, "rb"),
            as_attachment=False,
            filename=os.path.basename(full_path),
            content_type=content_type or "application/octet-stream",
        )
