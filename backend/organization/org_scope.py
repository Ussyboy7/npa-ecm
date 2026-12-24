"""Org-boundary visibility for search and archives."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

from django.db.models import Q

from common.grade_utils import DEPARTMENT_GRADES, DIRECTORATE_GRADES, DIVISION_GRADES
from organization.models import OfficeMembership
from organization.permission_utils import user_has_permission

OrgScopeLevel = Literal["all", "directorate", "division", "department", "participation"]


@dataclass(frozen=True)
class UserOrgScope:
    """Resolved organisational search/archive boundary for a user."""

    level: OrgScopeLevel
    directorate_id: Any = None
    division_id: Any = None
    department_id: Any = None
    office_ids: tuple = ()


def user_can_view_all_correspondence(user) -> bool:
    if not user or not getattr(user, "is_authenticated", False):
        return False
    if getattr(user, "is_superuser", False):
        return True
    role_name = getattr(getattr(user, "system_role", None), "name", "") or ""
    if role_name.lower() == "super admin":
        return True
    return user_has_permission(user, "can_view_all_correspondence")


def resolve_user_org_scope(user) -> UserOrgScope:
    """Resolve org boundary from grade / permissions for search and archives.

    - Superuser / can_view_all_correspondence / MDCS → all
    - ED (directorate grades) → directorate
    - GM (division grades) → division
    - AGM (department grades) → department
    - Others → participation-only (caller applies touched/assigned/CC filters)
    """
    if not user or not getattr(user, "is_authenticated", False):
        return UserOrgScope(level="participation")

    if user_can_view_all_correspondence(user):
        return UserOrgScope(level="all")

    grade = (getattr(user, "grade_level", None) or "").upper()
    # Managing Director sees org-wide archives/search (same as can_view_all)
    if grade in {"MDCS", "MD"}:
        return UserOrgScope(level="all")

    directorate_id = getattr(user, "directorate_id", None)
    division_id = getattr(user, "division_id", None)
    department_id = getattr(user, "department_id", None)
    office_ids = tuple(
        OfficeMembership.objects.filter(user=user, is_active=True).values_list(
            "office_id", flat=True
        )
    )

    if grade in DIRECTORATE_GRADES and directorate_id:
        return UserOrgScope(
            level="directorate",
            directorate_id=directorate_id,
            division_id=division_id,
            department_id=department_id,
            office_ids=office_ids,
        )
    if grade in DIVISION_GRADES and division_id:
        return UserOrgScope(
            level="division",
            directorate_id=directorate_id,
            division_id=division_id,
            department_id=department_id,
            office_ids=office_ids,
        )
    if grade in DEPARTMENT_GRADES and department_id:
        return UserOrgScope(
            level="department",
            directorate_id=directorate_id,
            division_id=division_id,
            department_id=department_id,
            office_ids=office_ids,
        )

    return UserOrgScope(
        level="participation",
        directorate_id=directorate_id,
        division_id=division_id,
        department_id=department_id,
        office_ids=office_ids,
    )


def scoped_people_admin_boundary(user) -> UserOrgScope | None:
    """Return the unit a non-superuser people manager may administer.

    General Managers (division grades) are limited to their division; Assistant
    General Managers (department grades) to their department. Role
    administrators keep organisation-wide reach, and superusers are
    unrestricted.
    """
    if not user or not getattr(user, "is_authenticated", False):
        return None
    if getattr(user, "is_superuser", False):
        return None
    if user_has_permission(user, "can_manage_roles"):
        return None
    if not user_has_permission(user, "can_manage_users"):
        return None

    grade = (getattr(user, "grade_level", None) or "").upper()
    role_name = (getattr(getattr(user, "system_role", None), "name", "") or "").strip().lower()
    division_id = getattr(user, "division_id", None)
    department_id = getattr(user, "department_id", None)

    # Grade is the primary signal; the protected system-role name covers
    # accounts whose nominal-roll grade has not been populated yet.
    if grade in DIVISION_GRADES or role_name == "general manager":
        return UserOrgScope(
            level="division",
            directorate_id=getattr(user, "directorate_id", None),
            division_id=division_id,
            department_id=department_id,
        )
    if grade in DEPARTMENT_GRADES or role_name == "assistant general manager":
        return UserOrgScope(
            level="department",
            directorate_id=getattr(user, "directorate_id", None),
            division_id=division_id,
            department_id=department_id,
        )
    return None


def office_within_people_admin_boundary(boundary: UserOrgScope | None, office) -> bool:
    """Return True when an office sits inside the manager's unit."""
    if boundary is None:
        return True
    if boundary.level == "division" and boundary.division_id:
        if getattr(office, "division_id", None) == boundary.division_id:
            return True
        department = getattr(office, "department", None)
        return bool(department and department.division_id == boundary.division_id)
    if boundary.level == "department" and boundary.department_id:
        return getattr(office, "department_id", None) == boundary.department_id
    return False


