"""Collapse offices onto one principal seat and keep Principal Managers off it."""

from django.core.management.base import BaseCommand

from organization.seat_holder_policy import (
    apply_settled_seat_holders,
    demote_grade_mismatched_principals,
)


class Command(BaseCommand):
    help = (
        "Give each office with settled leadership one principal seat holder, "
        "demote surplus principals to staff, and drop Principal Managers from "
        "head seats. Dry run unless --apply is given."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--apply",
            action="store_true",
            help="Write the changes. Without it the command only reports.",
        )

    def handle(self, *args, **options):
        apply = options["apply"]
        settled = apply_settled_seat_holders(apply=apply)

        for row in settled["rows"]:
            self.stdout.write(
                f"{row['code']:26} {row['username']:16} {row['holder'][:26]:26} "
                f"{row['action']:9} demote={row['demote']:3} deactivate={row['deactivate']:2}"
            )
        for entry in settled["skipped"]:
            self.stdout.write(
                self.style.WARNING(
                    f"Skipped {entry['code']} ({entry['username']}): {entry['reason']}"
                )
            )

        grade = demote_grade_mismatched_principals(apply=apply)

        mode = "APPLIED" if apply else "DRY RUN"
        self.stdout.write(
            self.style.SUCCESS(
                f"{mode}: settled offices={settled['offices']} "
                f"demoted={settled['demoted']} deactivated={settled['deactivated']} "
                f"skipped={len(settled['skipped'])} | principal managers "
                f"demoted={grade['demoted']} deactivated={grade['deactivated']} "
                f"across {grade['offices']} offices"
            )
        )
        if not apply:
            self.stdout.write("Nothing was written. Re-run with --apply to commit.")
