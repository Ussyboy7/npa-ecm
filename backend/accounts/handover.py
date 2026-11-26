"""Hand a departing office holder's open work to their successor.

The handover moves the *seat*, not the person: open approvals, pending
minutes, active distributions, live delegations, open approval tasks, the
named office's principal seat, its acting appointment and the leadership
reference for its division/department/directorate follow the successor. One
office is handed over at a time, and the successor's own
organisation fields are never rewritten — office access comes from the seat
membership, so a successor from another unit can hold the seat without
changing their profile. Audit rows are never rewritten; the handover only
appends its own audit entries.

The same module supplies the deactivation guard, so the API, the nominal-roll
importer and the HRMS sync all refuse to strand that work on an inactive
account.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from django.db import transaction
from django.utils import timezone

OPEN_CORRESPONDENCE_STATUSES = ("pending", "in-progress")
OPEN_TASK_STATUSES = ("pending", "in-progress")

# Office tier -> the leadership seniority needed to exercise its principal seat.
# 0 is the most senior; a successor may hold a seat at their own tier or below.
SEAT_LEVELS = {
    "md": 0,
    "ed": 1,
    "gm": 2,
    "agm": 3,
}

GRADE_LEVELS = {
    "MDCS": 0,
    "MD": 0,
    "EDCS": 1,
    "ED": 1,
    "MSS1": 2,
    "GM": 2,
    "MSS2": 3,
    "AGM": 3,
}

ROLE_LEVELS = {
    "managing director": 0,
    "executive director": 1,
    "general manager": 2,
    "assistant general manager": 3,
}

SEAT_LABELS = {
    "md": "Managing Director",
    "ed": "Executive Director",
    "gm": "General Manager",
    "agm": "Assistant General Manager",
}

SEAT_GRADES = {0: "MDCS", 1: "EDCS", 2: "MSS1", 3: "MSS2"}


@dataclass
class SeatValidation:
    """Whether the successor can exercise the single seat being handed over."""

    notes: list = field(default_factory=list)
    errors: list = field(default_factory=list)


@dataclass
class HandoverPlan:
    """Everything attached to a departing user that a successor can inherit."""

    open_approvals: list = field(default_factory=list)
    pending_minutes: list = field(default_factory=list)
    distributions: list = field(default_factory=list)
    delegations_given: list = field(default_factory=list)
    delegations_received: list = field(default_factory=list)
    correspondence_delegations_given: list = field(default_factory=list)
    correspondence_delegations_received: list = field(default_factory=list)
    approval_tasks: list = field(default_factory=list)
    principal_seats: list = field(default_factory=list)
    divisions: list = field(default_factory=list)
    departments: list = field(default_factory=list)
    directorates: list = field(default_factory=list)
    acting_as_principal: list = field(default_factory=list)
    acting_as_acting: list = field(default_factory=list)

    def is_empty(self) -> bool:
        return not any(
            (
                self.open_approvals,
                self.pending_minutes,
                self.distributions,
                self.delegations_given,
                self.delegations_received,
                self.correspondence_delegations_given,
                self.correspondence_delegations_received,
                self.approval_tasks,
                self.principal_seats,
                self.divisions,
                self.departments,
                self.directorates,
                self.acting_as_principal,
                self.acting_as_acting,
            )
        )

    def summary(self) -> dict[str, int]:
        return {
            "open_approvals": len(self.open_approvals),
            "pending_minutes": len(self.pending_minutes),
            "distributions": len(self.distributions),
            "delegations_given": len(self.delegations_given),
            "delegations_received": len(self.delegations_received),
            "correspondence_delegations_given": len(
                self.correspondence_delegations_given
            ),
            "correspondence_delegations_received": len(
                self.correspondence_delegations_received
            ),
            "approval_tasks": len(self.approval_tasks),
            "principal_seats": len(self.principal_seats),
            "divisions": len(self.divisions),
            "departments": len(self.departments),
            "directorates": len(self.directorates),
            "acting_as_principal": len(self.acting_as_principal),
            "acting_as_acting": len(self.acting_as_acting),
        }


def _open_correspondence():
    from correspondence.models import Correspondence

    return Correspondence.objects.filter(
        is_deleted=False, status__in=OPEN_CORRESPONDENCE_STATUSES
    )


def build_handover_plan(user, office=None) -> HandoverPlan:
    """Collect the departing user's open work and authoritative references.

    ``office`` narrows the seat transfer to one named office, so a holder with
    seats in several places hands them over one at a time. Open work is
    personal and always follows the person; it is not split per office.
    """
    from correspondence.models import (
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
        OfficeMembership,
    )
    from workflow.models import ApprovalTask

    seat_qs = OfficeMembership.objects.filter(
        user=user,
        is_active=True,
        assignment_role=OfficeMembership.AssignmentRole.PRINCIPAL,
    )
    acting_qs = ActingAppointment.objects.filter(is_active=True, principal=user)
    division_qs = Division.objects.filter(general_manager=user)
    department_qs = Department.objects.filter(head_of_department=user)
    directorate_qs = Directorate.objects.filter(executive_director=user)
    if office is not None:
        seat_qs = seat_qs.filter(office=office)
        acting_qs = acting_qs.filter(office=office)
        # Leadership references move only for the unit chain that contains the
        # named office. Handing over one seat must not take over the leadership
        # of an unrelated division or directorate.
        division, department, directorate = _office_org(office)
        division_qs = (
            division_qs.filter(pk=division.pk) if division else division_qs.none()
        )
        department_qs = (
            department_qs.filter(pk=department.pk)
            if department
            else department_qs.none()
        )
        directorate_qs = (
            directorate_qs.filter(pk=directorate.pk)
            if directorate
            else directorate_qs.none()
        )

    open_corr = _open_correspondence()
    return HandoverPlan(
        open_approvals=list(
            open_corr.filter(current_approver=user).select_related("current_office")
        ),
        pending_minutes=list(
            Minute.objects.filter(
                to_user=user,
                acknowledged_at__isnull=True,
                is_recalled=False,
                correspondence__is_deleted=False,
                correspondence__status__in=OPEN_CORRESPONDENCE_STATUSES,
            ).select_related("correspondence")
        ),
        distributions=list(
            CorrespondenceDistribution.objects.filter(
                user=user,
                is_active=True,
                correspondence__is_deleted=False,
            ).select_related("correspondence")
        ),
        delegations_given=list(
            Delegation.objects.filter(principal=user, active=True)
        ),
        delegations_received=list(
            Delegation.objects.filter(assistant=user, active=True)
        ),
        correspondence_delegations_given=list(
            CorrespondenceDelegation.objects.filter(principal=user)
            .filter(CorrespondenceDelegation.live_q())
            .select_related("correspondence")
        ),
        correspondence_delegations_received=list(
            CorrespondenceDelegation.objects.filter(assistant=user)
            .filter(CorrespondenceDelegation.live_q())
            .select_related("correspondence")
        ),
        approval_tasks=list(
            ApprovalTask.objects.filter(
                assignee=user, status__in=OPEN_TASK_STATUSES
            )
        ),
        principal_seats=list(seat_qs.select_related("office")),
        divisions=list(division_qs),
        departments=list(department_qs),
        directorates=list(directorate_qs),
        acting_as_principal=list(
            acting_qs.select_related("office", "acting_user")
        ),
        acting_as_acting=list(
            ActingAppointment.objects.filter(is_active=True, acting_user=user)
            .select_related("office", "principal")
        ),
    )


def deactivation_blockers(user) -> list[str]:
    """Human-readable reasons this account cannot be deactivated yet.

    Only actionable work blocks; read history does not. An empty list means the
    account can be deactivated without orphaning a queue or a seat.
    """
    from correspondence.models import (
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
        OfficeMembership,
    )
    from workflow.models import ApprovalTask

    blockers: list[str] = []
    open_corr = _open_correspondence()

    approvals = open_corr.filter(current_approver=user).count()
    if approvals:
        blockers.append(f"{approvals} open approval(s)")

    minutes = Minute.objects.filter(
        to_user=user,
        acknowledged_at__isnull=True,
        is_recalled=False,
        correspondence__is_deleted=False,
        correspondence__status__in=OPEN_CORRESPONDENCE_STATUSES,
    ).count()
    if minutes:
        blockers.append(f"{minutes} pending minute(s)")

    distributions = CorrespondenceDistribution.objects.filter(
        user=user,
        is_active=True,
        read_at__isnull=True,
        correspondence__is_deleted=False,
    ).count()
    if distributions:
        blockers.append(f"{distributions} unread distribution(s)")

    given = Delegation.objects.filter(principal=user, active=True).count()
    received = Delegation.objects.filter(assistant=user, active=True).count()
    if given:
        blockers.append(f"{given} active delegation(s) given")
    if received:
        blockers.append(f"{received} active delegation(s) received")

    corr_given = (
        CorrespondenceDelegation.objects.filter(principal=user)
        .filter(CorrespondenceDelegation.live_q())
        .count()
    )
    corr_received = (
        CorrespondenceDelegation.objects.filter(assistant=user)
        .filter(CorrespondenceDelegation.live_q())
        .count()
    )
    if corr_given:
        blockers.append(f"{corr_given} live per-record delegation(s) given")
    if corr_received:
        blockers.append(f"{corr_received} live per-record delegation(s) received")

    tasks = ApprovalTask.objects.filter(
        assignee=user, status__in=OPEN_TASK_STATUSES
    ).count()
    if tasks:
        blockers.append(f"{tasks} open approval task(s)")

    # Principal seats and leadership references are not open work: an office may
    # stay vacant until a successor or acting officer is appointed. Deactivation
    # releases them through ``release_deactivated_references`` instead.

    acting_as_principal = ActingAppointment.objects.filter(
        is_active=True, principal=user
    ).count()
    acting_as_acting = ActingAppointment.objects.filter(
        is_active=True, acting_user=user
    ).count()
    if acting_as_principal:
        blockers.append(f"{acting_as_principal} active acting appointment(s) as principal")
    if acting_as_acting:
        blockers.append(
            f"{acting_as_acting} active acting appointment(s) as acting officer "
            "(end them first)"
        )

    return blockers


def acting_officer_blocker(plan: HandoverPlan) -> str | None:
    """Why the departing user cannot be handed over while acting for a seat."""
    if not plan.acting_as_acting:
        return None
    acting = plan.acting_as_acting[0].acting_user
    seats = ", ".join(
        f"{appointment.office.name} for "
        f"{appointment.principal.username if appointment.principal_id else 'the vacant seat'}"
        for appointment in plan.acting_as_acting
    )
    return (
        f"{acting.username} is the acting officer of an active appointment "
        f"({seats}). End the acting appointment before handover."
    )


def _user_seat_level(user) -> int | None:
    """Return the weaker of the user's grade and role leadership levels."""
    grade = GRADE_LEVELS.get((user.grade_level or "").strip().upper())
    role_name = (getattr(getattr(user, "system_role", None), "name", "") or "")
    role = ROLE_LEVELS.get(role_name.strip().lower())
    if grade is None or role is None:
        return None
    return max(grade, role)