def target_within_people_admin_boundary(boundary: UserOrgScope | None, target) -> bool:
    """Return True when ``target`` belongs to the manager's division or department."""
    if boundary is None:
        return True
    if boundary.level == "division" and boundary.division_id:
        if getattr(target, "division_id", None) == boundary.division_id:
            return True
        department = getattr(target, "department", None)
        return bool(department and department.division_id == boundary.division_id)
    if boundary.level == "department" and boundary.department_id:
        return getattr(target, "department_id", None) == boundary.department_id
    return False


def correspondence_org_boundary_q(scope: UserOrgScope) -> Q | None:
    """Return a Q for correspondence org boundary, or None for unrestricted (all).

    For participation level, returns empty Q() — caller must AND participation filters.
    """
    if scope.level == "all":
        return None
    if scope.level == "directorate" and scope.directorate_id:
        return (
            Q(division__directorate_id=scope.directorate_id)
            | Q(department__division__directorate_id=scope.directorate_id)
            | Q(owning_office__directorate_id=scope.directorate_id)
            | Q(current_office__directorate_id=scope.directorate_id)
        )
    if scope.level == "division" and scope.division_id:
        return (
            Q(division_id=scope.division_id)
            | Q(department__division_id=scope.division_id)
            | Q(owning_office__division_id=scope.division_id)
            | Q(current_office__division_id=scope.division_id)
        )
    if scope.level == "department" and scope.department_id:
        return (
            Q(department_id=scope.department_id)
            | Q(owning_office__department_id=scope.department_id)
            | Q(current_office__department_id=scope.department_id)
        )
    return Q()


def seat_memberships(user) -> list:
    """Active memberships where the user can act for the office, with the office.

    One query, so callers that need both the seat IDs and their unit metadata
    do not repeat the lookup.
    """
    from organization.office_access import OFFICE_QUEUE_ROLES

    if not user or not getattr(user, "is_authenticated", False):
        return []
    return list(
        OfficeMembership.objects.filter(
            user=user,
            is_active=True,
            assignment_role__in=OFFICE_QUEUE_ROLES,
        ).select_related("office")
    )


def seat_office_ids(user) -> tuple:
    """Office IDs where the user holds a seat that may act for the office."""
    return tuple(membership.office_id for membership in seat_memberships(user))


def correspondence_seat_addressed_q(
    user, memberships=None, *, include_office_branches: bool = True
) -> Q:
    """Correspondence addressed to the user's office seats or their CC'd unit.

    Routing to an office (a parallel branch, or a minute with no named person)
    and office/division/department/directorate distribution are addressed to
    seats, not to a person. They must open for the seat holders. Staff
    memberships deliberately do not qualify: a record addressed to an office
    belongs to whoever can act for it.

    ``include_office_branches=False`` is for personal listing only: a parallel
    branch is assigned to the office and lives in its Office Inbox, so it must
    not also seed each seat holder's My Inbox. Access still uses the default,
    which keeps the record openable by the seat.
    """
    from correspondence.models import CorrespondenceDistribution, Minute

    seats = seat_memberships(user) if memberships is None else memberships
    seat_ids = tuple(membership.office_id for membership in seats)

    addressed = Q(pk__in=[])
    if seat_ids:
        minute_filter = Q(to_office_id__in=seat_ids, is_recalled=False)
        if not include_office_branches:
            minute_filter &= ~Q(is_parallel_branch=True)
        addressed |= Q(
            id__in=Minute.objects.filter(minute_filter).values(
                "correspondence_id"
            )
        )
        addressed |= Q(
            id__in=CorrespondenceDistribution.objects.filter(
                office_id__in=seat_ids, is_active=True
            ).values("correspondence_id")
        )

    division_ids = {getattr(user, "division_id", None)}
    department_ids = {getattr(user, "department_id", None)}
    directorate_ids = {getattr(user, "directorate_id", None)}
    for membership in seats:
        office = membership.office
        division_ids.add(office.division_id)
        department_ids.add(office.department_id)
        directorate_ids.add(office.directorate_id)
    division_ids.discard(None)
    department_ids.discard(None)
    directorate_ids.discard(None)

    unit_filter = Q()
    if division_ids:
        unit_filter |= Q(division_id__in=division_ids)
    if department_ids:
        unit_filter |= Q(department_id__in=department_ids)
    if directorate_ids:
        unit_filter |= Q(directorate_id__in=directorate_ids)
    if unit_filter:
        addressed |= Q(
            id__in=CorrespondenceDistribution.objects.filter(
                unit_filter, is_active=True
            ).values("correspondence_id")
        )

    return addressed


