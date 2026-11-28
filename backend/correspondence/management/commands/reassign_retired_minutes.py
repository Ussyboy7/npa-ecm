"""Reassign minutes authored by retired demo accounts to their live replacements.

The seeded demo accounts (``gmaudit`` and friends) were deactivated once the
nominal-roll import created the real person's account, but their minutes still
point at the retired user. Those minutes are what gives the successor access to
records outside the division boundary, and the thread otherwise shows the wrong
author.

This command moves authorship only. It never edits ``ActivityLog`` rows, so the
audit trail keeps recording who actually performed the action at the time.

It is safe to run more than once: minutes already authored by the replacement
are left alone, a pair whose retired account is absent from this environment is
reported and skipped, and every write runs in a transaction.

Examples
--------
    # Dry run: show the rows that would change (default)
    python manage.py reassign_retired_minutes

    # Apply the built-in mapping
    python manage.py reassign_retired_minutes --apply

    # Add or override a mapping for one environment
    python manage.py reassign_retired_minutes --map gmict=b.idowu --apply
"""
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from accounts.models import User
from correspondence.models import Minute

# Retired demo username -> the active account that now holds the seat.
# Add pairs here once a replacement has been agreed; --map overrides per run.
DEFAULT_MAPPING = {
    "gmaudit": "v.gofwan",
}


class Command(BaseCommand):
    help = (
        "Reassign minutes authored by retired demo accounts to their active "
        "replacements without touching audit history."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--apply",
            action="store_true",
            help="Write the reassignment. Without this flag the command is a dry run.",
        )
        parser.add_argument(
            "--map",
            action="append",
            default=[],
            metavar="RETIRED=REPLACEMENT",
            help=(
                "Add or override a retired-to-active username mapping. "
                "Repeatable, e.g. --map gmict=b.idowu."
            ),
        )

    def handle(self, *args, **options):
        mapping = dict(DEFAULT_MAPPING)
        for raw in options["map"]:
            retired, separator, replacement = raw.partition("=")
            retired = retired.strip()
            replacement = replacement.strip()
            if not separator or not retired or not replacement:
                raise CommandError(
                    f"Invalid --map {raw!r}; expected RETIRED=REPLACEMENT."
                )
            mapping[retired] = replacement

        apply = options["apply"]
        reassigned_total = 0
        pairs_with_work = 0
        missing_replacements = []

        for retired_username, replacement_username in sorted(mapping.items()):
            retired_user = User.objects.filter(username=retired_username).first()
            if retired_user is None:
                self.stdout.write(
                    f"{retired_username}: retired account not present in this "
                    "environment; skipped."
                )
                continue

            replacement_user = User.objects.filter(
                username=replacement_username
            ).first()
            if replacement_user is None:
                missing_replacements.append(
                    f"{retired_username} -> {replacement_username}"
                )
                continue

            if retired_user.pk == replacement_user.pk:
                raise CommandError(
                    f"{retired_username} and {replacement_username} are the same "
                    "account; fix the mapping."
                )
            if retired_user.is_active:
                raise CommandError(
                    f"{retired_username} is still active; refusing to move its "
                    "minutes. Deactivate it first or correct the mapping."
                )
            if not replacement_user.is_active:
                raise CommandError(
                    f"{replacement_username} is inactive; a retired account's "
                    "minutes can only move to an active replacement."
                )

            minutes = list(
                Minute.objects.filter(user=retired_user)
                .select_related("correspondence")
                .order_by("timestamp", "id")
            )
            if not minutes:
                self.stdout.write(
                    f"{retired_username} -> {replacement_username}: no minutes "
                    "authored by the retired account; nothing to do."
                )
                continue

            pairs_with_work += 1
            self.stdout.write(
                f"{retired_username} (id {retired_user.pk}, inactive) -> "
                f"{replacement_username} (id {replacement_user.pk}, active): "
                f"{len(minutes)} minute(s)"
            )
            for minute in minutes:
                reference = (
                    minute.correspondence.reference_number
                    if minute.correspondence_id
                    else "-"
                )
                self.stdout.write(
                    f"  {minute.pk} | {reference} | step {minute.step_number} "
                    f"{minute.action_type} | {minute.timestamp:%Y-%m-%d %H:%M} | "
                    f"{retired_username} -> {replacement_username}"
                )

            if apply:
                with transaction.atomic():
                    reassigned_total += Minute.objects.filter(
                        pk__in=[minute.pk for minute in minutes]
                    ).update(user=replacement_user)
            else:
                reassigned_total += len(minutes)

        if missing_replacements:
            raise CommandError(
                "Active replacement account(s) not found: "
                + ", ".join(missing_replacements)
                + ". Correct the mapping or create the accounts first."
            )

        if not apply:
            self.stdout.write(
                self.style.WARNING(
                    f"Dry run: would reassign {reassigned_total} minute(s) across "
                    f"{pairs_with_work} account pair(s). Re-run with --apply to write."
                )
            )
            return

        if reassigned_total == 0:
            self.stdout.write(
                f"No minutes to reassign; the mapping is already applied. "
                f"ActivityLog rows were not modified."
            )
            return

        self.stdout.write(
            self.style.SUCCESS(
                f"Reassigned {reassigned_total} minute(s) across "
                f"{pairs_with_work} account pair(s). ActivityLog rows were not "
                "modified."
            )
        )