def _office_org(office):
    """The (division, department, directorate) that contain an office."""
    division = office.division or (
        office.department.division if office.department_id else None
    )
    department = office.department if office.department_id else None
    directorate = office.directorate or (
        division.directorate if division else None
    )
    return division, department, directorate


def validate_successor_for_seats(plan: HandoverPlan, successor) -> SeatValidation:
    """Check that the successor can exercise the one seat being handed over.

    A handover names a single office. Grade and role must both be at or above
    that office's tier; those are never silently changed, so a mismatch is
    refused with a message naming what is required. The successor's
    division/department/directorate are also left alone: the seat membership
    is what grants the office queue, so a successor from another unit keeps
    their own profile and is told so, rather than being moved.
    """
    if not plan.principal_seats:
        return SeatValidation()

    result = SeatValidation()
    if len(plan.principal_seats) > 1:
        seats = ", ".join(
            f"{membership.office.name} ({membership.office.code})"
            for membership in plan.principal_seats
        )
        result.errors.append(
            f"This account holds principal seats at {seats}. Office access is "
            "handed over one office at a time: choose one seat with --office."
        )
        return result

    office = plan.principal_seats[0].office

    from organization.acting_services import active_vacancy_appointment_for_office

    vacancy = active_vacancy_appointment_for_office(office)
    if vacancy is not None:
        acting_name = (
            vacancy.acting_user.get_full_name() or vacancy.acting_user.username
        )
        result.errors.append(
            f"{office.name} is covered by an acting appointment for its vacant "
            f"seat ({acting_name}). End that appointment before handing over the "
            "seat."
        )
        return result

    required = SEAT_LEVELS.get(office.office_type)

    if required is not None:
        successor_level = _user_seat_level(successor)
        if successor.is_superuser:
            successor_level = 0
        if successor_level is None or successor_level > required:
            result.errors.append(
                f"{successor.username} cannot exercise the {SEAT_LABELS[office.office_type]} "
                f"seat at {office.name}: it needs grade {SEAT_GRADES[required]} or above "
                f"and a {SEAT_LABELS[office.office_type]} leadership role; "
                f"{successor.username} is {successor.grade_level or 'no grade'}/"
                f"{getattr(getattr(successor, 'system_role', None), 'name', None) or 'no role'}. "
                "Update the successor's grade and role first, or choose another successor."
            )

    if result.errors:
        return result

    division, department, directorate = _office_org(office)
    follows_seat_unit = (
        (division is None or successor.division_id == division.pk)
        and (department is None or successor.department_id == department.pk)
        and (directorate is None or successor.directorate_id == directorate.pk)
    )
    if not follows_seat_unit:
        result.notes.append(
            f"{successor.username}'s division, department and directorate are "
            f"unchanged; the {office.name} seat itself grants that office's queue."
        )

    return result