def correspondence_participation_q(user, office_ids: tuple = ()) -> Q:
    """Return correspondence created, routed, authored, delegated, or shared with the user."""
    from correspondence.models import CorrespondenceDelegation, CorrespondenceDistribution, Minute

    participation = Q(created_by=user) | Q(current_approver=user)
    # Office-tray custody follows the seat (principal / acting / secretariat).
    # Staff membership alone does not open records sitting in that office.
    seat_ids = set(seat_office_ids(user))
    custody_ids = tuple(
        office_id for office_id in (office_ids or seat_ids) if office_id in seat_ids
    )
    if custody_ids:
        participation |= Q(owning_office_id__in=custody_ids) | Q(current_office_id__in=custody_ids)
    minute_ids = Minute.objects.filter(to_user=user).values_list("correspondence_id", flat=True)
    authored_minute_ids = Minute.objects.filter(user=user).values_list(
        "correspondence_id", flat=True
    )
    distribution_ids = CorrespondenceDistribution.objects.filter(
        user=user, is_active=True
    ).values_list("correspondence_id", flat=True)
    # A live delegation is the assistant's reason to open the record, including
    # when they sit outside its org unit and never received it directly. An
    # expired delegation grants nothing, and neither does an assignment that
    # withholds the view grant.
    delegated_ids = (
        CorrespondenceDelegation.objects.filter(assistant=user)
        .filter(CorrespondenceDelegation.granting_q("view"))
        .values_list("correspondence_id", flat=True)
    )
    participation |= (
        Q(id__in=minute_ids)
        | Q(id__in=authored_minute_ids)
        | Q(id__in=distribution_ids)
        | Q(id__in=delegated_ids)
    )
    participation |= correspondence_seat_addressed_q(user)
    return participation


def filter_correspondence_for_user(queryset, user):
    """Apply the same read boundary used by correspondence detail and lists.

    Does not itself drop soft-deleted rows; callers that hide deleted records
    must filter ``is_deleted`` first. Superusers and ``can_view_all_correspondence``
    stay unrestricted.
    """
    if not user or not getattr(user, "is_authenticated", False):
        return queryset.none()
    if getattr(user, "is_superuser", False) or user_has_permission(
        user, "can_view_all_correspondence"
    ):
        return queryset.distinct()

    scope = resolve_user_org_scope(user)
    boundary_q = correspondence_org_boundary_q(scope)
    participation_q = correspondence_participation_q(user, scope.office_ids)
    if boundary_q is None:
        return queryset.distinct()
    if scope.level == "participation":
        return queryset.filter(participation_q).distinct()
    return queryset.filter(boundary_q | participation_q).distinct()


def apply_correspondence_org_scope(queryset, user):
    """Filter correspondence queryset to the user's search/archive org boundary."""
    if not user or not getattr(user, "is_authenticated", False):
        return queryset.none()

    scope = resolve_user_org_scope(user)
    boundary_q = correspondence_org_boundary_q(scope)
    if boundary_q is None:
        return queryset.filter(is_deleted=False).distinct()
    if scope.level == "participation":
        return queryset.filter(
            correspondence_participation_q(user, scope.office_ids),
            is_deleted=False,
        ).distinct()
    return queryset.filter(boundary_q, is_deleted=False).distinct()


def case_org_boundary_q(scope: UserOrgScope) -> Q | None:
    """Org boundary for cases, or None for unrestricted."""
    if scope.level == "all":
        return None
    if scope.level == "directorate" and scope.directorate_id:
        from organization.models import Division

        division_ids = Division.objects.filter(directorate_id=scope.directorate_id).values_list(
            "id", flat=True
        )
        return Q(division_id__in=division_ids)
    if scope.level == "division" and scope.division_id:
        return Q(division_id=scope.division_id)
    if scope.level == "department" and scope.department_id:
        return Q(department_id=scope.department_id)
    return Q()


def apply_case_org_scope(queryset, user):
    """Filter cases queryset to org boundary / participation."""
    if not user or not getattr(user, "is_authenticated", False):
        return queryset.none()

    scope = resolve_user_org_scope(user)
    boundary_q = case_org_boundary_q(scope)
    if boundary_q is None:
        return queryset.distinct()
    if scope.level == "participation":
        participation = Q(created_by=user) | Q(assigned_to=user)
        if scope.office_ids:
            participation |= Q(owning_office_id__in=scope.office_ids) | Q(
                current_office_id__in=scope.office_ids
            )
        return queryset.filter(participation).distinct()
    return queryset.filter(boundary_q).distinct()
