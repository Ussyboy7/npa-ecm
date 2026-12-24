from types import SimpleNamespace
from unittest.mock import Mock, patch

from django.test import SimpleTestCase


class SeedCommandOptionsTests(SimpleTestCase):
    def test_seed_uses_nominal_roll_without_mock_or_skip_user_modes(self):
        from common.management.commands.seed_demo_data import Command

        parser = Command().create_parser("manage.py", "seed_demo_data")
        options = {
            option
            for action in parser._actions
            for option in action.option_strings
        }

        self.assertIn("--nominal-roll", options)
        self.assertIn("--with-demo-content", options)
        self.assertNotIn("--skip-users", options)

    def test_demo_authors_use_only_users_assigned_to_named_real_offices(self):
        from common.management.commands.seed_demo_data import Command

        md = object()
        ict_staff = object()
        authors = Command._demo_authors(
            {"OFF_MD": md, "OFF_DIV_ICT": ict_staff, "OFF_UNLISTED": object()}
        )

        self.assertIs(authors["md"], md)
        self.assertIs(authors["gmict"], ict_staff)
        self.assertIsNone(authors["edfa"])
        self.assertIsNone(authors["audit_gm"])
        self.assertNotIn("pamd", authors)

    def test_sample_documents_are_kept_without_a_matching_nominal_roll_author(self):
        from common.management.commands.seed_demo_data import Command
        from dms.models import Document, DocumentPermission, DocumentVersion

        document = object()
        with (
            patch.object(Document.objects, "update_or_create", return_value=(document, True)) as save_document,
            patch.object(DocumentVersion.objects, "update_or_create") as save_version,
            patch.object(DocumentPermission.objects, "update_or_create"),
        ):
            result = Command()._ensure_documents({}, {}, {})

        self.assertIs(result["primary"], document)
        self.assertIsNone(save_document.call_args.kwargs["defaults"]["author"])
        self.assertIsNone(save_version.call_args.kwargs["defaults"]["uploaded_by"])

    def test_sample_correspondence_is_kept_with_unmatched_people_and_offices_blank(self):
        from common.management.commands.seed_demo_data import Command
        from correspondence.models import Correspondence, CorrespondenceAttachment, CorrespondenceDistribution, Minute

        primary, secondary = object(), object()
        with (
            patch.object(
                Correspondence.objects,
                "update_or_create",
                side_effect=[(primary, True), (secondary, True)],
            ) as save_correspondence,
            patch.object(CorrespondenceAttachment.objects, "update_or_create"),
            patch.object(CorrespondenceDistribution.objects, "update_or_create"),
            patch.object(Minute.objects, "update_or_create") as save_minute,
        ):
            result = Command()._ensure_correspondence({}, {}, {}, {}, {})

        self.assertIs(result["primary"], primary)
        self.assertEqual(save_correspondence.call_count, 2)
        for call in save_correspondence.call_args_list:
            defaults = call.kwargs["defaults"]
            self.assertIsNone(defaults["created_by"])
            self.assertIsNone(defaults["current_approver"])
            self.assertIsNone(defaults["owning_office"])
            self.assertIsNone(defaults["current_office"])
        save_minute.assert_not_called()

    def test_project_case_person_fields_and_labels_are_blank_without_office_holders(self):
        from common.management.commands.seed_demo_data import Command
        from correspondence.models import (
            Case,
            CaseCorrespondenceLink,
            CaseDocumentLink,
            CaseFormLink,
            Correspondence,
        )
        from dms.models import Document, DocumentVersion, FormDocument
        from forms.models import FormTemplate

        cases = [
            SimpleNamespace(case_number=f"case-{index}", title=f"Case {index}")
            for index in range(3)
        ]
        with (
            patch.object(
                FormTemplate.objects,
                "filter",
                return_value=Mock(first=Mock(return_value=object())),
            ),
            patch.object(
                Case.objects,
                "update_or_create",
                side_effect=[(case, True) for case in cases],
            ) as save_case,
            patch.object(Case.objects, "count", return_value=3),
            patch.object(Document.objects, "update_or_create", return_value=(object(), True)) as save_document,
            patch.object(DocumentVersion.objects, "update_or_create", return_value=(object(), True)) as save_version,
            patch.object(FormDocument.objects, "update_or_create", return_value=(object(), True)) as save_form,
            patch.object(CaseDocumentLink.objects, "get_or_create", return_value=(object(), True)),
            patch.object(CaseFormLink.objects, "get_or_create", return_value=(object(), True)),
            patch.object(Correspondence.objects, "update_or_create", return_value=(object(), True)),
            patch.object(CaseCorrespondenceLink.objects, "get_or_create", return_value=(object(), True)),
        ):
            Command()._ensure_project_cases({}, {}, {}, {})

        self.assertEqual(save_case.call_count, 3)
        for call in save_case.call_args_list:
            defaults = call.kwargs["defaults"]
            self.assertIsNone(defaults["created_by"])
            self.assertIsNone(defaults["assigned_to"])
            self.assertIsNone(defaults["owning_office"])
            self.assertIsNone(defaults["current_office"])
        self.assertTrue(save_document.call_args_list)
        for call in save_document.call_args_list:
            self.assertIsNone(call.kwargs["defaults"]["author"])
        self.assertTrue(save_form.call_args_list)
        for call in save_form.call_args_list:
            self.assertEqual(call.kwargs["defaults"]["form_data"].get("project_manager", ""), "")
        self.assertTrue(save_version.call_args_list)
        for call in save_version.call_args_list:
            content = call.kwargs["defaults"].get("content_html", "")
            if "<strong>Name:</strong>" in content:
                self.assertIn("<strong>Name:</strong> <br>", content)
            self.assertNotIn("<strong>Name:</strong> None", content)
            self.assertNotIn("<strong>Audit Officer:</strong> None", content)

    def test_missing_office_holder_clears_seeded_unit_leadership(self):
        from common.management.commands.seed_demo_data import Command

        directorate = SimpleNamespace(pk=1, executive_director=object(), save=Mock())

        Command()._assign_org_leadership(
            {
                "DIRECTORATES": [{"id": "dir-ops"}],
                "DIVISIONS": [],
                "DEPARTMENTS": [],
                "OFFICES": [
                    {
                        "code": "OFF_DIR_OPS",
                        "directorateId": "dir-ops",
                        "divisionId": None,
                        "departmentId": None,
                    }
                ],
            },
            {"dir-ops": directorate},
            {},
            {},
            {},
        )

        self.assertIsNone(directorate.executive_director)
        directorate.save.assert_called_once_with(update_fields=["executive_director"])

    def test_does_not_invent_divisions_for_departments_with_missing_divisions(self):
        from common.management.commands.seed_demo_data import Command
        from organization.models import Department, Directorate, Division

        directorate = SimpleNamespace(pk=1, name="Operations", code="OPS")
        division = SimpleNamespace(pk=2)
        department = SimpleNamespace(pk=3)

        with (
            patch.object(Directorate.objects, "update_or_create", return_value=(directorate, True)),
            patch.object(Division.objects, "get_or_create", return_value=(division, True)) as get_or_create,
            patch.object(Department.objects, "update_or_create", return_value=(department, True)) as update_department,
        ):
            Command()._ensure_organization_units(
                {
                    "DIRECTORATES": [{"id": "dir-ops", "name": "Operations", "code": "OPS"}],
                    "DIVISIONS": [],
                    "DEPARTMENTS": [
                        {
                            "id": "dept-missing",
                            "name": "Unmapped Unit",
                            "code": "UNMAPPED",
                            "directorateId": "dir-ops",
                            "divisionId": "missing-division",
                        }
                    ],
                }
            )

        get_or_create.assert_not_called()
        update_department.assert_not_called()

    def test_does_not_invent_offices_missing_from_organization_data(self):
        from common.management.commands.seed_demo_data import Command
        from organization.models import Office

        directorate = SimpleNamespace(pk=1, name="Operations", code="OPS")
        division = SimpleNamespace(pk=2, name="Marine", code="MARINE", directorate_id=1, directorate=directorate)
        department = SimpleNamespace(pk=3, name="Harbours", code="HARBOURS", division_id=2, division=division)

        with (
            patch.object(Office.objects, "update_or_create") as update_or_create,
            patch.object(Office.objects, "get_or_create") as get_or_create,
            patch.object(Office.objects, "filter", return_value=Mock(first=Mock(return_value=None))),
        ):
            Command()._ensure_offices(
                {"OFFICES": []},
                {"dir-ops": directorate},
                {"div-marine": division},
                {"dept-harbours": department},
            )

        update_or_create.assert_not_called()
        get_or_create.assert_not_called()
