"""Who holds an office seat, and the rules that keep it to one person.

The nominal roll carries no head-of-office column, so
``assign_nominal_roll_roles`` treated every MD/ED/GM/AGM/Principal Manager as a
principal. Offices therefore accumulated one seat holder per manager: 35
offices ended up with 2-65 active principals, which blocks seat resolution and
floods the membership quality panel.

Two rules are enforced here:

* **Settled offices** (:data:`SETTLED_SEAT_HOLDERS`) collapse onto a holder
  confirmed from the office tier, an "(HOD)" marker in the designation, and the
  office's routing history.
* **Grade** — a Principal Manager is a Principal Manager, not a head of office.
  They are demoted to staff and can still act for a General Manager through a
  delegation or acting appointment, but they do not hold the seat.

Offices deliberately absent from the map:

* ``OFF_DEPT_ABUJA`` and ``OFF_DEPT_LEGAL`` — the two AGMs in each are
  indistinguishable on every signal, so the tie needs a leadership decision.
* ``OFF_DIV_ICT`` — the only minute authored from that office came from
  ``gmict``, a deleted demo account. The division has no confirmed GM, so its
  Principal Managers stay staff until one is appointed.
"""

from django.contrib.auth import get_user_model
from django.db import transaction

from organization.models import Office, OfficeMembership

PRINCIPAL = OfficeMembership.AssignmentRole.PRINCIPAL
STAFF = OfficeMembership.AssignmentRole.STAFF
PRINCIPAL_MANAGER = "Principal Manager"

SETTLED_SEAT_HOLDERS: dict[str, str] = {
    "OFF_DEPT_ACCOUNTS": "e.odewale",
    "OFF_DIV_AUDIT": "v.gofwan",
    "OFF_DIV_CANDSC": "i.onyemekara",
    "OFF_DEPT_ELECTRICAL": "s.aluko",
    "OFF_DEPT_HR_LABOUR": "a.opabiyi",
    "OFF_DIV_ENGINEERING": "gmengineering",
    "OFF_DEPT_HR_MGT": "h.mustapha",
    "OFF_DEPT_HYDROGRAPHIC": "m.babagana",
    "OFF_DEPT_LE": "i.chukwuma",
    "OFF_DEPT_HR_LD": "h.archibong",
    "OFF_DEPT_MEDICAL": "o.agbo",
    "OFF_DEPT_ICT_NETWORKS": "j.akinlabi",
    "OFF_DEPT_OCCUPATIONAL": "s.adeka",
    "OFF_DEPT_OPERATIONS": "ai.lawal",
    "OFF_DEPT_PERFORMANCE": "a.olurin",
    "OFF_DEPT_CSP_PLANNING": "j.adegbite",
    "OFF_DIV_PROCUREMENT": "gmprocurement",
    "OFF_DEPT_SAFETY": "oa.adesanya",
    "OFF_DEPT_SECURITY": "o.onyenakeya",
    "OFF_DIV_SPECIAL_DUTIES": "r.unde",
    "OFF_DEPT_TARIFF": "d.saadu",
    # Designation "Asst. General Manager Admin (HOD)" names the office itself;
    # the other two AGMs are Facility Management and Asset Administration.
    "OFF_DEPT_ADMIN_GENERAL": "s.jibrin",
}


def _keeper_plan(office, user):
    """Return the membership that will hold the seat and what to do to it."""
    mine = list(office.memberships.filter(user=user))
    held = [m for m in mine if m.assignment_role == PRINCIPAL]
    active = [m for m in held if m.is_active]
    if active:
        return active[0], "keep"
    if held:
        return held[0], "reactivate"
    if mine:
        return mine[0], "promote"
    return None, "create"


def _seat(keeper, action, office, user):
    if action == "create":
        OfficeMembership.objects.create(
            office=office,
            user=user,
            assignment_role=PRINCIPAL,
            is_primary=not OfficeMembership.objects.filter(
                user=user, is_active=True, is_primary=True
            ).exists(),
        )
    elif action in {"promote", "reactivate"}:
        keeper.assignment_role = PRINCIPAL
        keeper.is_active = True
        keeper.save(update_fields=["assignment_role", "is_active"])


def _retire_surplus(memberships, *, apply):
    """Demote principals to staff; deactivate instead when a staff row exists.

    ``(office, user, assignment_role)`` is unique, so a surplus principal who
    already has a staff row in the office cannot be demoted onto it.
    """
    demoted = deactivated = 0
    for membership in memberships:
        has_staff_row = OfficeMembership.objects.filter(
            office_id=membership.office_id,
            user_id=membership.user_id,
            assignment_role=STAFF,
        ).exists()
        if has_staff_row:
            deactivated += 1
            if apply:
                membership.is_active = False
                membership.save(update_fields=["is_active"])
        else:
            demoted += 1
            if apply:
                membership.assignment_role = STAFF
                membership.save(update_fields=["assignment_role"])
    return demoted, deactivated


def apply_settled_seat_holders(*, apply: bool = False):
    """Collapse each settled office onto its one holder.

    ``apply=False`` only reports. Returns counts, one row per office, and the
    offices that were skipped because their holder or office is missing.
    """
    User = get_user_model()
    rows, skipped = [], []
    demoted = deactivated = 0

    with transaction.atomic():
        for code, username in SETTLED_SEAT_HOLDERS.items():
            office = Office.objects.filter(code=code).first()
            user = User.objects.filter(username=username).first()
            if office is None or user is None or not user.is_active:
                skipped.append(
                    {
                        "code": code,
                        "username": username,
                        "reason": (
                            "office missing" if office is None
                            else "user missing" if user is None
                            else "user inactive"
                        ),
                    }
                )
                continue

            keeper, action = _keeper_plan(office, user)
            surplus = list(
                office.memberships.filter(assignment_role=PRINCIPAL, is_active=True).exclude(
                    user=user
                )
            )
            office_demoted, office_deactivated = _retire_surplus(surplus, apply=apply)
            demoted += office_demoted
            deactivated += office_deactivated
            if apply:
                _seat(keeper, action, office, user)

            rows.append(
                {
                    "code": code,
                    "office": office.name,
                    "username": username,
                    "holder": user.get_full_name() or username,
                    "action": action,
                    "demote": office_demoted,
                    "deactivate": office_deactivated,
                }
            )

    return {
        "offices": len(rows),
        "demoted": demoted,
        "deactivated": deactivated,
        "skipped": skipped,
        "rows": rows,
    }


def demote_grade_mismatched_principals(*, apply: bool = False):
    """Drop Principal Managers from principal seats across every office.

    A Principal Manager may act for a GM, but the seat itself belongs to the
    office's head grade, so leaving them as principal hides the vacancy.
    """
    surplus = list(
        OfficeMembership.objects.filter(
            is_active=True,
            assignment_role=PRINCIPAL,
            user__system_role__name=PRINCIPAL_MANAGER,
        )
    )
    with transaction.atomic():
        demoted, deactivated = _retire_surplus(surplus, apply=apply)
    return {
        "offices": len({m.office_id for m in surplus}),
        "demoted": demoted,
        "deactivated": deactivated,
    }
