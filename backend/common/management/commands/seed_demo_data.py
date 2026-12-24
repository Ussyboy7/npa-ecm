"""Seed the NPA organisation and staff from the nominal roll."""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path
from tempfile import gettempdir

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from analytics.models import ReportSnapshot, UsageMetric
from correspondence.models import (
    Case,
    CaseCorrespondenceLink,
    CaseDocumentLink,
    CaseFormLink,
    CaseTemplate,
    Correspondence,
    CorrespondenceAttachment,
    CorrespondenceDistribution,
    CorrespondenceDocumentLink,
    DispatchRecord,
    Location,
    Minute,
    PhysicalDocument,
)
from correspondence.foia_models import FOIARequest, FOIANote, FOIARequestDocument
from dms.models import (
    Document,
    DocumentAccessLog,
    DocumentPermission,
    DocumentRightsPolicy,
    DocumentVersion,
    FormDocument,
)
from organization.models import Department, Directorate, Division, Office, OfficeMembership
from support.models import FaqEntry, HelpGuide, SupportTicket
from workflow.models import ApprovalTask, TaskAction, WorkflowStep, WorkflowTemplate


User = get_user_model()


class Command(BaseCommand):
    help = "Seed the NPA organisation structure and user accounts from the nominal roll."

    def add_arguments(self, parser):
        parser.add_argument(
            "--nominal-roll",
            type=Path,
            default=Path(__file__).resolve().parents[3] / "scripts" / "nominal_roll.xlsx",
            help="Path to the NPA nominal-roll workbook used to seed user accounts.",
        )
        parser.add_argument(
            "--with-demo-content",
            action="store_true",
            help="Also seed sample records using nominal-roll staff and declared offices.",
        )

    def handle(self, *args, **options):
        self.stdout.write(self.style.MIGRATE_HEADING("Starting data seeding"))

        data = self._load_structure_data()
        roll_path = Path(options["nominal_roll"])

        with transaction.atomic():
            directorates, divisions, departments = self._ensure_organization_units(data)
            offices = self._ensure_offices(data, directorates, divisions, departments)

            if not roll_path.exists():
                raise CommandError(f"Nominal roll not found: {roll_path}")
            self.stdout.write(self.style.MIGRATE_HEADING(f"Importing users from {roll_path.name}"))
            call_command(
                "import_nominal_roll",
                str(roll_path),
                apply=True,
                stdout=self.stdout,
                stderr=self.stderr,
            )
            self.stdout.write(self.style.MIGRATE_HEADING("Mapping roles and primary offices"))
            call_command(
                "assign_nominal_roll_roles",
                str(roll_path),
                out=Path(gettempdir()) / "nominal_roll-role-office-mapping.csv",
                apply=True,
                stdout=self.stdout,
                stderr=self.stderr,
            )

            if options.get("with_demo_content"):
                office_users = self._nominal_roll_office_users(offices)
                users = self._demo_authors(office_users)
                self._assign_org_leadership(data, directorates, divisions, departments, office_users)
                documents = self._ensure_documents(users, divisions, departments)
                correspondence_items = self._ensure_correspondence(
                    users, divisions, departments, documents, offices
                )
                self._ensure_workflows(users, correspondence_items)
                self._ensure_support_content(users)
                self._ensure_analytics(users)
                self._ensure_physical_tracking(users, correspondence_items, documents)
                self._ensure_project_cases(users, divisions, departments, offices)
                self._ensure_case_templates()

        # Templates and policies are application configuration, not sample data.
        self._ensure_drm_policies()
        self._ensure_correspondence_templates()
        self._ensure_audit_form_templates()

        # Set up role permissions
        self._setup_role_permissions()

        self.stdout.write(self.style.SUCCESS("Data seeding complete."))

    def _load_structure_data(self) -> dict:
        data_path = Path(__file__).resolve().parents[3] / "scripts" / "organization_data.json"
        if not data_path.exists():
            raise FileNotFoundError("Expected organization_data.json to seed organization structure")
        
        return json.loads(data_path.read_text())

    def _ensure_organization_units(self, data: dict):
        directorate_map: dict[str, Directorate] = {}
        division_map: dict[str, Division] = {}
        department_map: dict[str, Department] = {}

        for directorate_data in data.get("DIRECTORATES", []):
            directorate, _ = Directorate.objects.update_or_create(
                code=directorate_data.get("code", ""),
                defaults={
                    "name": directorate_data.get("name", ""),
                    "description": directorate_data.get("description", ""),
                    "is_active": directorate_data.get("active", True),
                },
            )
            directorate_map[directorate_data["id"]] = directorate

        for division_data in data.get("DIVISIONS", []):
            directorate = directorate_map.get(division_data.get("directorateId"))
            if not directorate:
                continue
            division, _ = Division.objects.update_or_create(
                code=division_data.get("code", ""),
                directorate=directorate,
                defaults={
                    "name": division_data.get("name", ""),
                    "is_active": division_data.get("active", True),
                },
            )
            division_map[division_data["id"]] = division

        for department_data in data.get("DEPARTMENTS", []):
            division = division_map.get(department_data.get("divisionId"))
            if not division:
                continue

            department, _ = Department.objects.update_or_create(
                code=department_data.get("code", ""),
                division=division,
                defaults={
                    "name": department_data.get("name", ""),
                    "is_active": department_data.get("active", True),
                },
            )
            department_map[department_data["id"]] = department

        self.stdout.write(self.style.SUCCESS(
            f"Organization units ensured ({len(directorate_map)} directorates, "
            f"{len(division_map)} divisions, {len(department_map)} departments)."
        ))
        return directorate_map, division_map, department_map

    def _ensure_offices(
        self,
        data: dict,
        directorates: dict[str, Directorate],
        divisions: dict[str, Division],
        departments: dict[str, Department],
    ) -> dict[str, Office]:
        office_map: dict[str, Office] = {}
        pending_parent_links: list[tuple[Office, str]] = []

        for office_data in data.get("OFFICES", []):
            code = office_data.get("code")
            if not code:
                continue

            directorate = directorates.get(office_data.get("directorateId"))
            division = divisions.get(office_data.get("divisionId"))
            department = departments.get(office_data.get("departmentId"))

            office_defaults = {
                "name": office_data.get("name", code),
                "office_type": office_data.get("officeType", Office.OfficeTier.CUSTOM),
                "directorate": directorate,
                "division": division,
                "department": department,
                "description": office_data.get("description", ""),
                "is_active": office_data.get("isActive", True),
                "allow_external_intake": office_data.get("allowExternalIntake", True),
                "allow_lateral_routing": office_data.get("allowLateralRouting", True),
            }

            office, _ = Office.objects.update_or_create(
                code=code,
                defaults=office_defaults,
            )
            office_map[office_data["id"]] = office
            office_map[code] = office

            parent_id = office_data.get("parentId")
            if parent_id:
                pending_parent_links.append((office, parent_id))

        for office, parent_id in pending_parent_links:
            parent = office_map.get(parent_id)
            if parent:
                office.parent = parent
                office.save(update_fields=["parent"])

        if office_map:
            self.stdout.write(self.style.SUCCESS(f"Ensured {len(office_map)} offices."))
        else:
            self.stdout.write(self.style.WARNING("No offices defined in organization_data.json"))
        return office_map

    def _ensure_analytics(self, users: dict[str, User | None]):
        ReportSnapshot.objects.update_or_create(
            slug="dms-activity-summary",
            defaults={
                "title": "DMS Activity Summary",
                "description": "Snapshot of document activity for the last 30 days",
                "generated_for": users.get("md"),
                "filters": {"range": "30d"},
                "data": {
                    "documents_created": 18,
                    "documents_published": 7,
                    "top_tags": ["ecm", "strategy"],
                },
            },
        )

        UsageMetric.objects.update_or_create(
            metric="dms.documents.viewed",
            recorded_at=timezone.now(),
            defaults={"value": 125.0, "metadata": {"window": "24h"}},
        )

        self.stdout.write(self.style.SUCCESS("Analytics data ensured."))
    def _ensure_correspondence(
        self,
        users: dict[str, User | None],
        divisions: dict[str, Division],
        departments: dict[str, Department],
        documents,
        offices: dict[str, Office],
    ):
        division = divisions.get("div-ict")
        department = departments.get("dept-ict-software")
        owning_office = offices.get("OFF_MD")
        gmict = users.get("gmict")
        md = users.get("md")

        correspondence, _ = Correspondence.objects.update_or_create(
            reference_number="HQ/AGM/SA&DM/AD/001",
            defaults={
                "subject": "Request for ECM Implementation Update",
                "body_html": "<p><strong>ECM implementation update</strong></p><p>Please provide an update on rollout milestones.</p>",
                "source": Correspondence.Source.INTERNAL,
                "priority": Correspondence.Priority.HIGH,
                "direction": Correspondence.Direction.UPWARD,
                "status": Correspondence.Status.IN_PROGRESS,
                "division": division,
                "department": department,
                "tags": ["ecm", "update"],
                "created_by": gmict,
                "current_approver": md,
                "owning_office": owning_office,
                "current_office": owning_office,
                "received_date": date.today(),
            },
        )
        CorrespondenceAttachment.objects.update_or_create(
            correspondence=correspondence,
            file_name="RolloutStatus.pdf",
            defaults={"file_type": "application/pdf", "file_size": 204800, "file_url": ""},
        )
        CorrespondenceDistribution.objects.update_or_create(
            correspondence=correspondence,
            recipient_type=CorrespondenceDistribution.RecipientType.DIVISION,
            division=division,
            defaults={
                "added_by": gmict,
                "purpose": CorrespondenceDistribution.Purpose.ACTION,
            },
        )
        if documents.get("primary"):
            CorrespondenceDocumentLink.objects.update_or_create(
                correspondence=correspondence,
                document=documents["primary"],
                defaults={"notes": "Reference rollout plan"},
            )
        if md:
            Minute.objects.update_or_create(
                correspondence=correspondence,
                user=md,
                step_number=1,
                defaults={
                    "minute_text": "Please escalate timeline issues and revert in 48 hours.",
                    "action_type": Minute.ActionType.FORWARD,
                    "direction": Minute.Direction.DOWNWARD,
                    "grade_level": "EDCS",
                    "acted_by_secretary": False,
                    "acted_by_assistant": False,
                    "from_office": owning_office,
                },
            )

        edfa = users.get("edfa")
        ict_office = offices.get("OFF_DIV_ICT")
        edfa_office = offices.get("OFF_DIR_EDFA")
        edfa_correspondence, _ = Correspondence.objects.update_or_create(
            reference_number="HQ/AGM/SA&DM/AD/002",
            defaults={
                "subject": "FY2025 Capital Expenditure Review — Finance & Administration",
                "body_html": (
                    "<div style='font-family: Georgia, serif; max-width: 720px; margin: 0 auto;'>"
                    "<p style='text-align:right;color:#555;font-size:13px;'>Internal Memo</p>"
                    "<h2 style='color:#1a3a5c;margin:12px 0 4px;'>FY2025 Capital Expenditure Review</h2>"
                    "<p style='color:#666;margin:0 0 20px;'>Finance &amp; Administration Directorate</p>"
                    "<p><strong>To:</strong> Executive Director, Finance &amp; Administration</p>"
                    "<p><strong>From:</strong> General Manager, ICT</p>"
                    "<p><strong>Subject:</strong> Capex allocation review ahead of board submission</p>"
                    "<hr style='margin:20px 0;border:none;border-top:1px solid #ddd;'/>"
                    "<p>Please review the proposed capital expenditure allocations for Q3–Q4 "
                    "before submission to the Managing Director and the Board.</p>"
                    "<p><strong>Highlights for review:</strong></p>"
                    "<ul>"
                    "<li>Network infrastructure refresh (Lagos Port Complex)</li>"
                    "<li>Enterprise storage and backup capacity uplift</li>"
                    "<li>Endpoint security licence renewals</li>"
                    "</ul>"
                    "<p>Kindly approve or return with comments so Finance can finalise the pack.</p>"
                    "<p style='margin-top:28px;'>Respectfully,<br/><strong>General Manager, ICT</strong></p>"
                    "</div>"
                ),
                "source": Correspondence.Source.INTERNAL,
                "priority": Correspondence.Priority.URGENT,
                "direction": Correspondence.Direction.UPWARD,
                "status": Correspondence.Status.IN_PROGRESS,
                "division": divisions.get("div-finance"),
                "department": departments.get("dept-accounts"),
                "tags": ["capex", "finance", "approval"],
                "created_by": gmict,
                "current_approver": edfa,
                "owning_office": ict_office,
                "current_office": edfa_office,
                "received_date": date.today() - timedelta(days=5),
            },
        )
        if gmict and edfa:
            Minute.objects.update_or_create(
                correspondence=edfa_correspondence,
                user=gmict,
                step_number=1,
                defaults={
                    "minute_text": "Please review and approve the capex allocation before board submission.",
                    "action_type": Minute.ActionType.FORWARD,
                    "direction": Minute.Direction.UPWARD,
                    "grade_level": "MSS1",
                    "to_user": edfa,
                    "purpose": "approval",
                    "requires_response": True,
                    "response_deadline": timezone.now() + timedelta(days=2),
                    "from_office": ict_office,
                },
            )

        self.stdout.write(self.style.SUCCESS("Correspondence records ensured."))
        return {"primary": correspondence}

    def _ensure_documents(
        self,
        users: dict[str, User],
        divisions: dict[str, Division],
        departments: dict[str, Department],
    ):
        division = divisions.get("div-ict")
        department = departments.get("dept-ict-software")
        author = users.get("gmict")

        document, _ = Document.objects.update_or_create(
            reference_number="NPA/ICT/2025/001",
            defaults={
                "title": "Enterprise ECM Rollout Plan",
                "description": "High-level rollout plan for ECM implementation",
                "document_type": Document.DocumentType.POLICY,
                "status": Document.DocumentStatus.PUBLISHED,
                "sensitivity": Document.Sensitivity.INTERNAL,
                "author": author,
                "division": division,
                "department": department,
                "tags": ["ecm", "strategy"],
            },
        )

        DocumentVersion.objects.update_or_create(
            document=document,
            version_number=1,
            defaults={
                "file_name": "ecm-rollout-plan-v1.docx",
                "file_type": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                "file_size": 102400,
                "content_html": "<h1>ECM Rollout Plan</h1><p>Initial roadmap.</p>",
                "content_text": "ECM Rollout Plan - Initial roadmap.",
                "summary": "Initial roadmap for the ECM rollout.",
                "uploaded_by": author,
            },
        )

        DocumentPermission.objects.update_or_create(
            document=document,
            access=DocumentPermission.AccessLevel.ADMIN,
            defaults={},
        )

        md_user = users.get("md")
        if md_user and not DocumentAccessLog.objects.filter(
            document=document,
            user=md_user,
            action=DocumentAccessLog.AccessAction.VIEW,
        ).exists():
            DocumentAccessLog.objects.create(
                document=document,
                user=md_user,
                action=DocumentAccessLog.AccessAction.VIEW,
                sensitivity=document.sensitivity,
            )

        self.stdout.write(self.style.SUCCESS("Documents and related records ensured."))
        return {"primary": document}
    def _ensure_physical_tracking(
        self,
        users: dict[str, User],
        correspondence_items: dict,
        documents: dict,
    ):
        md_user = users.get("md")
        gmict_user = users.get("gmict")

        loc1, _ = Location.objects.update_or_create(
            building="NPA Headquarters",
            floor="Ground Floor",
            room="Registry",
            defaults={
                "description": "Main registry for active correspondence files",
                "is_active": True,
            },
        )
        loc2, _ = Location.objects.update_or_create(
            building="NPA Headquarters",
            floor="2nd Floor",
            room="Archive Room 201",
            defaults={
                "description": "Archived correspondence and completed case files",
                "is_active": True,
            },
        )
        loc3, _ = Location.objects.update_or_create(
            building="NPA Annex",
            floor="1st Floor",
            room="Executive Office 104",
            defaults={
                "description": "Active documents for executive review",
                "is_active": True,
            },
        )
        self.stdout.write(self.style.SUCCESS("3 Location records ensured."))

        phys1, _ = PhysicalDocument.objects.update_or_create(
            tracking_number="NPA/PHYS/2025/001",
            defaults={
                "barcode": "NPA-BAR-0001",
                "correspondence": correspondence_items.get("primary"),
                "location": loc1,
                "status": PhysicalDocument.Status.FILED,
                "description": "ECM Implementation Contract - Signed Original",
                "notes": "Original signed copy of ECM rollout contract",
            },
        )
        phys2, _ = PhysicalDocument.objects.update_or_create(
            tracking_number="NPA/PHYS/2025/002",
            defaults={
                "barcode": "NPA-BAR-0002",
                "correspondence": correspondence_items.get("primary"),
                "location": loc2,
                "status": PhysicalDocument.Status.FILED,
                "description": "Rollout Status Report - ECM Q1 2025",
                "notes": "Hard copy of quarterly progress report",
            },
        )
        phys3, _ = PhysicalDocument.objects.update_or_create(
            tracking_number="NPA/PHYS/2025/003",
            defaults={
                "barcode": "NPA-BAR-0003",
                "location": loc1,
                "status": PhysicalDocument.Status.CHECKED_OUT if md_user else PhysicalDocument.Status.FILED,
                "description": "ICT Infrastructure Audit Report 2024",
                "checked_out_to": md_user,
                "checked_out_at": timezone.now() - timezone.timedelta(days=2) if md_user else None,
                "expected_return_at": timezone.now() + timezone.timedelta(days=5) if md_user else None,
                "notes": "Checked out for MD review",
            },
        )
        phys4, _ = PhysicalDocument.objects.update_or_create(
            tracking_number="NPA/PHYS/2025/004",
            defaults={
                "barcode": "NPA-BAR-0004",
                "location": loc3,
                "status": PhysicalDocument.Status.FILED,
                "description": "Digital Transformation Taskforce Charter",
                "notes": "Original charter signed by MD",
            },
        )
        phys5, _ = PhysicalDocument.objects.update_or_create(
            tracking_number="NPA/PHYS/2025/005",
            defaults={
                "barcode": "NPA-BAR-0005",
                "location": loc3,
                "status": PhysicalDocument.Status.CHECKED_OUT if gmict_user else PhysicalDocument.Status.FILED,
                "description": "Procurement Approval - ICT Equipment",
                "checked_out_to": gmict_user,
                "checked_out_at": timezone.now() - timezone.timedelta(days=1) if gmict_user else None,
                "notes": "Taken for procurement review meeting",
            },
        )
        self.stdout.write(self.style.SUCCESS("5 PhysicalDocument records ensured."))

        primary_corr = correspondence_items.get("primary")
        if primary_corr:
            dispatch, _ = DispatchRecord.objects.update_or_create(
                correspondence=primary_corr,
                tracking_number="TRACK-001",
                defaults={
                    "dispatch_mode": DispatchRecord.DispatchMode.EMAIL,
                    "dispatched_date": timezone.now().date(),
                    "dispatched_by": gmict_user,
                    "recipient_name": "Managing Director",
                    "notes": "Dispatched via email for ECM update request",
                },
            )
            self.stdout.write(self.style.SUCCESS(f"DispatchRecord ensured: {dispatch.tracking_number}"))

            if md_user:
                dispatch.acknowledged_date = timezone.now().date()
                dispatch.acknowledged_by = md_user
                dispatch.save(update_fields=["acknowledged_date", "acknowledged_by"])
                self.stdout.write(self.style.SUCCESS(f"DispatchRecord acknowledged: {dispatch.tracking_number}"))

        foia1, _ = FOIARequest.objects.update_or_create(
            request_number="FOIA/2025/001",
            defaults={
                "requester_name": "Chinedu Okeke",
                "requester_email": "chinedu.okeke@example.com",
                "requester_phone": "+234-802-555-0101",
                "organization": "Transparency International Nigeria",
                "description_of_documents": "Request for port concession agreements for Lagos Port Complex (2015-2025)",
                "request_details": "Seeking copies of all concession agreements, amendments, and related correspondence.",
                "format_preference": FOIARequest.FormatPreference.ELECTRONIC,
                "status": FOIARequest.Status.SUBMITTED,
                "received_date": timezone.now().date() - timezone.timedelta(days=5),
                "assigned_to": gmict_user,
            },
        )

        foia2, _ = FOIARequest.objects.update_or_create(
            request_number="FOIA/2025/002",
            defaults={
                "requester_name": "Fatima Usman",
                "requester_email": "fusman@legal-aid.ng",
                "organization": "Legal Aid Council of Nigeria",
                "description_of_documents": "Request for environmental impact assessments for port expansion projects (2020-2024)",
                "request_details": "Requesting EIA reports for Tin Can Island and Onne port expansion projects.",
                "format_preference": FOIARequest.FormatPreference.ELECTRONIC,
                "status": FOIARequest.Status.IN_PROCESSING,
                "received_date": timezone.now().date() - timezone.timedelta(days=3),
                "assigned_to": gmict_user,
                "acknowledged_date": timezone.now().date() - timezone.timedelta(days=2),
            },
        )

        foia3, _ = FOIARequest.objects.update_or_create(
            request_number="FOIA/2025/003",
            defaults={
                "requester_name": "Daily Trust Newspaper",
                "requester_email": "editorial@dailytrust.ng",
                "requester_phone": "+234-803-200-3000",
                "organization": "Daily Trust Newspapers",
                "description_of_documents": "Request for NPA annual budget performance reports (2023 and 2024)",
                "request_details": "Requesting approved budget performance reports for FY2023 and FY2024.",
                "format_preference": FOIARequest.FormatPreference.ELECTRONIC,
                "status": FOIARequest.Status.RESPONDED,
                "received_date": timezone.now().date() - timezone.timedelta(days=14),
                "assigned_to": None,
                "acknowledged_date": timezone.now().date() - timezone.timedelta(days=12),
                "response_date": timezone.now().date() - timezone.timedelta(days=1),
            },
        )
        self.stdout.write(self.style.SUCCESS("3 FOIARequest records ensured."))

        if gmict_user:
            FOIANote.objects.update_or_create(
                foia_request=foia1,
                user=gmict_user,
                defaults={
                    "note": "This request appears to cover a wide scope. Recommend seeking legal guidance on potential exemptions before releasing documents.",
                    "is_internal": True,
                },
            )
        FOIANote.objects.update_or_create(
            foia_request=foia2,
            user=None,
            defaults={
                "note": "Acknowledged and assigned to environmental compliance unit. Gather EIA reports from Engineering Division.",
                "is_internal": True,
            },
        )

        dms_doc = documents.get("primary")
        if dms_doc:
            FOIARequestDocument.objects.update_or_create(
                foia_request=foia3,
                document=dms_doc,
                defaults={
                    "is_response": True,
                    "added_by": users.get("md"),
                },
            )
            self.stdout.write(self.style.SUCCESS("1 FOIARequestDocument record ensured."))
    def _ensure_project_cases(
        self,
        users: dict[str, User],
        divisions: dict[str, "Division"],
        departments: dict[str, "Department"],
        offices: dict[str, "Office"],
    ):
        """Create sample project cases with forms, documents, and correspondence."""
        from forms.models import FormTemplate
        from correspondence.models import Correspondence
        from datetime import timedelta

        # Use the seeded NPA Internal Audit forms (see seed_audit_forms).
        monitoring_form = FormTemplate.objects.filter(slug="project-monitoring-report-audit").first()
        deliveries_form = FormTemplate.objects.filter(slug="witnessing-of-deliveries").first()
        bills_form = FormTemplate.objects.filter(slug="audit-query-bills-certification").first()

        if not all([monitoring_form, deliveries_form, bills_form]):
            self.stdout.write(
                self.style.WARNING(
                    "Audit form templates not found. Run seed_audit_forms (or full demo seed) first."
                )
            )
            return

        # Keep legacy local names used by case form attachments below.
        completion_form = monitoring_form
        audit_form = deliveries_form
        payment_form = bills_form

        engineering_division = divisions.get("div-engineering")
        audit_division = divisions.get("div-audit")
        finance_division = divisions.get("div-finance")
        procurement_department = departments.get("dept-ports-eng")
        engineering_office = offices.get("OFF_DIV_ENGINEERING")
        audit_office = offices.get("OFF_DIV_AUDIT")
        engineering_user = users.get("engineering_gm")
        audit_user = users.get("audit_gm")
        finance_user = users.get("finance_gm")

        # Case 1: Wharf Rehabilitation (Lagos Port) - from user's design
        case1, created1 = Case.objects.update_or_create(
            case_number="NPA/PROC/2025/0147",
            defaults={
                "title": "Contract – Wharf Rehabilitation (Lagos Port)",
                "description": "Rehabilitation of wharf infrastructure at Lagos Port. Contract awarded to ABC Marine Ltd.",
                "case_type": Case.CaseType.PROJECT,
                "status": Case.Status.IN_PROGRESS,
                "priority": Correspondence.Priority.HIGH,
                "division": engineering_division,
                "department": procurement_department,
                "owning_office": engineering_office,
                "current_office": audit_office,
                "created_by": engineering_user,
                "assigned_to": audit_user,
                "tags": ["wharf", "rehabilitation", "lagos-port", "infrastructure"],
                "metadata": {
                    "award_date": "2025-02-12",
                    "contractor": "ABC Marine Ltd",
                    "contract_value": 2450000000,
                    "procurement_ref": "NPA/PROC/CON/021",
                },
            },
        )

        if created1:
            # Create documents for case 1
            doc1, _ = Document.objects.update_or_create(
                reference_number="NPA/PROC/CON/021",
                defaults={
                    "title": "Contract Award Letter - Wharf Rehabilitation",
                    "description": "Official contract award letter to ABC Marine Ltd",
                    "document_type": Document.DocumentType.LETTER,
                    "status": Document.DocumentStatus.PUBLISHED,
                    "sensitivity": Document.Sensitivity.INTERNAL,
                    "author": engineering_user,
                    "division": engineering_division,
                    "department": procurement_department,
                    "tags": ["contract", "award"],
                },
            )
            CaseDocumentLink.objects.get_or_create(case=case1, document=doc1)
            
            # Add document version for contract award letter
            DocumentVersion.objects.update_or_create(
                document=doc1,
                version_number=1,
                defaults={
                    "file_name": "Contract-Award-Letter-Wharf-Rehabilitation.pdf",
                    "file_type": "application/pdf",
                    "file_size": 245760,  # ~240 KB
                    "file_url": "",  # In real scenario, this would point to actual file
                    "content_html": """
                    <div style="font-family: Arial, sans-serif; padding: 40px; max-width: 800px; margin: 0 auto;">
                        <h1 style="text-align: center; color: #1a1a1a;">CONTRACT AWARD LETTER</h1>
                        <p style="text-align: center; color: #666; margin-top: 10px;">Reference: NPA/PROC/CON/021</p>
                        <hr style="margin: 30px 0; border: 1px solid #ddd;">
                        
                        <p><strong>Date:</strong> February 12, 2025</p>
                        
                        <p><strong>To:</strong><br>
                        ABC Marine Ltd<br>
                        Lagos, Nigeria</p>
                        
                        <p style="margin-top: 30px;">Dear Sir/Madam,</p>
                        
                        <p style="margin-top: 20px; line-height: 1.6;">
                        Following the procurement process and evaluation of tenders, I am pleased to inform you that 
                        your company has been awarded the contract for the <strong>Wharf Rehabilitation Project at Lagos Port</strong>.
                        </p>
                        
                        <div style="background: #f5f5f5; padding: 20px; margin: 30px 0; border-left: 4px solid #2563eb;">
                            <h3 style="margin-top: 0;">Contract Details:</h3>
                            <ul style="line-height: 1.8;">
                                <li><strong>Contract Value:</strong> ₦2,450,000,000.00 (Two Billion, Four Hundred and Fifty Million Naira)</li>
                                <li><strong>Project Duration:</strong> 12 months</li>
                                <li><strong>Project Location:</strong> Lagos Port, Apapa</li>
                                <li><strong>Contract Reference:</strong> NPA/PROC/CON/021</li>
                            </ul>
                        </div>
                        
                        <p style="margin-top: 20px; line-height: 1.6;">
                        Please confirm your acceptance of this award within 7 days of receipt of this letter. 
                        The contract documents will be forwarded to you upon confirmation.
                        </p>
                        
                        <p style="margin-top: 30px;">Yours faithfully,</p>
                        
                        <p style="margin-top: 50px;">
                        <strong>General Manager, Procurement</strong><br>
                        Nigerian Ports Authority<br>
                        Lagos, Nigeria
                        </p>
                    </div>
                    """,
                    "content_text": "CONTRACT AWARD LETTER - Reference: NPA/PROC/CON/021. Date: February 12, 2025. To: ABC Marine Ltd. Following the procurement process, your company has been awarded the contract for Wharf Rehabilitation Project at Lagos Port. Contract Value: ₦2,450,000,000.00. Project Duration: 12 months. Project Location: Lagos Port, Apapa.",
                    "summary": "Official contract award letter for Wharf Rehabilitation project to ABC Marine Ltd",
                    "uploaded_by": engineering_user,
                    "notes": "Contract award letter - Wharf Rehabilitation Project",
                },
            )

            doc2, _ = Document.objects.update_or_create(
                reference_number="NPA/ENG/BOQ/2025/001",
                defaults={
                    "title": "BOQ Final - Wharf Rehabilitation",
                    "description": "Final Bill of Quantities for wharf rehabilitation project",
                    "document_type": Document.DocumentType.REPORT,
                    "status": Document.DocumentStatus.PUBLISHED,
                    "sensitivity": Document.Sensitivity.INTERNAL,
                    "author": engineering_user,
                    "division": engineering_division,
                    "tags": ["boq", "engineering"],
                },
            )
            CaseDocumentLink.objects.get_or_create(case=case1, document=doc2)
            
            # Add document version for BOQ
            DocumentVersion.objects.update_or_create(
                document=doc2,
                version_number=1,
                defaults={
                    "file_name": "BOQ-Final-Wharf-Rehabilitation.pdf",
                    "file_type": "application/pdf",
                    "file_size": 512000,  # ~500 KB
                    "file_url": "",
                    "content_html": """
                    <div style="font-family: Arial, sans-serif; padding: 40px;">
                        <h1 style="text-align: center;">BILL OF QUANTITIES (BOQ)</h1>
                        <h2 style="text-align: center; color: #666;">Wharf Rehabilitation Project - Lagos Port</h2>
                        <p style="text-align: center;">Reference: NPA/ENG/BOQ/2025/001</p>
                        <p style="text-align: center;">Date: February 15, 2025</p>
                        
                        <table style="width: 100%; border-collapse: collapse; margin-top: 30px;">
                            <thead>
                                <tr style="background: #2563eb; color: white;">
                                    <th style="padding: 12px; text-align: left; border: 1px solid #ddd;">Item No.</th>
                                    <th style="padding: 12px; text-align: left; border: 1px solid #ddd;">Description</th>
                                    <th style="padding: 12px; text-align: right; border: 1px solid #ddd;">Quantity</th>
                                    <th style="padding: 12px; text-align: right; border: 1px solid #ddd;">Unit</th>
                                    <th style="padding: 12px; text-align: right; border: 1px solid #ddd;">Unit Price (₦)</th>
                                    <th style="padding: 12px; text-align: right; border: 1px solid #ddd;">Amount (₦)</th>
                                </tr>
                            </thead>
                            <tbody>
                                <tr>
                                    <td style="padding: 10px; border: 1px solid #ddd;">1</td>
                                    <td style="padding: 10px; border: 1px solid #ddd;">Concrete works - Wharf deck rehabilitation</td>
                                    <td style="padding: 10px; text-align: right; border: 1px solid #ddd;">2,500</td>
                                    <td style="padding: 10px; text-align: center; border: 1px solid #ddd;">m²</td>
                                    <td style="padding: 10px; text-align: right; border: 1px solid #ddd;">450,000</td>
                                    <td style="padding: 10px; text-align: right; border: 1px solid #ddd;">1,125,000,000</td>
                                </tr>
                                <tr>
                                    <td style="padding: 10px; border: 1px solid #ddd;">2</td>
                                    <td style="padding: 10px; border: 1px solid #ddd;">Steel reinforcement works</td>
                                    <td style="padding: 10px; text-align: right; border: 1px solid #ddd;">180</td>
                                    <td style="padding: 10px; text-align: center; border: 1px solid #ddd;">tons</td>
                                    <td style="padding: 10px; text-align: right; border: 1px solid #ddd;">2,500,000</td>
                                    <td style="padding: 10px; text-align: right; border: 1px solid #ddd;">450,000,000</td>
                                </tr>
                                <tr>
                                    <td style="padding: 10px; border: 1px solid #ddd;">3</td>
                                    <td style="padding: 10px; border: 1px solid #ddd;">Marine fender system installation</td>
                                    <td style="padding: 10px; text-align: right; border: 1px solid #ddd;">25</td>
                                    <td style="padding: 10px; text-align: center; border: 1px solid #ddd;">units</td>
                                    <td style="padding: 10px; text-align: right; border: 1px solid #ddd;">8,000,000</td>
                                    <td style="padding: 10px; text-align: right; border: 1px solid #ddd;">200,000,000</td>
                                </tr>
                                <tr>
                                    <td style="padding: 10px; border: 1px solid #ddd;">4</td>
                                    <td style="padding: 10px; border: 1px solid #ddd;">Dredging and excavation works</td>
                                    <td style="padding: 10px; text-align: right; border: 1px solid #ddd;">15,000</td>
                                    <td style="padding: 10px; text-align: center; border: 1px solid #ddd;">m³</td>
                                    <td style="padding: 10px; text-align: right; border: 1px solid #ddd;">25,000</td>
                                    <td style="padding: 10px; text-align: right; border: 1px solid #ddd;">375,000,000</td>
                                </tr>
                                <tr>
                                    <td style="padding: 10px; border: 1px solid #ddd;">5</td>
                                    <td style="padding: 10px; border: 1px solid #ddd;">Electrical and lighting installation</td>
                                    <td style="padding: 10px; text-align: right; border: 1px solid #ddd;">1</td>
                                    <td style="padding: 10px; text-align: center; border: 1px solid #ddd;">lot</td>
                                    <td style="padding: 10px; text-align: right; border: 1px solid #ddd;">300,000,000</td>
                                    <td style="padding: 10px; text-align: right; border: 1px solid #ddd;">300,000,000</td>
                                </tr>
                                <tr style="background: #f5f5f5; font-weight: bold;">
                                    <td colspan="5" style="padding: 15px; text-align: right; border: 1px solid #ddd;">TOTAL CONTRACT SUM:</td>
                                    <td style="padding: 15px; text-align: right; border: 1px solid #ddd;">₦2,450,000,000</td>
                                </tr>
                            </tbody>
                        </table>
                        
                        <p style="margin-top: 30px;"><strong>Prepared by:</strong> Engineering Division, NPA</p>
                        <p><strong>Approved by:</strong> General Manager, Engineering</p>
                    </div>
                    """,
                    "content_text": "BILL OF QUANTITIES - Wharf Rehabilitation Project. Item 1: Concrete works - 2,500 m² @ ₦450,000 = ₦1,125,000,000. Item 2: Steel reinforcement - 180 tons @ ₦2,500,000 = ₦450,000,000. Item 3: Marine fenders - 25 units @ ₦8,000,000 = ₦200,000,000. Item 4: Dredging - 15,000 m³ @ ₦25,000 = ₦375,000,000. Item 5: Electrical - 1 lot = ₦300,000,000. TOTAL: ₦2,450,000,000",
                    "summary": "Final Bill of Quantities for wharf rehabilitation project with detailed item breakdown",
                    "uploaded_by": engineering_user,
                    "notes": "Final approved BOQ - Wharf Rehabilitation",
                },
            )

            doc3, _ = Document.objects.update_or_create(
                reference_number="NPA/ENG/COMP/2025/001",
                defaults={
                    "title": "Completion Report - Wharf Rehabilitation",
                    "description": "Project completion report submitted by user department",
                    "document_type": Document.DocumentType.REPORT,
                    "status": Document.DocumentStatus.PUBLISHED,
                    "sensitivity": Document.Sensitivity.INTERNAL,
                    "author": engineering_user,
                    "division": engineering_division,
                    "tags": ["completion", "report"],
                },
            )
            CaseDocumentLink.objects.get_or_create(case=case1, document=doc3)
            
            # Add document version for completion report
            DocumentVersion.objects.update_or_create(
                document=doc3,
                version_number=1,
                defaults={
                    "file_name": "Completion-Report-Wharf-Rehabilitation.pdf",
                    "file_type": "application/pdf",
                    "file_size": 384000,  # ~375 KB
                    "file_url": "",
                    "content_html": """
                    <div style="font-family: Arial, sans-serif; padding: 40px;">
                        <h1 style="text-align: center;">PROJECT COMPLETION REPORT</h1>
                        <h2 style="text-align: center; color: #666;">Wharf Rehabilitation Project - Lagos Port</h2>
                        <p style="text-align: center;">Reference: NPA/ENG/COMP/2025/001</p>
                        <p style="text-align: center;">Date: May 18, 2025</p>
                        
                        <div style="margin-top: 40px;">
                            <h3>1. PROJECT SUMMARY</h3>
                            <p><strong>Project Title:</strong> Wharf Rehabilitation at Lagos Port</p>
                            <p><strong>Contractor:</strong> ABC Marine Ltd</p>
                            <p><strong>Contract Value:</strong> ₦2,450,000,000.00</p>
                            <p><strong>Contract Award Date:</strong> February 12, 2025</p>
                            <p><strong>Project Duration:</strong> 12 months</p>
                            <p><strong>Completion Date:</strong> May 15, 2025</p>
                        </div>
                        
                        <div style="margin-top: 30px;">
                            <h3>2. SCOPE OF WORK COMPLETED</h3>
                            <p>The following works have been fully completed as per contract specifications:</p>
                            <ul style="line-height: 1.8;">
                                <li>Concrete rehabilitation of wharf deck (2,500 m²) - <strong>100% Complete</strong></li>
                                <li>Steel reinforcement works (180 tons) - <strong>100% Complete</strong></li>
                                <li>Marine fender system installation (25 units) - <strong>100% Complete</strong></li>
                                <li>Dredging and excavation works (15,000 m³) - <strong>100% Complete</strong></li>
                                <li>Electrical and lighting installation - <strong>100% Complete</strong></li>
                            </ul>
                        </div>
                        
                        <div style="margin-top: 30px;">
                            <h3>3. PHYSICAL INSPECTION</h3>
                            <p><strong>Inspection Date:</strong> May 15, 2025</p>
                            <p><strong>Inspection Conducted By:</strong> Engineering Division, NPA</p>
                            <p><strong>Findings:</strong> All works completed in accordance with contract specifications. Quality standards met. Site cleared and ready for operations.</p>
                        </div>
                        
                        <div style="margin-top: 30px;">
                            <h3>4. OUTSTANDING ISSUES</h3>
                            <p><strong>Status:</strong> None</p>
                            <p>All contractual obligations have been fulfilled. No outstanding issues.</p>
                        </div>
                        
                        <div style="margin-top: 30px;">
                            <h3>5. SUPPORTING DOCUMENTS</h3>
                            <ul>
                                <li>Site inspection photographs</li>
                                <li>Engineer's confirmation certificate</li>
                                <li>Material test certificates</li>
                                <li>As-built drawings</li>
                            </ul>
                        </div>
                        
                        <div style="margin-top: 40px; padding: 20px; background: #f5f5f5; border-left: 4px solid #22c55e;">
                            <p><strong>DECLARATION:</strong></p>
                            <p>I hereby confirm that the above information is true and accurate. The Wharf Rehabilitation Project has been completed in full accordance with the contract specifications.</p>
                            <p style="margin-top: 30px;">
                            <strong>Isa Umar</strong><br>
                            General Manager, Engineering<br>
                            Nigerian Ports Authority<br>
                            Date: May 18, 2025
                            </p>
                        </div>
                    </div>
                    """,
                    "content_text": "PROJECT COMPLETION REPORT - Wharf Rehabilitation Project. Contractor: ABC Marine Ltd. Contract Value: ₦2,450,000,000. All works completed 100%. Physical inspection conducted May 15, 2025. No outstanding issues. Declaration signed by General Manager, Engineering.",
                    "summary": "Project completion report confirming full completion of wharf rehabilitation works",
                    "uploaded_by": engineering_user,
                    "notes": "Completion report - Wharf Rehabilitation Project",
                },
            )

            doc4, _ = Document.objects.update_or_create(
                reference_number="NPA/FIN/INV/2025/001",
                defaults={
                    "title": "Contractor Invoice (₦2.45bn) - ABC Marine Ltd",
                    "description": "Final invoice for wharf rehabilitation project",
                    "document_type": Document.DocumentType.FORM,
                    "status": Document.DocumentStatus.DRAFT,
                    "sensitivity": Document.Sensitivity.INTERNAL,
                    "author": finance_user,
                    "division": finance_division,
                    "tags": ["invoice", "payment"],
                },
            )
            CaseDocumentLink.objects.get_or_create(case=case1, document=doc4)
            
            # Add document version for invoice
            DocumentVersion.objects.update_or_create(
                document=doc4,
                version_number=1,
                defaults={
                    "file_name": "Invoice-ABC-Marine-Wharf-Rehabilitation.pdf",
                    "file_type": "application/pdf",
                    "file_size": 128000,  # ~125 KB
                    "file_url": "",
                    "content_html": """
                    <div style="font-family: Arial, sans-serif; padding: 40px;">
                        <div style="text-align: center; margin-bottom: 40px;">
                            <h1 style="color: #1a1a1a;">INVOICE</h1>
                            <p style="color: #666;">ABC Marine Ltd</p>
                        </div>
                        
                        <table style="width: 100%; margin-bottom: 30px;">
                            <tr>
                                <td style="width: 50%;">
                                    <p><strong>Invoice Number:</strong> INV/2025/001</p>
                                    <p><strong>Invoice Date:</strong> May 22, 2025</p>
                                    <p><strong>Due Date:</strong> June 22, 2025</p>
                                </td>
                                <td style="width: 50%; text-align: right;">
                                    <p><strong>Bill To:</strong></p>
                                    <p>Nigerian Ports Authority<br>
                                    Lagos, Nigeria</p>
                                </td>
                            </tr>
                        </table>
                        
                        <div style="background: #f5f5f5; padding: 20px; margin: 30px 0;">
                            <h3 style="margin-top: 0;">Project: Wharf Rehabilitation - Lagos Port</h3>
                            <p><strong>Contract Reference:</strong> NPA/PROC/CON/021</p>
                            <p><strong>Contract Award Date:</strong> February 12, 2025</p>
                        </div>
                        
                        <table style="width: 100%; border-collapse: collapse; margin: 30px 0;">
                            <thead>
                                <tr style="background: #2563eb; color: white;">
                                    <th style="padding: 12px; text-align: left; border: 1px solid #ddd;">Description</th>
                                    <th style="padding: 12px; text-align: right; border: 1px solid #ddd;">Amount (₦)</th>
                                </tr>
                            </thead>
                            <tbody>
                                <tr>
                                    <td style="padding: 12px; border: 1px solid #ddd;">Final Payment - Wharf Rehabilitation Project</td>
                                    <td style="padding: 12px; text-align: right; border: 1px solid #ddd;">2,450,000,000.00</td>
                                </tr>
                                <tr style="background: #f5f5f5; font-weight: bold; font-size: 1.1em;">
                                    <td style="padding: 15px; border: 1px solid #ddd;">TOTAL AMOUNT DUE</td>
                                    <td style="padding: 15px; text-align: right; border: 1px solid #ddd;">₦2,450,000,000.00</td>
                                </tr>
                            </tbody>
                        </table>
                        
                        <div style="margin-top: 40px; padding: 20px; background: #fff3cd; border-left: 4px solid #ffc107;">
                            <p><strong>Payment Terms:</strong> Net 30 days</p>
                            <p><strong>Bank Details:</strong></p>
                            <p>Account Name: ABC Marine Ltd<br>
                            Account Number: 1234567890<br>
                            Bank: First Bank of Nigeria<br>
                            Sort Code: 011</p>
                        </div>
                        
                        <p style="margin-top: 40px; text-align: right;">
                        <strong>For: ABC Marine Ltd</strong><br><br>
                        _________________________<br>
                        Authorized Signatory
                        </p>
                    </div>
                    """,
                    "content_text": "INVOICE - ABC Marine Ltd. Invoice Number: INV/2025/001. Date: May 22, 2025. Project: Wharf Rehabilitation - Lagos Port. Contract Reference: NPA/PROC/CON/021. Final Payment Amount: ₦2,450,000,000.00. Payment Terms: Net 30 days.",
                    "summary": "Final invoice for wharf rehabilitation project completion",
                    "uploaded_by": finance_user,
                    "notes": "Contractor invoice - Wharf Rehabilitation Project",
                },
            )

            # Create form documents
            # 1. Project Completion Validation (Approved)
            completion_doc, _ = Document.objects.update_or_create(
                reference_number="NPA/FORM/COMP/2025/001",
                defaults={
                    "title": "Project Completion Validation Form - Wharf Rehabilitation",
                    "description": "Completion validation form for wharf rehabilitation project",
                    "document_type": Document.DocumentType.FORM,
                    "status": Document.DocumentStatus.PUBLISHED,
                    "sensitivity": Document.Sensitivity.INTERNAL,
                    "author": engineering_user,
                    "division": engineering_division,
                    "department": procurement_department,
                    "tags": ["form", "completion"],
                },
            )
            completion_form_doc, _ = FormDocument.objects.update_or_create(
                document=completion_doc,
                defaults={
                    "template": completion_form,
                    "form_data": {
                        "to": "General Manager, Audit",
                        "from_field": "General Manager, Engineering",
                        "subject": "Project Monitoring Report - Wharf Rehabilitation",
                        "project": "Wharf Rehabilitation (Lagos Port)",
                        "date": "2025-05-15",
                        "our_ref": "NPA/ENG/PMR/2025/001",
                        "location": "Lagos Port, Apapa",
                        "contractor_name": "ABC Marine Ltd",
                        "contractor_address": "Lagos, Nigeria",
                        "contract_sum": 2450000000,
                        "award_ref": "NPA/PROC/CON/021",
                        "project_manager": self._staff_name(engineering_user),
                        "audit_assignment": "Routine project monitoring for payment clearance",
                        "attach_boq": True,
                        "check_boq_extent": True,
                        "review_unit_price": True,
                        "attach_working_papers": True,
                        "comments": "Works inspected and found satisfactory.",
                        "observation": "No material variance against BOQ.",
                        "recommendation": "Clear for next payment milestone.",
                    },
                    "status": FormDocument.FormStatus.COMPLETED,
                },
            )
            CaseFormLink.objects.get_or_create(case=case1, form_document=completion_form_doc)
            
            # Add document version for completion form (with form content)
            form_html_content = f"""
            <div style="font-family: Arial, sans-serif; padding: 40px; max-width: 900px; margin: 0 auto;">
                <h1 style="text-align: center; color: #1a1a1a; border-bottom: 3px solid #2563eb; padding-bottom: 20px;">
                    PROJECT COMPLETION VALIDATION FORM
                </h1>
                <p style="text-align: center; color: #666; margin-top: 10px;">
                    Case: {case1.case_number} - {case1.title}
                </p>
                
                <div style="margin-top: 40px;">
                    <h3 style="color: #2563eb; border-bottom: 2px solid #e5e7eb; padding-bottom: 10px;">1. Scope of Work Completed?</h3>
                    <p style="font-size: 16px; margin: 15px 0;">
                        <strong>Answer:</strong> Fully Completed ✓
                    </p>
                </div>
                
                <div style="margin-top: 30px;">
                    <h3 style="color: #2563eb; border-bottom: 2px solid #e5e7eb; padding-bottom: 10px;">2. Physical Inspection Conducted?</h3>
                    <p style="font-size: 16px; margin: 15px 0;">
                        <strong>Answer:</strong> Yes ✓
                    </p>
                    <p style="font-size: 16px; margin: 15px 0;">
                        <strong>Inspection Date:</strong> May 15, 2025
                    </p>
                </div>
                
                <div style="margin-top: 30px;">
                    <h3 style="color: #2563eb; border-bottom: 2px solid #e5e7eb; padding-bottom: 10px;">3. Any Outstanding Issues?</h3>
                    <p style="font-size: 16px; margin: 15px 0;">
                        <strong>Answer:</strong> No ✓
                    </p>
                </div>
                
                <div style="margin-top: 30px;">
                    <h3 style="color: #2563eb; border-bottom: 2px solid #e5e7eb; padding-bottom: 10px;">4. Supporting Documents Attached</h3>
                    <ul style="font-size: 16px; line-height: 2;">
                        <li>✓ Completion Report</li>
                        <li>✓ Site Photos</li>
                        <li>✓ Engineer's Confirmation</li>
                    </ul>
                </div>
                
                <div style="margin-top: 40px; padding: 25px; background: #f5f5f5; border-left: 4px solid #22c55e;">
                    <h3 style="margin-top: 0; color: #1a1a1a;">DECLARATION</h3>
                    <p style="line-height: 1.8;">
                        I confirm that the above information is true and accurate.
                    </p>
                    <p style="margin-top: 30px;">
                        <strong>Name:</strong> {self._staff_name(engineering_user)}<br>
                        <strong>Designation:</strong> General Manager, Engineering<br>
                        <strong>Date:</strong> May 18, 2025
                    </p>
                </div>
            </div>
            """
            DocumentVersion.objects.update_or_create(
                document=completion_doc,
                version_number=1,
                defaults={
                    "file_name": "Project-Completion-Validation-Form-Wharf-Rehabilitation.html",
                    "file_type": "text/html",
                    "file_size": len(form_html_content.encode('utf-8')),
                    "file_url": "",
                    "content_html": form_html_content,
                    "content_text": "PROJECT COMPLETION VALIDATION FORM - Wharf Rehabilitation. Scope: Fully Completed. Physical Inspection: Yes (May 15, 2025). Outstanding Issues: None. Supporting Documents: All attached. Declared by: General Manager, Engineering.",
                    "summary": "Project completion validation form for wharf rehabilitation project",
                    "uploaded_by": engineering_user,
                    "notes": "Completed form - Wharf Rehabilitation",
                },
            )

            # 2. Audit Monitoring Form (Pending)
            audit_doc, _ = Document.objects.update_or_create(
                reference_number="NPA/FORM/AUDIT/2025/001",
                defaults={
                    "title": "Audit Monitoring & Clearance Form - Wharf Rehabilitation",
                    "description": "Audit monitoring and clearance form for wharf rehabilitation project",
                    "document_type": Document.DocumentType.FORM,
                    "status": Document.DocumentStatus.DRAFT,
                    "sensitivity": Document.Sensitivity.INTERNAL,
                    "author": audit_user,
                    "division": audit_division,
                    "tags": ["form", "audit"],
                },
            )
            audit_form_doc, _ = FormDocument.objects.update_or_create(
                document=audit_doc,
                defaults={
                    "template": audit_form,
                    "form_data": {
                        "date": "2025-04-10",
                        "location": "Lagos Port, Apapa",
                        "contractor_name": "ABC Marine Ltd",
                        "contractor_address": "Lagos, Nigeria",
                        "award_ref": "NPA/PROC/CON/021",
                        "vehicle_reg": "LAG-452-KJ",
                        "items": [
                            {
                                "sn": 1,
                                "qty": 20,
                                "description": "Reinforcement steel rods",
                                "unit_price": 185000,
                                "amount": 3700000,
                            },
                            {
                                "sn": 2,
                                "qty": 50,
                                "description": "Cement bags (50kg)",
                                "unit_price": 12500,
                                "amount": 625000,
                            },
                        ],
                        "sub_total": 4325000,
                        "vat": 324375,
                        "grand_total": 4649375,
                        "supplier_name": "ABC Marine Ltd",
                        "supplier_date": "2025-04-10",
                    },
                    "status": FormDocument.FormStatus.AWAITING_SIGNATURES,
                },
            )
            CaseFormLink.objects.get_or_create(case=case1, form_document=audit_form_doc)
            
            # Add document version for audit form
            audit_form_html = f"""
            <div style="font-family: Arial, sans-serif; padding: 40px; max-width: 900px; margin: 0 auto;">
                <h1 style="text-align: center; color: #1a1a1a; border-bottom: 3px solid #dc2626; padding-bottom: 20px;">
                    AUDIT MONITORING & CLEARANCE FORM
                </h1>
                <p style="text-align: center; color: #666; margin-top: 10px;">
                    Case: {case1.case_number} - {case1.title}
                </p>
                
                <div style="margin-top: 40px;">
                    <h3 style="color: #dc2626; border-bottom: 2px solid #e5e7eb; padding-bottom: 10px;">1. Contract Award Compliance Verified?</h3>
                    <p style="font-size: 16px; margin: 15px 0;">
                        <strong>Answer:</strong> Yes ✓
                    </p>
                </div>
                
                <div style="margin-top: 30px;">
                    <h3 style="color: #dc2626; border-bottom: 2px solid #e5e7eb; padding-bottom: 10px;">2. Procurement Process Reviewed?</h3>
                    <p style="font-size: 16px; margin: 15px 0;">
                        <strong>Answer:</strong> Yes ✓
                    </p>
                </div>
                
                <div style="margin-top: 30px;">
                    <h3 style="color: #dc2626; border-bottom: 2px solid #e5e7eb; padding-bottom: 10px;">3. User Department Completion Acknowledgment Attached?</h3>
                    <p style="font-size: 16px; margin: 15px 0;">
                        <strong>Answer:</strong> Yes ✓
                    </p>
                </div>
                
                <div style="margin-top: 30px;">
                    <h3 style="color: #dc2626; border-bottom: 2px solid #e5e7eb; padding-bottom: 10px;">4. Procurement Monitoring Officer Confirmation?</h3>
                    <p style="font-size: 16px; margin: 15px 0;">
                        <strong>Answer:</strong> Yes ✓
                    </p>
                </div>
                
                <div style="margin-top: 30px;">
                    <h3 style="color: #dc2626; border-bottom: 2px solid #e5e7eb; padding-bottom: 10px;">5. Any Audit Observations?</h3>
                    <p style="font-size: 16px; margin: 15px 0;">
                        <strong>Answer:</strong> None ✓
                    </p>
                </div>
                
                <div style="margin-top: 30px;">
                    <h3 style="color: #dc2626; border-bottom: 2px solid #e5e7eb; padding-bottom: 10px;">6. Risk Level</h3>
                    <p style="font-size: 16px; margin: 15px 0;">
                        <strong>Answer:</strong> Low
                    </p>
                </div>
                
                <div style="margin-top: 30px; padding: 20px; background: #dcfce7; border-left: 4px solid #22c55e;">
                    <h3 style="margin-top: 0; color: #1a1a1a;">AUDIT RECOMMENDATION</h3>
                    <p style="font-size: 18px; font-weight: bold; color: #16a34a;">
                        ✓ Clear for Payment
                    </p>
                </div>
                
                <div style="margin-top: 40px; padding: 25px; background: #f5f5f5; border: 1px solid #ddd;">
                    <h3 style="margin-top: 0;">APPROVALS</h3>
                    <p><strong>Audit Officer:</strong> {self._staff_name(audit_user)}</p>
                    <p style="margin-top: 20px;"><strong>GM Audit Approval:</strong> Pending</p>
                </div>
            </div>
            """
            DocumentVersion.objects.update_or_create(
                document=audit_doc,
                version_number=1,
                defaults={
                    "file_name": "Audit-Monitoring-Clearance-Form-Wharf-Rehabilitation.html",
                    "file_type": "text/html",
                    "file_size": len(audit_form_html.encode('utf-8')),
                    "file_url": "",
                    "content_html": audit_form_html,
                    "content_text": "AUDIT MONITORING & CLEARANCE FORM - Wharf Rehabilitation. All compliance checks verified. Risk Level: Low. Recommendation: Clear for Payment. Pending GM Audit approval.",
                    "summary": "Audit monitoring and clearance form - pending GM approval",
                    "uploaded_by": audit_user,
                    "notes": "Audit clearance form - Wharf Rehabilitation",
                },
            )

            # 3. Payment Certification (Locked - will be created after audit approval)
            # This form is locked until audit form is approved, so we don't create it yet

            # Create correspondence items
            from correspondence.models import Correspondence

            corr1, _ = Correspondence.objects.update_or_create(
                reference_number="HQ/AGM/PORTSENG/AD/001",
                defaults={
                    "subject": "Completion Confirmation – Wharf Rehabilitation Project",
                    "body_html": "<p><em>User department confirms project completion</em></p><p>This is to confirm that the Wharf Rehabilitation project has been fully completed as per contract specifications.</p>",
                    "source": Correspondence.Source.INTERNAL,
                    "priority": Correspondence.Priority.HIGH,
                    "direction": Correspondence.Direction.UPWARD,
                    "status": Correspondence.Status.COMPLETED,
                    "division": engineering_division,
                    "department": procurement_department,
                    "created_by": engineering_user,
                    "current_office": audit_office,
                    "owning_office": engineering_office,
                    "received_date": date.today() - timedelta(days=10),
                },
            )
            CaseCorrespondenceLink.objects.get_or_create(case=case1, correspondence=corr1)

            corr2, _ = Correspondence.objects.update_or_create(
                reference_number="HQ/AGM/CIVIL/AD/001",
                defaults={
                    "subject": "Invoice Submission – Wharf Rehabilitation (₦2.45bn)",
                    "body_html": "<p><em>Contractor submits final invoice for payment</em></p><p>Please find attached the final invoice for the completed wharf rehabilitation project.</p>",
                    "source": Correspondence.Source.EXTERNAL,
                    "priority": Correspondence.Priority.HIGH,
                    "direction": Correspondence.Direction.UPWARD,
                    "status": Correspondence.Status.IN_PROGRESS,
                    "division": finance_division,
                    "created_by": finance_user,
                    "current_office": audit_office,
                    "current_approver": audit_user,
                    "owning_office": engineering_office,
                    "received_date": date.today() - timedelta(days=3),
                },
            )
            CaseCorrespondenceLink.objects.get_or_create(case=case1, correspondence=corr2)

            self.stdout.write(
                self.style.SUCCESS(f'Created project case: {case1.case_number} - {case1.title}')
            )

        # Case 2: Port Access Road Upgrade (Calabar Port)
        case2, created2 = Case.objects.update_or_create(
            case_number="NPA/PROC/2025/0089",
            defaults={
                "title": "Port Access Road Upgrade (Calabar Port)",
                "description": "Upgrading and expansion of port access road infrastructure at Calabar Port",
                "case_type": Case.CaseType.PROJECT,
                "status": Case.Status.IN_PROGRESS,
                "priority": Correspondence.Priority.MEDIUM,
                "division": engineering_division,
                "department": procurement_department,
                "owning_office": engineering_office,
                "current_office": engineering_office,
                "created_by": engineering_user,
                "assigned_to": engineering_user,
                "tags": ["road", "upgrade", "calabar-port", "infrastructure"],
                "metadata": {
                    "award_date": "2025-01-15",
                    "contractor": "InfraBuild Nigeria Ltd",
                    "contract_value": 1850000000,
                    "procurement_ref": "NPA/PROC/CON/015",
                },
            },
        )

        if created2:
            # Create completion form (in progress)
            completion_doc2, _ = Document.objects.update_or_create(
                reference_number="NPA/FORM/COMP/2025/002",
                defaults={
                    "title": "Project Completion Validation Form - Port Access Road",
                    "description": "Completion validation form for port access road upgrade",
                    "document_type": Document.DocumentType.FORM,
                    "status": Document.DocumentStatus.DRAFT,
                    "sensitivity": Document.Sensitivity.INTERNAL,
                    "author": engineering_user,
                    "division": engineering_division,
                    "tags": ["form", "completion"],
                },
            )
            completion_form_doc2, _ = FormDocument.objects.update_or_create(
                document=completion_doc2,
                defaults={
                    "template": completion_form,
                    "form_data": {
                        "to": "General Manager, Audit",
                        "from_field": "General Manager, Engineering",
                        "subject": "Project Monitoring Report - Access Road",
                        "project": "Access Road Construction",
                        "date": "2025-05-20",
                        "our_ref": "NPA/ENG/PMR/2025/002",
                        "location": "Lagos Port access corridor",
                        "contractor_name": "RoadWorks Nigeria Ltd",
                        "contract_sum": 1800000000,
                        "award_ref": "NPA/PROC/CON/045",
                        "project_manager": self._staff_name(engineering_user),
                        "comments": "Final asphalt layer pending due to weather conditions.",
                        "observation": "Partial completion verified on site.",
                        "recommendation": "Hold final payment until asphalt layer is complete.",
                        "attach_boq": True,
                        "check_boq_extent": True,
                    },
                    "status": FormDocument.FormStatus.DRAFT,
                },
            )
            CaseFormLink.objects.get_or_create(case=case2, form_document=completion_form_doc2)
            
            # Add document version for case2 completion form
            form_html_content2 = f"""
            <div style="font-family: Arial, sans-serif; padding: 40px; max-width: 900px; margin: 0 auto;">
                <h1 style="text-align: center; color: #1a1a1a; border-bottom: 3px solid #2563eb; padding-bottom: 20px;">
                    PROJECT COMPLETION VALIDATION FORM
                </h1>
                <p style="text-align: center; color: #666; margin-top: 10px;">
                    Case: {case2.case_number} - {case2.title}
                </p>
                
                <div style="margin-top: 40px;">
                    <h3 style="color: #2563eb; border-bottom: 2px solid #e5e7eb; padding-bottom: 10px;">1. Scope of Work Completed?</h3>
                    <p style="font-size: 16px; margin: 15px 0;">
                        <strong>Answer:</strong> Partially Completed ⚠️
                    </p>
                </div>
                
                <div style="margin-top: 30px;">
                    <h3 style="color: #2563eb; border-bottom: 2px solid #e5e7eb; padding-bottom: 10px;">2. Physical Inspection Conducted?</h3>
                    <p style="font-size: 16px; margin: 15px 0;">
                        <strong>Answer:</strong> Yes ✓
                    </p>
                    <p style="font-size: 16px; margin: 15px 0;">
                        <strong>Inspection Date:</strong> May 20, 2025
                    </p>
                </div>
                
                <div style="margin-top: 30px;">
                    <h3 style="color: #2563eb; border-bottom: 2px solid #e5e7eb; padding-bottom: 10px;">3. Any Outstanding Issues?</h3>
                    <p style="font-size: 16px; margin: 15px 0;">
                        <strong>Answer:</strong> Yes ⚠️
                    </p>
                    <p style="font-size: 16px; margin: 15px 0; padding: 15px; background: #fff3cd; border-left: 4px solid #ffc107;">
                        <strong>Description:</strong> Final asphalt layer pending due to weather conditions
                    </p>
                </div>
                
                <div style="margin-top: 30px;">
                    <h3 style="color: #2563eb; border-bottom: 2px solid #e5e7eb; padding-bottom: 10px;">4. Supporting Documents Attached</h3>
                    <ul style="font-size: 16px; line-height: 2;">
                        <li>✓ Completion Report</li>
                        <li>✗ Site Photos</li>
                        <li>✗ Engineer's Confirmation</li>
                    </ul>
                </div>
                
                <div style="margin-top: 40px; padding: 25px; background: #f5f5f5; border-left: 4px solid #f59e0b;">
                    <h3 style="margin-top: 0; color: #1a1a1a;">DECLARATION</h3>
                    <p style="line-height: 1.8;">
                        I confirm that the above information is true and accurate.
                    </p>
                    <p style="margin-top: 30px;">
                        <strong>Name:</strong> {self._staff_name(engineering_user)}<br>
                        <strong>Designation:</strong> General Manager, Engineering<br>
                        <strong>Date:</strong> May 20, 2025
                    </p>
                </div>
            </div>
            """
            DocumentVersion.objects.update_or_create(
                document=completion_doc2,
                version_number=1,
                defaults={
                    "file_name": "Project-Completion-Validation-Form-Port-Access-Road.html",
                    "file_type": "text/html",
                    "file_size": len(form_html_content2.encode('utf-8')),
                    "file_url": "",
                    "content_html": form_html_content2,
                    "content_text": "PROJECT COMPLETION VALIDATION FORM - Port Access Road. Scope: Partially Completed. Physical Inspection: Yes (May 20, 2025). Outstanding Issues: Yes - Final asphalt layer pending due to weather conditions.",
                    "summary": "Project completion validation form for port access road upgrade - partial completion",
                    "uploaded_by": engineering_user,
                    "notes": "Partial completion form - Port Access Road",
                },
            )

            self.stdout.write(
                self.style.SUCCESS(f'Created project case: {case2.case_number} - {case2.title}')
            )

        # Case 3: Warehouse Renovation (Port Harcourt Port) - Completed
        case3, created3 = Case.objects.update_or_create(
            case_number="NPA/PROC/2024/0234",
            defaults={
                "title": "Warehouse Renovation (Port Harcourt Port)",
                "description": "Complete renovation of warehouse facilities at Port Harcourt Port",
                "case_type": Case.CaseType.PROJECT,
                "status": Case.Status.CLOSED,
                "priority": Correspondence.Priority.MEDIUM,
                "division": engineering_division,
                "department": procurement_department,
                "owning_office": engineering_office,
                "current_office": engineering_office,
                "created_by": engineering_user,
                "assigned_to": engineering_user,
                "tags": ["warehouse", "renovation", "port-harcourt"],
                "metadata": {
                    "award_date": "2024-08-10",
                    "contractor": "BuildTech Solutions Ltd",
                    "contract_value": 950000000,
                    "procurement_ref": "NPA/PROC/CON/089",
                },
                "closed_at": timezone.now() - timedelta(days=30),
            },
        )

        if created3:
            # All forms completed for this closed case
            completion_doc3, _ = Document.objects.update_or_create(
                reference_number="NPA/FORM/COMP/2024/001",
                defaults={
                    "title": "Project Completion Validation Form - Warehouse Renovation",
                    "description": "Completion validation form for warehouse renovation project",
                    "document_type": Document.DocumentType.FORM,
                    "status": Document.DocumentStatus.PUBLISHED,
                    "sensitivity": Document.Sensitivity.INTERNAL,
                    "author": engineering_user,
                    "division": engineering_division,
                    "tags": ["form", "completion"],
                },
            )
            completion_form_doc3, _ = FormDocument.objects.update_or_create(
                document=completion_doc3,
                defaults={
                    "template": completion_form,
                    "form_data": {
                        "to": "General Manager, Audit",
                        "from_field": "General Manager, Engineering",
                        "subject": "Project Monitoring Report - Warehouse Renovation",
                        "project": "Warehouse Renovation",
                        "date": "2024-11-15",
                        "our_ref": "NPA/ENG/PMR/2024/018",
                        "location": "Tin Can Island Port",
                        "contractor_name": "XYZ Construction Ltd",
                        "contract_sum": 950000000,
                        "award_ref": "NPA/PROC/CON/088",
                        "project_manager": self._staff_name(engineering_user),
                        "attach_boq": True,
                        "check_boq_extent": True,
                        "review_unit_price": True,
                        "attach_working_papers": True,
                        "comments": "Works completed to specification.",
                        "observation": "No outstanding defects noted.",
                        "recommendation": "Clear for final payment.",
                    },
                    "status": FormDocument.FormStatus.COMPLETED,
                },
            )
            CaseFormLink.objects.get_or_create(case=case3, form_document=completion_form_doc3)

            audit_doc3, _ = Document.objects.update_or_create(
                reference_number="NPA/FORM/AUDIT/2024/001",
                defaults={
                    "title": "Audit Monitoring & Clearance Form - Warehouse Renovation",
                    "description": "Audit monitoring and clearance form for warehouse renovation project",
                    "document_type": Document.DocumentType.FORM,
                    "status": Document.DocumentStatus.PUBLISHED,
                    "sensitivity": Document.Sensitivity.INTERNAL,
                    "author": audit_user,
                    "division": audit_division,
                    "tags": ["form", "audit"],
                },
            )
            audit_form_doc3, _ = FormDocument.objects.update_or_create(
                document=audit_doc3,
                defaults={
                    "template": audit_form,
                    "form_data": {
                        "date": "2024-10-05",
                        "location": "Tin Can Island Port",
                        "contractor_name": "XYZ Construction Ltd",
                        "contractor_address": "Lagos, Nigeria",
                        "award_ref": "NPA/PROC/CON/088",
                        "vehicle_reg": "ABC-901-XY",
                        "items": [
                            {
                                "sn": 1,
                                "qty": 12,
                                "description": "Roofing sheets",
                                "unit_price": 45000,
                                "amount": 540000,
                            }
                        ],
                        "sub_total": 540000,
                        "vat": 40500,
                        "grand_total": 580500,
                        "supplier_name": "XYZ Construction Ltd",
                        "supplier_date": "2024-10-05",
                    },
                    "status": FormDocument.FormStatus.COMPLETED,
                },
            )
            CaseFormLink.objects.get_or_create(case=case3, form_document=audit_form_doc3)
            
            # Add document version for case3 audit form
            audit_form_html3 = f"""
            <div style="font-family: Arial, sans-serif; padding: 40px; max-width: 900px; margin: 0 auto;">
                <h1 style="text-align: center; color: #1a1a1a; border-bottom: 3px solid #dc2626; padding-bottom: 20px;">
                    AUDIT MONITORING & CLEARANCE FORM
                </h1>
                <p style="text-align: center; color: #666; margin-top: 10px;">
                    Case: {case3.case_number} - {case3.title}
                </p>
                
                <div style="margin-top: 40px;">
                    <h3 style="color: #dc2626; border-bottom: 2px solid #e5e7eb; padding-bottom: 10px;">1. Contract Award Compliance Verified?</h3>
                    <p style="font-size: 16px; margin: 15px 0;">
                        <strong>Answer:</strong> Yes ✓
                    </p>
                </div>
                
                <div style="margin-top: 30px;">
                    <h3 style="color: #dc2626; border-bottom: 2px solid #e5e7eb; padding-bottom: 10px;">2. Procurement Process Reviewed?</h3>
                    <p style="font-size: 16px; margin: 15px 0;">
                        <strong>Answer:</strong> Yes ✓
                    </p>
                </div>
                
                <div style="margin-top: 30px;">
                    <h3 style="color: #dc2626; border-bottom: 2px solid #e5e7eb; padding-bottom: 10px;">3. User Department Completion Acknowledgment Attached?</h3>
                    <p style="font-size: 16px; margin: 15px 0;">
                        <strong>Answer:</strong> Yes ✓
                    </p>
                </div>
                
                <div style="margin-top: 30px;">
                    <h3 style="color: #dc2626; border-bottom: 2px solid #e5e7eb; padding-bottom: 10px;">4. Procurement Monitoring Officer Confirmation?</h3>
                    <p style="font-size: 16px; margin: 15px 0;">
                        <strong>Answer:</strong> Yes ✓
                    </p>
                </div>
                
                <div style="margin-top: 30px;">
                    <h3 style="color: #dc2626; border-bottom: 2px solid #e5e7eb; padding-bottom: 10px;">5. Any Audit Observations?</h3>
                    <p style="font-size: 16px; margin: 15px 0;">
                        <strong>Answer:</strong> None ✓
                    </p>
                </div>
                
                <div style="margin-top: 30px;">
                    <h3 style="color: #dc2626; border-bottom: 2px solid #e5e7eb; padding-bottom: 10px;">6. Risk Level</h3>
                    <p style="font-size: 16px; margin: 15px 0;">
                        <strong>Answer:</strong> Low
                    </p>
                </div>
                
                <div style="margin-top: 30px; padding: 20px; background: #dcfce7; border-left: 4px solid #22c55e;">
                    <h3 style="margin-top: 0; color: #1a1a1a;">AUDIT RECOMMENDATION</h3>
                    <p style="font-size: 18px; font-weight: bold; color: #16a34a;">
                        ✓ Clear for Payment
                    </p>
                </div>
                
                <div style="margin-top: 40px; padding: 25px; background: #f5f5f5; border: 1px solid #ddd;">
                    <h3 style="margin-top: 0;">APPROVALS</h3>
                    <p><strong>Audit Officer:</strong> {self._staff_name(audit_user)}</p>
                    <p><strong>GM Audit:</strong> {self._staff_name(audit_user)} ✓</p>
                </div>
            </div>
            """
            DocumentVersion.objects.update_or_create(
                document=audit_doc3,
                version_number=1,
                defaults={
                    "file_name": "Audit-Monitoring-Clearance-Form-Warehouse-Renovation.html",
                    "file_type": "text/html",
                    "file_size": len(audit_form_html3.encode('utf-8')),
                    "file_url": "",
                    "content_html": audit_form_html3,
                    "content_text": "AUDIT MONITORING & CLEARANCE FORM - Warehouse Renovation. All compliance checks verified. Risk Level: Low. Recommendation: Clear for Payment. Approved by GM Audit.",
                    "summary": "Audit monitoring and clearance form - approved",
                    "uploaded_by": audit_user,
                    "notes": "Audit clearance form - Warehouse Renovation",
                },
            )

            payment_doc3, _ = Document.objects.update_or_create(
                reference_number="NPA/FORM/PAY/2024/001",
                defaults={
                    "title": "Payment Certification Form - Warehouse Renovation",
                    "description": "Payment certification form for warehouse renovation project",
                    "document_type": Document.DocumentType.FORM,
                    "status": Document.DocumentStatus.PUBLISHED,
                    "sensitivity": Document.Sensitivity.INTERNAL,
                    "author": finance_user,
                    "division": finance_division,
                    "tags": ["form", "payment"],
                },
            )
            payment_form_doc3, _ = FormDocument.objects.update_or_create(
                document=payment_doc3,
                defaults={
                    "template": payment_form,
                    "form_data": {
                        "to": "General Manager, Finance",
                        "from": "GENERAL MANAGER AUDIT, HQ.",
                        "date": "2024-11-20",
                        "ref": "HQ/GMA/OP/A.13/001",
                        "subject": "AUDIT QUERY - BILLS FOR CERTIFICATION",
                        "payee": "XYZ Construction Ltd",
                        "pv_no": "PV/2024/118",
                        "pv_date": "2024-11-18",
                        "amount_naira": "950000000",
                        "amount_kobo": "00",
                        "reasons": "All documentation verified. Recommended for payment.",
                    },
                    "status": FormDocument.FormStatus.COMPLETED,
                },
            )
            CaseFormLink.objects.get_or_create(case=case3, form_document=payment_form_doc3)

            self.stdout.write(
                self.style.SUCCESS(f'Created project case: {case3.case_number} - {case3.title}')
            )

        total_cases = Case.objects.count()
        self.stdout.write(
            self.style.SUCCESS(f'Project cases ensured. Total cases: {total_cases}')
        )
    def _ensure_support_content(self, users: dict[str, User | None]):
        HelpGuide.objects.update_or_create(
            slug="dms-overview",
            defaults={
                "title": "Understanding the Document Management Workspace",
                "category": "dms",
                "audience": "All Staff",
                "summary": "Learn how to create, search, and collaborate on documents.",
                "content": "## Creating Documents\nUse the New Document button...",
                "tags": ["documents", "collaboration"],
            },
        )

        FaqEntry.objects.update_or_create(
            question="How do I request access to a sensitive document?",
            defaults={
                "answer": "Submit a support ticket with document reference.",
                "category": "dms",
                "order": 1,
                "tags": ["access", "permissions"],
            },
        )

        support_author = users.get("gmict")
        if support_author:
            SupportTicket.objects.update_or_create(
                subject="Can we enable dark mode for the ECM portal?",
                created_by=support_author,
                defaults={
                    "description": "Requesting dark theme availability across correspondence module.",
                    "priority": SupportTicket.Priority.MEDIUM,
                    "status": SupportTicket.Status.OPEN,
                    "assigned_to": None,
                },
            )

        self.stdout.write(self.style.SUCCESS("Support content ensured."))
    def _ensure_workflows(self, users: dict[str, User], correspondence_items):
        """
        Create workflow templates following NPA organizational hierarchy:

        📊 DIRECTORATE (4)
           └─ 🏢 ED/MD Office (4)
           └─ 📂 DIVISION (28)
                └─ 👔 GM Office (28)
                └─ 📄 DEPARTMENT (57)
                     └─ 👤 AGM Office (57)
                     └─ 👥 Officers & Staff
        """
        md_user = users.get("md")

        # Keep a tight catalog: segment templates that are already covered by a
        # full chain (directorate / executive / parallel / FYI) are omitted.
        WORKFLOW_TEMPLATES = [
            {
                "slug": "upward-approval-full",
                "name": "Standard Upward Approval (Full Chain)",
                "description": "Full approval chain from Officer up to MD. Use for high-priority items requiring MD attention.",
                "steps": [
                    {"order": 1, "title": "AGM Review", "required_role": "Assistant General Manager", "required_grade_level": "MSS2"},
                    {"order": 2, "title": "GM Approval", "required_role": "General Manager", "required_grade_level": "MSS1"},
                    {"order": 3, "title": "ED Approval", "required_role": "Executive Director", "required_grade_level": "EDCS"},
                    {"order": 4, "title": "MD Final Approval", "required_role": "Managing Director", "required_grade_level": "MDCS"},
                ],
            },
            {
                "slug": "departmental-approval",
                "name": "Departmental Review (AGM → GM → MD)",
                "description": "Departmental review chain. The GM reviews; the MD records the approval.",
                "steps": [
                    {"order": 1, "title": "AGM Review", "required_role": "Assistant General Manager", "required_grade_level": "MSS2"},
                    {"order": 2, "title": "GM Review", "required_role": "General Manager", "required_grade_level": "MSS1"},
                    {"order": 3, "title": "MD Approval", "required_role": "Managing Director", "required_grade_level": "MDCS"},
                ],
            },
            {
                "slug": "downward-assignment",
                "name": "Downward Assignment (Full Chain)",
                "description": "Assignment flow from MD down to AGM level.",
                "steps": [
                    {"order": 1, "title": "MD Assignment", "required_role": "Managing Director", "required_grade_level": "MDCS"},
                    {"order": 2, "title": "ED Assignment", "required_role": "Executive Director", "required_grade_level": "EDCS"},
                    {"order": 3, "title": "GM Assignment", "required_role": "General Manager", "required_grade_level": "MSS1"},
                    {"order": 4, "title": "AGM Treatment", "required_role": "Assistant General Manager", "required_grade_level": "MSS2"},
                ],
            },
            {
                "slug": "urgent-md-action",
                "name": "Urgent MD Action",
                "description": "Direct to MD for immediate attention. Bypasses intermediate levels.",
                "steps": [
                    {"order": 1, "title": "MD Review & Action", "required_role": "Managing Director", "required_grade_level": "MDCS"},
                ],
            },
            {
                "slug": "md-directorate-approval",
                "name": "MD Directorate Approval (AGM → GM → MD)",
                "description": "For divisions under MD Directorate (ICT, Legal, Audit, etc.). Skips ED level since GM reports directly to MD.",
                "steps": [
                    {"order": 1, "title": "AGM Review", "required_role": "Assistant General Manager", "required_grade_level": "MSS2"},
                    {"order": 2, "title": "GM Approval", "required_role": "General Manager", "required_grade_level": "MSS1"},
                    {"order": 3, "title": "MD Approval", "required_role": "Managing Director", "required_grade_level": "MDCS"},
                ],
            },
            {
                "slug": "md-directorate-assignment",
                "name": "MD Directorate Assignment (MD → GM → AGM)",
                "description": "Downward assignment for MD Directorate. MD assigns directly to GM.",
                "steps": [
                    {"order": 1, "title": "MD Assignment", "required_role": "Managing Director", "required_grade_level": "MDCS"},
                    {"order": 2, "title": "GM Assignment", "required_role": "General Manager", "required_grade_level": "MSS1"},
                    {"order": 3, "title": "AGM Treatment", "required_role": "Assistant General Manager", "required_grade_level": "MSS2"},
                ],
            },
        ]

        RETIRED_WORKFLOW_SLUGS = (
            "directorate-approval",
            "executive-approval",
            "parallel-review",
            "for-information-only",
        )
        retired, _ = WorkflowTemplate.objects.filter(slug__in=RETIRED_WORKFLOW_SLUGS).delete()
        if retired:
            self.stdout.write(f"  Retired overlapping workflow templates ({retired} rows)")

        # Create or update each workflow template
        for wf_data in WORKFLOW_TEMPLATES:
            template, created = WorkflowTemplate.objects.update_or_create(
                slug=wf_data["slug"],
                defaults={
                    "name": wf_data["name"],
                    "description": wf_data["description"],
                    "applies_to": WorkflowTemplate.AppliesTo.CORRESPONDENCE,
                    "is_active": True,
                    "created_by": md_user,
                },
            )

            # Create or update steps
            for step_data in wf_data["steps"]:
                WorkflowStep.objects.update_or_create(
                    template=template,
                    order=step_data["order"],
                    defaults={
                        "title": step_data["title"],
                        "required_role": step_data.get("required_role", ""),
                        "required_grade_level": step_data.get("required_grade_level", ""),
                        "requires_all_assistants": step_data.get("requires_all_assistants", False),
                    },
                )

            action = "Created" if created else "Updated"
            self.stdout.write(f"  {action}: {wf_data['name']} ({len(wf_data['steps'])} steps)")

        # Create a sample approval task using MD Directorate workflow
        md_template = WorkflowTemplate.objects.filter(slug="md-directorate-approval").first()
        if md_template and correspondence_items.get("primary") and md_user:
            step1 = md_template.steps.first()
            task, _ = ApprovalTask.objects.update_or_create(
                template=md_template,
                step=step1,
                correspondence=correspondence_items["primary"],
                assignee=md_user,
                defaults={
                    "status": ApprovalTask.Status.IN_PROGRESS,
                    "remarks": "Sample task for demonstration",
                },
            )

            TaskAction.objects.update_or_create(
                task=task,
                action=TaskAction.Action.ASSIGNED,
                defaults={
                    "actor": users.get("gmict"),
                    "notes": "Task created and assigned",
                },
            )

        self.stdout.write(self.style.SUCCESS(f"Workflow templates ensured: {len(WORKFLOW_TEMPLATES)} templates"))

    @staticmethod
    def _nominal_roll_office_users(offices: dict[str, Office]) -> dict[str, User]:
        """Return real nominal-roll principals for offices declared in org data."""
        users = {}
        for code, office in offices.items():
            if code != office.code:
                continue
            membership = (
                OfficeMembership.objects.filter(
                    office=office,
                    is_active=True,
                    assignment_role=OfficeMembership.AssignmentRole.PRINCIPAL,
                    user__is_active=True,
                    user__is_superuser=False,
                    user__employee_id__isnull=False,
                )
                .exclude(user__employee_id="")
                .select_related("user")
                .order_by("user__username")
                .first()
            )
            if membership:
                users[code] = membership.user
        return users

    @staticmethod
    def _staff_name(user: User | None) -> str:
        return (user.get_full_name() or user.username) if user else ""

    @staticmethod
    def _demo_authors(office_users: dict[str, User]) -> dict[str, User | None]:
        """Map sample roles only to real staff already assigned to named offices."""
        return {
            "md": office_users.get("OFF_MD"),
            "edfa": office_users.get("OFF_DIR_EDFA"),
            "gmict": office_users.get("OFF_DIV_ICT"),
            "engineering_gm": office_users.get("OFF_DIV_ENGINEERING"),
            "audit_gm": office_users.get("OFF_DIV_AUDIT"),
            "finance_gm": office_users.get("OFF_DIV_FINANCE"),
        }

    def _assign_org_leadership(self, data, directorates, divisions, departments, office_users):
        declared_offices = data.get("OFFICES", [])
        def assign(unit_data, units, field, office_data):
            unit = units.get(unit_data["id"])
            if unit:
                user = office_users.get(office_data["code"]) if office_data else None
                setattr(unit, field, user)
                unit.save(update_fields=[field])

        for directorate_data in data.get("DIRECTORATES", []):
            office_data = next(
                (
                    office for office in declared_offices
                    if office.get("directorateId") == directorate_data["id"]
                    and not office.get("divisionId")
                    and not office.get("departmentId")
                ),
                None,
            )
            assign(directorate_data, directorates, "executive_director", office_data)

        for division_data in data.get("DIVISIONS", []):
            office_data = next(
                (
                    office for office in declared_offices
                    if office.get("divisionId") == division_data["id"]
                    and not office.get("departmentId")
                ),
                None,
            )
            assign(division_data, divisions, "general_manager", office_data)

        for department_data in data.get("DEPARTMENTS", []):
            office_data = next(
                (
                    office for office in declared_offices
                    if office.get("departmentId") == department_data["id"]
                ),
                None,
            )
            assign(department_data, departments, "head_of_department", office_data)

    def _ensure_drm_policies(self):
        self.stdout.write(self.style.MIGRATE_HEADING("Ensuring DRM policies"))

        # Names must match dms.drm.SENSITIVITY_DEFAULT_POLICY_NAMES for inherit.
        policies_data = [
            {
                "name": "Confidential — View Only",
                "description": "Default for Confidential classification. View-only; download and print disabled. Watermark applied.",
                "allow_download": False,
                "allow_print": False,
                "allow_external_share": False,
                "view_only": True,
                "watermark_text": "CONFIDENTIAL",
                "expires_after_days": None,
            },
            {
                "name": "Restricted — View Only",
                "description": "Optional explicit policy. Restricted classification inherits Strictly Confidential — Time-Limited by default.",
                "allow_download": False,
                "allow_print": False,
                "allow_external_share": False,
                "view_only": True,
                "watermark_text": "RESTRICTED",
                "expires_after_days": None,
            },
            {
                "name": "Internal — Download Allowed",
                "description": "Default for Internal classification. Download and print allowed; PDFs/previews watermarked.",
                "allow_download": True,
                "allow_print": True,
                "allow_external_share": False,
                "view_only": False,
                "watermark_text": "INTERNAL USE ONLY",
                "expires_after_days": None,
            },
            {
                "name": "External Sharing — Controlled",
                "description": "Controlled release. Download and print allowed; external sharing blocked. Watermarked. Expires after 180 days.",
                "allow_download": True,
                "allow_print": True,
                "allow_external_share": False,
                "view_only": False,
                "watermark_text": "CONTROLLED",
                "expires_after_days": 180,
            },
            {
                "name": "Strictly Confidential — Time-Limited",
                "description": "Default for Restricted classification. View-only, watermarked, expires after 30 days. After expiry, only the author and superadmin can view.",
                "allow_download": False,
                "allow_print": False,
                "allow_external_share": False,
                "view_only": True,
                "watermark_text": "STRICTLY CONFIDENTIAL",
                "expires_after_days": 30,
            },
            {
                "name": "Public Record",
                "description": "Default for Public classification. No restrictions. Full download, print, and external sharing permitted.",
                "allow_download": True,
                "allow_print": True,
                "allow_external_share": True,
                "view_only": False,
                "watermark_text": "",
                "expires_after_days": None,
            },
        ]

        for data in policies_data:
            DocumentRightsPolicy.objects.update_or_create(
                name=data["name"],
                defaults=data,
            )

        self.stdout.write(self.style.SUCCESS(f"{len(policies_data)} DRM policies ensured."))

    def _ensure_case_templates(self):
        """Seed default case templates."""
        self.stdout.write(self.style.MIGRATE_HEADING("Ensuring case templates"))
        templates = [
            {
                "name": "General Complaint",
                "slug": "general-complaint",
                "description": "Template for handling general complaints from the public or stakeholders.",
                "case_type": "complaint",
                "default_priority": "high",
                "structure": {
                    "default_fields": {
                        "title": "Complaint: ",
                        "description": "",
                        "tags": ["complaint"],
                        "metadata": {"source": "public"},
                    }
                },
            },
            {
                "name": "FOIA Request",
                "slug": "foia-request",
                "description": "Template for processing Freedom of Information Act requests.",
                "case_type": "request",
                "default_priority": "high",
                "structure": {
                    "default_fields": {
                        "title": "FOIA Request: ",
                        "description": "",
                        "tags": ["foia", "public-records"],
                        "metadata": {"category": "public-records"},
                    }
                },
            },
            {
                "name": "Audit Investigation",
                "slug": "audit-investigation",
                "description": "Template for internal audit investigations.",
                "case_type": "audit",
                "default_priority": "medium",
                "structure": {
                    "default_fields": {
                        "title": "Audit: ",
                        "description": "",
                        "tags": ["audit", "compliance"],
                        "metadata": {"audit_type": "internal"},
                    }
                },
            },
            {
                "name": "Procurement Review",
                "slug": "procurement-review",
                "description": "Template for procurement and contract review cases.",
                "case_type": "project",
                "default_priority": "medium",
                "structure": {
                    "default_fields": {
                        "title": "Procurement: ",
                        "description": "",
                        "tags": ["procurement", "contract"],
                        "metadata": {"category": "procurement"},
                    }
                },
            },
            {
                "name": "Legal Inquiry",
                "slug": "legal-inquiry",
                "description": "Template for handling legal inquiries and requests for legal opinion.",
                "case_type": "legal",
                "default_priority": "high",
                "structure": {
                    "default_fields": {
                        "title": "Legal Inquiry: ",
                        "description": "",
                        "tags": ["legal"],
                        "metadata": {"category": "legal-opinion"},
                    }
                },
            },
            {
                "name": "HR Grievance",
                "slug": "hr-grievance",
                "description": "Template for handling employee grievances and workplace complaints. Captures complainant details, nature of grievance, evidence, and resolution steps.",
                "case_type": "complaint",
                "default_priority": "high",
                "structure": {
                    "default_fields": {
                        "title": "HR Grievance: ",
                        "description": "",
                        "tags": ["hr", "grievance", "employee"],
                        "metadata": {"category": "hr"},
                    }
                },
            },
            {
                "name": "Public Enquiry",
                "slug": "public-enquiry",
                "description": "Template for general public enquiries and information requests not covered by FOIA. Captures enquirer contact details, questions, and response tracking.",
                "case_type": "request",
                "default_priority": "medium",
                "structure": {
                    "default_fields": {
                        "title": "Enquiry: ",
                        "description": "",
                        "tags": ["public", "enquiry"],
                        "metadata": {"source": "public"},
                    }
                },
            },
            {
                "name": "Safety Incident Report",
                "slug": "safety-incident-report",
                "description": "Template for reporting workplace safety incidents and near-misses. Tracks incident type, location, injuries, root cause, and corrective actions.",
                "case_type": "audit",
                "default_priority": "urgent",
                "structure": {
                    "default_fields": {
                        "title": "Safety Incident: ",
                        "description": "",
                        "tags": ["safety", "incident", "hse"],
                        "metadata": {"incident_type": "safety"},
                    }
                },
            },
            {
                "name": "Contract Renewal",
                "slug": "contract-renewal",
                "description": "Template for managing contract renewal processes. Tracks current contract details, vendor performance, renewal terms, and approval workflow.",
                "case_type": "project",
                "default_priority": "medium",
                "structure": {
                    "default_fields": {
                        "title": "Contract Renewal: ",
                        "description": "",
                        "tags": ["contract", "renewal", "procurement"],
                        "metadata": {"category": "procurement"},
                    }
                },
            },
            {
                "name": "Policy Amendment Request",
                "slug": "policy-amendment-request",
                "description": "Template for proposing amendments to NPA policies and procedures. Captures policy reference, proposed change, rationale, and stakeholder review.",
                "case_type": "request",
                "default_priority": "medium",
                "structure": {
                    "default_fields": {
                        "title": "Policy Amendment: ",
                        "description": "",
                        "tags": ["policy", "amendment", "governance"],
                        "metadata": {"category": "governance"},
                    }
                },
            },
            {
                "name": "IT Service Request",
                "slug": "it-service-request",
                "description": "Template for IT support requests including hardware provisioning, software access, system access, and infrastructure changes.",
                "case_type": "general",
                "default_priority": "medium",
                "structure": {
                    "default_fields": {
                        "title": "IT Request: ",
                        "description": "",
                        "tags": ["it", "service-request", "support"],
                        "metadata": {"category": "it"},
                    }
                },
            },
            {
                "name": "Stakeholder Engagement",
                "slug": "stakeholder-engagement",
                "description": "Template for planning and tracking stakeholder engagement activities including meetings, consultations, and feedback collection.",
                "case_type": "project",
                "default_priority": "low",
                "structure": {
                    "default_fields": {
                        "title": "Engagement: ",
                        "description": "",
                        "tags": ["stakeholder", "engagement", "communications"],
                        "metadata": {"category": "communications"},
                    }
                },
            },
            {
                "name": "Disciplinary Matter",
                "slug": "disciplinary-matter",
                "description": "Template for handling employee disciplinary proceedings. Tracks allegations, evidence, hearing details, and outcomes with confidentiality controls.",
                "case_type": "legal",
                "default_priority": "urgent",
                "structure": {
                    "default_fields": {
                        "title": "Disciplinary: ",
                        "description": "",
                        "tags": ["disciplinary", "hr", "legal", "confidential"],
                        "metadata": {"sensitivity": "confidential"},
                    }
                },
            },
            {
                "name": "Project Initiation",
                "slug": "project-initiation",
                "description": "Template for initiating new projects. Captures project charter, objectives, scope, stakeholders, budget, timeline, and risk assessment.",
                "case_type": "project",
                "default_priority": "medium",
                "structure": {
                    "default_fields": {
                        "title": "Project: ",
                        "description": "",
                        "tags": ["project", "initiation", "charter"],
                        "metadata": {"category": "project-management"},
                    }
                },
            },
            {
                "name": "Travel Authorization",
                "slug": "travel-authorization",
                "description": "Template for staff travel authorization requests. Captures destination, dates, purpose, estimated costs, and supervisor approval.",
                "case_type": "general",
                "default_priority": "low",
                "structure": {
                    "default_fields": {
                        "title": "Travel Authorization: ",
                        "description": "",
                        "tags": ["travel", "authorization", "staff"],
                        "metadata": {"category": "travel"},
                    }
                },
            },
            {
                "name": "Contract Agreement",
                "slug": "contract-agreement",
                "description": "Template for drafting and reviewing contract agreements with vendors, partners, and service providers. Tracks terms, review cycle, and legal approval.",
                "case_type": "legal",
                "default_priority": "medium",
                "structure": {
                    "default_fields": {
                        "title": "Contract Agreement: ",
                        "description": "",
                        "tags": ["contract", "legal", "agreement"],
                        "metadata": {"category": "legal"},
                    }
                },
            },
            {
                "name": "Budget Request",
                "slug": "budget-request",
                "description": "Template for departmental budget requests and reallocations. Captures fiscal year, cost centre, line items, justification, and approval chain.",
                "case_type": "general",
                "default_priority": "medium",
                "structure": {
                    "default_fields": {
                        "title": "Budget Request: ",
                        "description": "",
                        "tags": ["budget", "finance", "request"],
                        "metadata": {"category": "finance"},
                    }
                },
            },
            {
                "name": "Board Resolution",
                "slug": "board-resolution",
                "description": "Template for drafting board resolutions. Captures resolution number, subject, preamble, operative clauses, and voting record.",
                "case_type": "legal",
                "default_priority": "high",
                "structure": {
                    "default_fields": {
                        "title": "Board Resolution: ",
                        "description": "",
                        "tags": ["board", "resolution", "governance"],
                        "metadata": {"category": "governance"},
                    }
                },
            },
            {
                "name": "Incident Response",
                "slug": "incident-response",
                "description": "Template for responding to security breaches, system outages, and operational incidents. Tracks detection, containment, eradication, recovery, and lessons learned.",
                "case_type": "general",
                "default_priority": "urgent",
                "structure": {
                    "default_fields": {
                        "title": "Incident: ",
                        "description": "",
                        "tags": ["incident", "security", "response"],
                        "metadata": {"category": "security"},
                    }
                },
            },
            {
                "name": "Training Needs Assessment",
                "slug": "training-needs-assessment",
                "description": "Template for identifying and planning staff training and development needs. Captures skill gaps, proposed training, budget, and priority level.",
                "case_type": "general",
                "default_priority": "low",
                "structure": {
                    "default_fields": {
                        "title": "Training Needs: ",
                        "description": "",
                        "tags": ["training", "hr", "development"],
                        "metadata": {"category": "hr"},
                    }
                },
            },
        ]
        for data in templates:
            obj, created = CaseTemplate.objects.get_or_create(
                slug=data["slug"],
                defaults={
                    "name": data["name"],
                    "description": data["description"],
                    "case_type": data["case_type"],
                    "default_priority": data["default_priority"],
                    "structure": data["structure"],
                    "is_active": True,
                    "created_by": None,
                },
            )
            self.stdout.write(f"  {'Created' if created else 'Already exists'}: {obj.name}")

    def _ensure_correspondence_templates(self):
        """Ensure NPA memo templates match Memo Headers.docx (Verdana 20pt/12pt)."""
        self.stdout.write(self.style.MIGRATE_HEADING("Ensuring correspondence templates"))
        from correspondence.models import CorrespondenceTemplate

        # Keep in sync with correspondence.migrations.0074_memo_templates_spaced_headers
        # Memo headers are spaced paragraphs (non-breaking gaps), not a table, so
        # the author can edit the Date/Ref spacing directly.
        gap = "\u00a0" * 16
        dept_html = f"""<p style="text-align: center; margin: 0; line-height: 1.07;"><strong><span style="font-size: 20pt; font-family: Verdana, Geneva, sans-serif;">NIGERIAN PORTS AUTHORITY</span></strong></p>
<p style="text-align: center; margin: 0; line-height: 1.07;"><strong><span style="font-size: 12pt; font-family: Verdana, Geneva, sans-serif;">{{{{division.name}}}}</span></strong></p>
<p style="text-align: center; margin: 0; line-height: 1.07;"><strong><span style="font-size: 12pt; font-family: Verdana, Geneva, sans-serif;">{{{{department.name}}}}</span></strong></p>
<p style="text-align: center; margin: 0 0 12pt 0; line-height: 1.07;"><strong><span style="font-size: 12pt; font-family: Verdana, Geneva, sans-serif;">Departmental Memorandum</span></strong></p>
<p style="margin: 0 0 2pt 0; line-height: 1.07; font-family: Verdana, Geneva, sans-serif; font-size: 12pt;"><strong>To:</strong> {{{{recipient.name}}}}{gap}<strong>Date:</strong> {{{{date.today}}}}</p>
<p style="margin: 0 0 12pt 0; line-height: 1.07; font-family: Verdana, Geneva, sans-serif; font-size: 12pt;"><strong>From:</strong> {{{{sender.name}}}}{gap}<strong>Ref.:</strong> {{{{document.reference}}}}</p>
<p style="margin: 12pt 0 0 0; text-align: justify; line-height: 1.15;"><strong><span style="font-size: 12pt; font-family: Verdana, Geneva, sans-serif;">RE: {{{{document.title}}}}</span></strong></p>
<p style="margin: 6pt 0 0 0; text-align: justify; line-height: 1.15;"><strong><span style="font-size: 12pt; font-family: Verdana, Geneva, sans-serif;">- [SUBTITLE]</span></strong></p>
<p style="margin: 12pt 0 0 0; line-height: 1.15;"><span style="font-size: 12pt; font-family: Verdana, Geneva, sans-serif;">[Insert body content here]</span></p>"""
        dept_text = """NIGERIAN PORTS AUTHORITY
{{division.name}}
{{department.name}}
Departmental Memorandum

To: {{recipient.name}}\t\tDate: {{date.today}}
From: {{sender.name}}\t\tRef.: {{document.reference}}

RE: {{document.title}}

- [SUBTITLE]

[Insert body content here]"""

        internal_html = f"""<p style="text-align: center; margin: 0; line-height: 1.07;"><strong><span style="font-size: 20pt; font-family: Verdana, Geneva, sans-serif;">NIGERIAN PORTS AUTHORITY</span></strong></p>
<p style="text-align: center; margin: 0; line-height: 1.07;"><strong><span style="font-size: 12pt; font-family: Verdana, Geneva, sans-serif;">{{{{division.name}}}}</span></strong></p>
<p style="text-align: center; margin: 0 0 12pt 0; line-height: 1.07;"><strong><span style="font-size: 12pt; font-family: Verdana, Geneva, sans-serif;">Internal Memorandum</span></strong></p>
<p style="margin: 0 0 2pt 0; line-height: 1.07; font-family: Verdana, Geneva, sans-serif; font-size: 12pt;"><strong>To:</strong> {{{{recipient.name}}}}{gap}<strong>Date:</strong> {{{{date.today}}}}</p>
<p style="margin: 0 0 12pt 0; line-height: 1.07; font-family: Verdana, Geneva, sans-serif; font-size: 12pt;"><strong>From:</strong> {{{{sender.name}}}}{gap}<strong>Ref.:</strong> {{{{document.reference}}}}</p>
<p style="margin: 12pt 0 0 0; text-align: justify; line-height: 1.15;"><strong><span style="font-size: 12pt; font-family: Verdana, Geneva, sans-serif;">RE: {{{{document.title}}}}</span></strong></p>
<p style="margin: 6pt 0 0 0; text-align: justify; line-height: 1.15;"><strong><span style="font-size: 12pt; font-family: Verdana, Geneva, sans-serif;">- [SUBTITLE]</span></strong></p>
<p style="margin: 12pt 0 0 0; line-height: 1.15;"><span style="font-size: 12pt; font-family: Verdana, Geneva, sans-serif;">[Insert body content here]</span></p>"""
        internal_text = """NIGERIAN PORTS AUTHORITY
{{division.name}}
Internal Memorandum

To: {{recipient.name}}\t\tDate: {{date.today}}
From: {{sender.name}}\t\tRef.: {{document.reference}}

RE: {{document.title}}

- [SUBTITLE]

[Insert body content here]"""

        removed, _ = CorrespondenceTemplate.objects.filter(title="NPA Referral Letter").delete()
        if removed:
            self.stdout.write(f"  Removed: NPA Referral Letter ({removed})")

        for title, html, text, description in [
            (
                "NPA Departmental Memorandum",
                dept_html,
                dept_text,
                "Standard template for inter-departmental correspondence within NPA divisions.",
            ),
            (
                "NPA Internal Memorandum",
                internal_html,
                internal_text,
                "Standard template for internal correspondence within NPA divisions.",
            ),
        ]:
            obj, created = CorrespondenceTemplate.objects.update_or_create(
                title=title,
                scope="organization",
                scope_id=None,
                template_type="document",
                defaults={
                    "description": description,
                    "content_html": html,
                    "content_text": text,
                    "is_active": True,
                    "is_default": title == "NPA Departmental Memorandum",
                },
            )
            self.stdout.write(f"  {'Created' if created else 'Updated'}: {title}")

    def _ensure_audit_form_templates(self):
        """Ensure the three NPA Internal Audit Division form templates."""
        self.stdout.write(self.style.MIGRATE_HEADING("Ensuring audit form templates"))
        from django.core.management import call_command
        call_command("seed_audit_forms")

    def _setup_role_permissions(self):
        """Set up default permissions for all system roles."""
        self.stdout.write(self.style.MIGRATE_HEADING("Setting up role permissions"))

        try:
            from organization.management.commands.setup_role_permissions import Command as SetupCommand
            setup_cmd = SetupCommand()
            setup_cmd.stdout = self.stdout
            setup_cmd.handle(force=True)
        except ImportError:
            self.stdout.write(self.style.WARNING("setup_role_permissions command not available; skipping."))
