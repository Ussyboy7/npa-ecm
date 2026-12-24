"""Read access helpers shared by correspondence child APIs."""

from __future__ import annotations

from django.db.models import Q

from organization.org_scope import filter_correspondence_for_user


def visible_correspondence_q(user, field: str = "correspondence_id") -> Q:
    """Q matching rows whose correspondence the user may open."""
    from correspondence.archive_policy import filter_archived_records
    from correspondence.models import Correspondence

    live_ids = filter_correspondence_for_user(
        Correspondence.all_objects.filter(is_deleted=False),
        user,
    ).values("id")
    archived_ids = filter_archived_records(Correspondence.objects.all(), user).values("id")
    return Q(**{f"{field}__in": live_ids}) | Q(**{f"{field}__in": archived_ids})


def user_can_read_correspondence(user, correspondence) -> bool:
    """Whether ``user`` may open this correspondence record."""
    if correspondence is None or not user or not getattr(user, "is_authenticated", False):
        return False
    from correspondence.archive_policy import archive_record_visible_to
    from correspondence.models import Correspondence
    from organization.org_scope import filter_correspondence_for_user as _filter

    if getattr(correspondence, "is_deleted", False):
        return False
    if _filter(Correspondence.objects.filter(pk=correspondence.pk), user).exists():
        return True
    return archive_record_visible_to(user, correspondence.pk)


def require_readable_correspondence(user, correspondence) -> None:
    """Hide unreadable correspondence behind the same not-found response as detail."""
    from rest_framework.exceptions import ValidationError

    if not user_can_read_correspondence(user, correspondence):
        raise ValidationError({"correspondence": "Correspondence not found"})