def release_deactivated_references(user) -> dict[str, int]:
    """Disable seats and clear leadership links left on a deactivated account.

    Offices are allowed to stay vacant, so a principal seat is released rather
    than treated as a blocker. Leadership references are cleared for the same
    reason: an empty seat is valid, a link to an inactive account is not.
    """
    from organization.models import Department, Directorate, Division, OfficeMembership

    memberships = OfficeMembership.objects.filter(user=user, is_active=True).update(
        is_active=False
    )
    return {
        "memberships": memberships,
        "divisions": Division.objects.filter(general_manager=user).update(
            general_manager=None
        ),
        "departments": Department.objects.filter(
            head_of_department=user
        ).update(head_of_department=None),
        "directorates": Directorate.objects.filter(
            executive_director=user
        ).update(executive_director=None),
    }


def _audit(actor, old_user, new_user, category, description, ids, reason):
    from audit.models import ActivityLog
    from audit.services import AuditService

    AuditService.log_activity(
        user=actor,
        action=ActivityLog.ActionType.USER_UPDATED,
        object_type="UserHandover",
        object_id=str(old_user.pk),
        object_repr=old_user.username,
        module="accounts",
        description=description,
        metadata={
            "category": category,
            "from_user_id": str(old_user.pk),
            "from_username": old_user.username,
            "to_user_id": str(new_user.pk),
            "to_username": new_user.username,
            "ids": ids,
            "reason": reason,
        },
    )


