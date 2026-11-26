"""Hand a departing user's open work and one office seat to a successor.

Use this before deactivating a General Manager, office principal or any other
account that still holds queue items. It moves open approvals, pending minutes,
active distributions, live delegations, open approval tasks, the named office's
principal seat, that office's acting appointment and leadership references to
the successor, and appends an audit entry per category. The audit trail of past
actions is never rewritten.

Office access is manual and specific: the office stays vacant until this
command names the successor, and the successor's division, department and
directorate are never rewritten. A holder with seats in several offices hands
them over one at a time with ``--office``.

Examples
--------
    # Dry run: list everything that would move for one office
    python manage.py handover_user --from gmaudit --to v.gofwan --office AGM-SADM

    # Apply it, attributing the audit entries to the operator
    python manage.py handover_user --from gmaudit --to v.gofwan \
        --office AGM-SADM --actor superadmin \
        --reason "AGM SA&DM retirement" --apply
"""
from django.core.management.base import BaseCommand, CommandError

from accounts.handover import (
    acting_officer_blocker,
    apply_handover,
    build_handover_plan,
    validate_successor_for_seats,
)
from accounts.models import User


class Command(BaseCommand):
    help = (
        "Hand over open approvals, minutes, distributions, delegations, one "
        "named office seat and its leadership reference from a departing user "
        "to a successor."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--from",
            dest="from_username",
            required=True,
            help="Username of the departing account.",
        )
        parser.add_argument(
            "--to",
            dest="to_username",
            required=True,
            help="Username of the active successor.",
        )
        parser.add_argument(
            "--office",
            dest="office",
            default="",
            help=(
                "Code or name of the one office seat to hand over. Required "
                "when the departing user holds seats in more than one office."
            ),
        )
        parser.add_argument(
            "--actor",
            dest="actor_username",
            default="",
            help="Username to attribute the handover audit entries to.",
        )
        parser.add_argument(
            "--reason",
            default="",
            help="Reason recorded in the handover audit entries.",
        )
        parser.add_argument(
            "--apply",
            action="store_true",
            help="Write the handover. Without this flag the command is a dry run.",
        )

    def _fail(self, message):
        raise CommandError(message)

    def _resolve_office(self, reference):
        from organization.models import Office

        office = (
            Office.objects.filter(code__iexact=reference).first()
            or Office.objects.filter(name__iexact=reference).first()
        )
        if office is None:
            self._fail(
                f"Office {reference!r} not found. Pass the office code, e.g. "
                "--office AGM-SADM."
            )
        return office

    def handle(self, *args, **options):
        departing = User.objects.filter(
            username=options["from_username"]
        ).first()
        successor = User.objects.filter(username=options["to_username"]).first()
        if departing is None:
            self._fail(f"Departing account {options['from_username']!r} not found.")
        if successor is None:
            self._fail(f"Successor account {options['to_username']!r} not found.")
        if departing.pk == successor.pk:
            self._fail("Departing account and successor are the same account.")
        if not successor.is_active:
            self._fail(
                f"Successor {successor.username!r} is inactive; hand over to an "
                "active account."
            )

        actor = None
        if options["actor_username"]:
            actor = User.objects.filter(
                username=options["actor_username"]
            ).first()
            if actor is None:
                self._fail(f"Actor {options['actor_username']!r} not found.")

        office = None
        if options["office"]:
            office = self._resolve_office(options["office"])

        plan = build_handover_plan(departing, office=office)
        if office is not None and not plan.principal_seats:
            self._fail(
                f"{departing.username} does not hold a principal seat at "
                f"{office.name} ({office.code})."
            )
        seat_check = validate_successor_for_seats(plan, successor)
        if seat_check.errors:
            self._fail(" ".join(seat_check.errors))

        blocker = acting_officer_blocker(plan)
        if blocker:
            self._fail(blocker)

        self.stdout.write(
            f"From: {departing.username} (id {departing.pk})\n"
            f"To:   {successor.username} (id {successor.pk})"
        )
        if office is not None:
            self.stdout.write(f"Seat: {office.name} ({office.code})")
        for note in seat_check.notes:
            self.stdout.write(self.style.WARNING(f"  {note}"))
        summary = plan.summary()
        for label, count in summary.items():
            if count:
                self.stdout.write(f"  {label.replace('_', ' ')}: {count}")

        for item in plan.open_approvals:
            self.stdout.write(
                f"  approval {item.reference_number} [{item.status}]"
            )
        for item in plan.pending_minutes:
            self.stdout.write(
                f"  minute {item.correspondence.reference_number} step "
                f"{item.step_number}"
            )
        for seat in plan.principal_seats:
            self.stdout.write(
                f"  principal seat {seat.office.name} "
                f"(primary={seat.is_primary})"
            )
        for label, rows in (
            ("division General Manager", plan.divisions),
            ("department Head", plan.departments),
            ("directorate Executive Director", plan.directorates),
        ):
            for row in rows:
                self.stdout.write(f"  {label}: {row.name}")

        if plan.is_empty():
            self.stdout.write(
                "Nothing to hand over; the departing account holds no open work "
                "or seats."
            )
            return

        if not options["apply"]:
            self.stdout.write(
                self.style.WARNING(
                    "Dry run: nothing written. Re-run with --apply to hand over."
                )
            )
            return

        try:
            apply_handover(
                old_user=departing,
                new_user=successor,
                actor=actor,
                reason=options["reason"],
                office=office,
            )
        except ValueError as exc:
            self._fail(str(exc))

        self.stdout.write(
            self.style.SUCCESS(
                f"Handed over work from {departing.username} to "
                f"{successor.username}. Audit history was not modified."
            )
        )