def apply_handover(
    *, old_user, new_user, actor=None, reason="", office=None
) -> dict[str, int]:
    """Move the plan to ``new_user`` inside one transaction.

    ``office`` limits the seat transfer to that one office. Returns
    per-category counts. Refuses when the departing user is currently the
    acting officer of an active appointment: that appointment has to be ended
    through the acting workflow, not silently reassigned. The successor's own
    organisational fields are never rewritten.
    """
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
        OfficeMembership,
    )
    from workflow.models import ApprovalTask

    plan = build_handover_plan(old_user, office=office)
    blocker = acting_officer_blocker(plan)
    if blocker:
        raise ValueError(blocker)

    seat_check = validate_successor_for_seats(plan, new_user)
    if seat_check.errors:
        raise ValueError(" ".join(seat_check.errors))

    now = timezone.now()
    counts: dict[str, int] = plan.summary()

    with transaction.atomic():
        if plan.open_approvals:
            ids = [item.pk for item in plan.open_approvals]
            Correspondence.objects.filter(pk__in=ids).update(
                current_approver=new_user, updated_at=now
            )
            _audit(
                actor,
                old_user,
                new_user,
                "open_approvals",
                f"Handed over {len(ids)} open approval(s) from "
                f"{old_user.username} to {new_user.username}",
                [str(pk) for pk in ids],
                reason,
            )

        if plan.pending_minutes:
            ids = [item.pk for item in plan.pending_minutes]
            Minute.objects.filter(pk__in=ids).update(to_user=new_user)
            _audit(
                actor,
                old_user,
                new_user,
                "pending_minutes",
                f"Handed over {len(ids)} pending minute(s) from "
                f"{old_user.username} to {new_user.username}",
                [str(pk) for pk in ids],
                reason,
            )

        moved_distributions = 0
        merged_distributions = 0
        for entry in plan.distributions:
            duplicate = (
                CorrespondenceDistribution.objects.filter(
                    correspondence_id=entry.correspondence_id,
                    user=new_user,
                    is_active=True,
                )
                .exclude(pk=entry.pk)
                .exists()
            )
            if duplicate:
                entry.is_active = False
                entry.save(update_fields=["is_active", "updated_at"])
                merged_distributions += 1
            else:
                entry.user = new_user
                entry.save(update_fields=["user", "updated_at"])
                moved_distributions += 1
        if moved_distributions or merged_distributions:
            _audit(
                actor,
                old_user,
                new_user,
                "distributions",
                f"Handed over {moved_distributions} distribution(s) and merged "
                f"{merged_distributions} duplicate(s) from {old_user.username} "
                f"to {new_user.username}",
                [
                    str(entry.pk)
                    for entry in plan.distributions
                ],
                reason,
            )

        moved_delegations = 0
        revoked_delegations = 0
        for delegation in plan.delegations_given:
            conflict = (
                Delegation.objects.filter(
                    principal=new_user,
                    assistant_id=delegation.assistant_id,
                    active=True,
                )
                .exclude(pk=delegation.pk)
                .exists()
            )
            if conflict:
                delegation.active = False
                delegation.save(update_fields=["active", "updated_at"])
                revoked_delegations += 1
            else:
                delegation.principal = new_user
                delegation.save(update_fields=["principal", "updated_at"])
                moved_delegations += 1
        for delegation in plan.delegations_received:
            delegation.active = False
            delegation.save(update_fields=["active", "updated_at"])
            revoked_delegations += 1

        moved_corr_delegations = 0
        revoked_corr_delegations = 0
        for delegation in plan.correspondence_delegations_given:
            conflict = (
                CorrespondenceDelegation.objects.filter(
                    correspondence_id=delegation.correspondence_id,
                    principal=new_user,
                    status=CorrespondenceDelegation.Status.ACTIVE,
                )
                .exclude(pk=delegation.pk)
                .exists()
            )
            if conflict:
                delegation.revoke()
                revoked_corr_delegations += 1
            else:
                delegation.principal = new_user
                delegation.save(update_fields=["principal", "updated_at"])
                moved_corr_delegations += 1
        for delegation in plan.correspondence_delegations_received:
            delegation.revoke()
            revoked_corr_delegations += 1
        if (
            moved_delegations
            or revoked_delegations
            or moved_corr_delegations
            or revoked_corr_delegations
        ):
            _audit(
                actor,
                old_user,
                new_user,
                "delegations",
                f"Handed over delegations from {old_user.username} to "
                f"{new_user.username}: {moved_delegations} general moved, "
                f"{revoked_delegations} general revoked, "
                f"{moved_corr_delegations} per-record moved, "
                f"{revoked_corr_delegations} per-record revoked",
                [],
                reason,
            )

        if plan.approval_tasks:
            ids = [task.pk for task in plan.approval_tasks]
            ApprovalTask.objects.filter(pk__in=ids).update(assignee=new_user)
            _audit(
                actor,
                old_user,
                new_user,
                "approval_tasks",
                f"Handed over {len(ids)} approval task(s) from "
                f"{old_user.username} to {new_user.username}",
                [str(pk) for pk in ids],
                reason,
            )

        moved_seats = []
        for membership in plan.principal_seats:
            existing = OfficeMembership.objects.filter(
                office=membership.office, user=new_user
            ).first()
            if existing:
                existing.assignment_role = OfficeMembership.AssignmentRole.PRINCIPAL
                existing.is_active = True
                existing.is_primary = existing.is_primary or membership.is_primary
                existing.can_route = True
                existing.can_approve = True
                existing.save(
                    update_fields=[
                        "assignment_role",
                        "is_active",
                        "is_primary",
                        "can_route",
                        "can_approve",
                        "updated_at",
                    ]
                )
            else:
                OfficeMembership.objects.create(
                    office=membership.office,
                    user=new_user,
                    assignment_role=OfficeMembership.AssignmentRole.PRINCIPAL,
                    is_primary=membership.is_primary,
                    can_route=True,
                    can_approve=True,
                    is_active=True,
                )
            membership.is_active = False
            membership.save(update_fields=["is_active", "updated_at"])
            moved_seats.append(membership.office.name)
        if moved_seats:
            _audit(
                actor,
                old_user,
                new_user,
                "principal_seats",
                f"Handed over {len(moved_seats)} principal seat(s) from "
                f"{old_user.username} to {new_user.username}: "
                + ", ".join(moved_seats),
                [str(membership.pk) for membership in plan.principal_seats],
                reason,
            )

        leadership = {
            "divisions": Division.objects.filter(
                pk__in=[row.pk for row in plan.divisions]
            ).update(general_manager=new_user),
            "departments": Department.objects.filter(
                pk__in=[row.pk for row in plan.departments]
            ).update(head_of_department=new_user),
            "directorates": Directorate.objects.filter(
                pk__in=[row.pk for row in plan.directorates]
            ).update(executive_director=new_user),
        }
        if any(leadership.values()):
            _audit(
                actor,
                old_user,
                new_user,
                "leadership",
                f"Handed over leadership references from {old_user.username} "
                f"to {new_user.username}: {leadership}",
                [],
                reason,
            )

        if plan.acting_as_principal:
            ids = [appointment.pk for appointment in plan.acting_as_principal]
            ActingAppointment.objects.filter(pk__in=ids).update(principal=new_user)
            # Only the items tagged to these appointments move; a single-office
            # handover must not rewrite another office's acting tags.
            Correspondence.objects.filter(acting_appointment_id__in=ids).update(
                acting_original_approver=new_user
            )
            _audit(
                actor,
                old_user,
                new_user,
                "acting_appointments",
                f"Handed over {len(ids)} acting appointment(s) from "
                f"{old_user.username} to {new_user.username}",
                [str(pk) for pk in ids],
                reason,
            )

    return counts
