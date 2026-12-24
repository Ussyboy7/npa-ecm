"""Serializers for correspondence workflows."""

from __future__ import annotations

from django.urls import reverse
from rest_framework import serializers
from django.contrib.auth import get_user_model

from accounts.serializers import UserSerializer

User = get_user_model()
from organization.models import Department, Division, Directorate, Office

from .models import (
    Case,
    CaseComment,
    CaseCorrespondenceLink,
    CaseDocumentLink,
    CaseFormLink,
    CaseSLA,
    CaseTemplate,
    CaseWorkflowRule,
    Correspondence,
    CorrespondenceAccessLog,
    CorrespondenceAttachment,
    CorrespondenceDelegation,
    CorrespondenceDraft,
    CorrespondenceDistribution,
    CorrespondenceDocumentLink,
    CorrespondenceTemplate,
    Delegation,
    DispatchRecord,
    Minute,
    ParallelRoutingGroup,
    Location,
)
from .physical_serializers import PhysicalDocumentSerializer
from workflow.models import WorkflowTemplate


class CorrespondenceDocumentLinkSerializer(serializers.ModelSerializer):
    class Meta:
        model = CorrespondenceDocumentLink
        fields = ["id", "correspondence", "document", "notes", "created_at", "updated_at"]
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate(self, attrs):
        from dms.models import Document
        from .reference_utils import memo_reference_conflict

        correspondence = attrs.get("correspondence") or getattr(
            self.instance, "correspondence", None
        )
        document = attrs.get("document") or getattr(self.instance, "document", None)
        if (
            correspondence is None
            or document is None
            or document.document_type != Document.DocumentType.MEMO
            or document.role != Document.Role.PRIMARY
        ):
            return attrs

        version = document.versions.order_by("-version_number").first()
        conflict = memo_reference_conflict(
            version.content_html if version else "",
            correspondence.reference_number,
        )
        if conflict:
            raise serializers.ValidationError({"document": conflict})
        return attrs


class CorrespondenceAttachmentSerializer(serializers.ModelSerializer):
    has_file = serializers.SerializerMethodField()

    class Meta:
        model = CorrespondenceAttachment
        fields = [
            "id",
            "correspondence",
            "file_name",
            "file_type",
            "file_size",
            "file_url",
            "has_file",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "has_file", "created_at", "updated_at"]

    def get_has_file(self, obj) -> bool:
        return bool((getattr(obj, "file_url", None) or "").strip())

    def to_representation(self, instance):
        """Never expose raw /media URLs — clients must use attachment download/content APIs."""
        data = super().to_representation(instance)
        data["has_file"] = bool((getattr(instance, "file_url", None) or "").strip())
        data["file_url"] = ""
        return data


class CorrespondenceDistributionSerializer(serializers.ModelSerializer):
    directorate = serializers.PrimaryKeyRelatedField(
        queryset=Directorate.objects.all(), allow_null=True, required=False
    )
    office = serializers.PrimaryKeyRelatedField(
        queryset=Office.objects.all(), allow_null=True, required=False
    )
    division = serializers.PrimaryKeyRelatedField(queryset=Division.objects.all(), allow_null=True, required=False)
    department = serializers.PrimaryKeyRelatedField(queryset=Department.objects.all(), allow_null=True, required=False)
    user = serializers.PrimaryKeyRelatedField(
        queryset=User.objects.all(), allow_null=True, required=False
    )
    added_by = UserSerializer(read_only=True)
    directorate_name = serializers.CharField(source="directorate.name", read_only=True, allow_null=True, required=False)
    office_name = serializers.CharField(source="office.name", read_only=True, allow_null=True, required=False)
    division_name = serializers.CharField(source="division.name", read_only=True, allow_null=True, required=False)
    department_name = serializers.CharField(source="department.name", read_only=True, allow_null=True, required=False)
    user_name = serializers.SerializerMethodField()
    read_at = serializers.DateTimeField(read_only=True)
    read_by = UserSerializer(read_only=True)
    read_by_id = serializers.PrimaryKeyRelatedField(
        source="read_by",
        read_only=True,
    )
    added_by_id = serializers.PrimaryKeyRelatedField(
        source="added_by",
        queryset=CorrespondenceDistribution._meta.get_field("added_by").remote_field.model.objects.all(),
        write_only=True,
        allow_null=True,
        required=False,
    )
    minute_id = serializers.PrimaryKeyRelatedField(
        source="minute",
        queryset=CorrespondenceDistribution._meta.get_field("minute").remote_field.model.objects.all(),
        write_only=True,
        allow_null=True,
        required=False,
    )
    # Explicitly define is_active with default to ensure it's always set
    # This works better with DRF than relying on model defaults
    is_active = serializers.BooleanField(default=True, required=False)

    def get_user_name(self, obj):
        """Display name for user recipients; accounts.User has no ``name`` field."""
        if not obj.user:
            return None
        return obj.user.get_full_name() or obj.user.username

    class Meta:
        model = CorrespondenceDistribution
        fields = [
            "id",
            "correspondence",
            "recipient_type",
            "directorate",
            "office",
            "division",
            "department",
            "user",
            "added_by",
            "added_by_id",
            "minute",
            "minute_id",
            "is_active",
            "purpose",
            "directorate_name",
            "office_name",
            "division_name",
            "department_name",
            "user_name",
            "read_at",
            "read_by",
            "read_by_id",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "added_by", "created_at", "updated_at", "read_at", "read_by"]


class MinuteSerializer(serializers.ModelSerializer):
    workflow_template = serializers.PrimaryKeyRelatedField(
        queryset=WorkflowTemplate.objects.filter(
            applies_to=WorkflowTemplate.AppliesTo.CORRESPONDENCE,
        ),
        required=False,
        allow_null=True,
        write_only=True,
    )
    user = UserSerializer(read_only=True)
    user_id = serializers.PrimaryKeyRelatedField(
        source="user",
        queryset=Minute._meta.get_field("user").remote_field.model.objects.all(),
        write_only=True,
    )
    mentions = serializers.PrimaryKeyRelatedField(
        many=True,
        queryset=Minute._meta.get_field("mentions").remote_field.model.objects.all(),
        required=False,
    )

    from_office = serializers.PrimaryKeyRelatedField(read_only=True)
    from_office_id = serializers.PrimaryKeyRelatedField(
        source="from_office",
        queryset=Office.objects.all(),
        write_only=True,
        allow_null=True,
        required=False,
    )
    from_office_name = serializers.CharField(source="from_office.name", read_only=True)
    to_office = serializers.PrimaryKeyRelatedField(read_only=True)
    to_office_id = serializers.PrimaryKeyRelatedField(
        source="to_office",
        queryset=Office.objects.all(),
        write_only=True,
        allow_null=True,
        required=False,
    )
    to_office_name = serializers.CharField(source="to_office.name", read_only=True)
    to_user = serializers.PrimaryKeyRelatedField(read_only=True)
    to_user_id = serializers.PrimaryKeyRelatedField(
        source="to_user",
        queryset=Minute._meta.get_field("to_user").remote_field.model.objects.all(),
        write_only=True,
        allow_null=True,
        required=False,
    )
    to_user_name = serializers.SerializerMethodField()
    
    # Delegation audit trail - who actually performed the action
    performed_by = UserSerializer(read_only=True)
    performed_by_name = serializers.SerializerMethodField()

    can_be_edited = serializers.SerializerMethodField()
    can_be_recalled = serializers.SerializerMethodField()
    recalled_by_name = serializers.SerializerMethodField()
    is_dispatched = serializers.SerializerMethodField()
    is_acknowledged = serializers.SerializerMethodField()
    seal_data = serializers.SerializerMethodField()
    parent_minute_id = serializers.PrimaryKeyRelatedField(
        source="parent_minute",
        queryset=Minute.objects.all(),
        write_only=True,
        allow_null=True,
        required=False,
    )
    correspondence_details = serializers.SerializerMethodField()

    def validate_workflow_template(self, value):
        correspondence = self.initial_data.get("correspondence")
        if value and correspondence:
            existing_template_id = Correspondence.objects.filter(pk=correspondence).values_list(
                "workflow_template_id", flat=True
            ).first()
            if existing_template_id not in (None, value.id):
                raise serializers.ValidationError(
                    "A workflow template is already assigned to this correspondence."
                )
            if existing_template_id is None and not value.is_active:
                raise serializers.ValidationError("Select an active correspondence workflow template.")
        return value


    def create(self, validated_data):
        workflow_template = validated_data.pop("workflow_template", None)
        minute = super().create(validated_data)
        correspondence = minute.correspondence
        if workflow_template and not correspondence.workflow_template_id:
            correspondence.workflow_template = workflow_template
            correspondence.save(update_fields=["workflow_template", "updated_at"])
        return minute

    class Meta:
        model = Minute
        fields = [
            "id",
            "correspondence",
            "workflow_template",
            "user",
            "user_id",
            "grade_level",
            "action_type",
            "minute_text",
            "direction",
            "step_number",
            "timestamp",
            "acted_by_secretary",
            "acted_by_assistant",
            "assistant_type",
            "performed_by",
            "performed_by_name",
            "read_at",
            "mentions",
            "signature_payload",
            "from_office",
            "from_office_id",
            "from_office_name",
            "to_office",
            "to_office_id",
            "to_office_name",
            "to_user",
            "to_user_id",
            "to_user_name",
            # Recall/Edit fields
            "is_edited",
            "edited_at",
            "edit_window_expires_at",
            "is_opened",
            "opened_at",
            "original_minute_text",
            "edit_history",
            "can_be_edited",
            "is_recalled",
            "recalled_at",
            "recall_reason",
            "recalled_by_name",
            "can_be_recalled",
            # Per-minute dispatch/acknowledge lifecycle
            "is_dispatched",
            "dispatched_at",
            "is_acknowledged",
            "acknowledged_at",
            # Purpose-based routing
            "purpose",
            "requires_response",
            "response_deadline",
            # Parallel routing fields
            "routing_type",
            "parallel_group_id",
            "is_parallel_branch",
            "assignment_outcome",
            "parent_minute",
            "parent_minute_id",
            "merge_strategy",
            "branch_originator",
            "branch_originator_id",
            "branch_originator_name",
            # Consultation routing fields
            "is_consultation",
            "consultation_from_branch",
            "consultation_from_branch_id",
            "consultation_to_branch",
            "consultation_to_branch_id",
            # Additional minutes/instructions
            "minute_type",
            "is_additional",
            "relates_to_minute",
            # Digital seal (for executive approvals)
            "seal_applied",
            "seal_data",
            "correspondence_details",
            "approval_level",
            "approval_role",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "user",
            "timestamp",
            "created_at",
            "updated_at",
            "from_office",
            "from_office_name",
            "to_office",
            "to_office_name",
            "to_user",
            "to_user_name",
            "is_edited",
            "edited_at",
            "edit_window_expires_at",
            "is_opened",
            "opened_at",
            "original_minute_text",
            "edit_history",
            "can_be_edited",
            "parent_minute",
            "relates_to_minute",
            "minute_type",
            "is_additional",
            "branch_originator",
            "consultation_from_branch",
            "consultation_to_branch",
            "seal_applied",
            "dispatched_at",
            "acknowledged_at",
        ]

    def get_can_be_edited(self, obj):
        """Check if minute can still be edited."""
        return obj.can_be_edited()

    def get_can_be_recalled(self, obj):
        """Check if minute can still be recalled."""
        return obj.can_be_recalled()

    def get_recalled_by_name(self, obj):
        """Who recalled this minute, read back from its recall audit entry."""
        if not (obj.is_recalled or obj.recalled_at):
            return None
        from audit.models import ActivityLog

        entry = (
            ActivityLog.objects.filter(
                action="minute_recalled", metadata__minute_id=str(obj.id)
            )
            .select_related("user")
            .order_by("-timestamp")
            .first()
        )
        if entry is None or entry.user is None:
            return None
        return entry.user.get_full_name() or entry.user.username

    def get_is_dispatched(self, obj):
        """Check if minute has been dispatched."""
        return obj.is_dispatched

    def get_is_acknowledged(self, obj):
        """Check if minute has been acknowledged."""
        return obj.is_acknowledged

    def get_to_user_name(self, obj):
        """Get the recipient user's name."""
        if obj.to_user:
            return obj.to_user.get_full_name() or obj.to_user.username
        return None
    
    def get_performed_by_name(self, obj):
        """Get the name of who actually performed this action (for delegation audit)."""
        if obj.performed_by:
            return obj.performed_by.get_full_name() or obj.performed_by.username
        return None

    def validate(self, attrs):
        action_type = attrs.get("action_type", getattr(self.instance, "action_type", None))
        template = attrs.get("workflow_template")
        if template and template.applies_to != WorkflowTemplate.AppliesTo.CORRESPONDENCE:
            raise serializers.ValidationError({"workflow_template": "Select a correspondence workflow template."})
        # minute_text is stored as minute_text; DRF field is minute_text
        text = attrs.get("minute_text", getattr(self.instance, "minute_text", None) if self.instance else None)
        if action_type == "approve":
            if not text or not str(text).strip():
                raise serializers.ValidationError({"minute_text": "Minute text is required for approval/endorsement."})
            # Reject explicit EXECUTIVE+ENDORSEMENT (invalid invariant)
            level = attrs.get("approval_level")
            role = attrs.get("approval_role")
            if level == "executive" and role == "endorsement":
                raise serializers.ValidationError({"approval_role": "EXECUTIVE+ENDORSEMENT is not allowed."})
            # MD-only for EXECUTIVE+APPROVAL – check if client explicitly requests it
            if level == "executive" and role == "approval":
                request = self.context.get("request")
                user = getattr(request, "user", None) if request else None
                if user is not None:
                    grade = (getattr(user, "grade_level", "") or "").upper()
                    role_name = (getattr(getattr(user, "system_role", None), "name", "") or "").upper()
                    is_md = grade == "MDCS" or "MANAGING DIRECTOR" in role_name or role_name == "MD"
                    if not is_md and not getattr(user, "is_superuser", False):
                        from rest_framework.exceptions import PermissionDenied
                        raise PermissionDenied({"detail": "Only MD can perform EXECUTIVE+APPROVAL.", "reason": "md_only"})
        return attrs
    
    branch_originator_name = serializers.SerializerMethodField()
    branch_originator_id = serializers.UUIDField(source="branch_originator.id", read_only=True, allow_null=True)
    consultation_from_branch_id = serializers.UUIDField(source="consultation_from_branch.id", read_only=True, allow_null=True)
    consultation_to_branch_id = serializers.UUIDField(source="consultation_to_branch.id", read_only=True, allow_null=True)
    
    def get_branch_originator_name(self, obj):
        """Get the branch originator's name."""
        if obj.branch_originator:
            return obj.branch_originator.get_full_name() or obj.branch_originator.username
        return None

    def get_correspondence_details(self, obj):
        """Get nested correspondence details for this minute."""
        if not obj.correspondence:
            return None
        correspondence = obj.correspondence
        return {
            "id": str(correspondence.id),
            "reference_number": correspondence.reference_number,
            "subject": correspondence.subject,
            "sender_name": correspondence.sender_name,
            "sender_organization": correspondence.sender_organization,
            "received_date": correspondence.received_date.isoformat() if correspondence.received_date else None,
            "priority": correspondence.priority,
            "status": correspondence.status,
        }

    def to_representation(self, instance):
        """Override to ensure signature_payload is preserved with full base64 data."""
        data = super().to_representation(instance)
        # Ensure signature_payload is returned as-is from the database (no URL conversion)
        if hasattr(instance, 'signature_payload') and instance.signature_payload:
            data['signature_payload'] = instance.signature_payload
        return data

    def get_seal_data(self, obj):
        """Get digital seal data if this minute has an executive seal applied."""
        if not obj.seal_applied:
            return None
        seal = obj.seal_applied
        request = self.context.get('request')
        
        # The verified endpoint serves the server-rendered image and repairs a
        # missing or hash-mismatched cache instead of exposing stored media.
        seal_image_path = reverse(
            "api_v1:seal_image", kwargs={"serial_number": seal.serial_number}
        )
        seal_image_url = (
            request.build_absolute_uri(seal_image_path)
            if request
            else seal_image_path
        )
        
        # Signature image: use proxy URL so it loads cross-origin (CORS-safe)
        signature_image_url = None
        if seal.signature_image and request:
            signature_image_url = request.build_absolute_uri(
                f"/api/v1/accounts/seal/signature-image/{seal.serial_number}/"
            )
        
        revoked_at = seal.invalidated_at
        revoked_reason = seal.invalidated_reason
        if obj.is_recalled:
            # A recall withdraws the approval even if an older row never had its
            # seal invalidated, so the thread must never call it sealed.
            revoked_at = revoked_at or obj.recalled_at
            revoked_reason = revoked_reason or "Approval recalled"
            is_valid = False
        else:
            is_valid = seal.is_valid

        return {
            "id": str(seal.id),
            "serial_number": seal.serial_number,
            "verification_url": seal.verification_url,
            "sealed_by": seal.sealed_by.get_full_name() or seal.sealed_by.username,
            "office_name": seal.office_name,
            "office_title": seal.office_title,
            "sealed_at": seal.sealed_at.isoformat() if seal.sealed_at else None,
            "is_valid": is_valid,
            "invalidated_at": revoked_at.isoformat() if revoked_at else None,
            "invalidated_reason": revoked_reason,
            "seal_image_url": seal_image_url,
            "signature_image_url": signature_image_url,
        }


class DispatchRecordSerializer(serializers.ModelSerializer):
    dispatched_by = UserSerializer(read_only=True)
    dispatched_by_id = serializers.PrimaryKeyRelatedField(
        source="dispatched_by",
        queryset=User.objects.all(),
        write_only=True,
        required=False,
    )
    acknowledged_by = UserSerializer(read_only=True)
    acknowledged_by_id = serializers.PrimaryKeyRelatedField(
        source="acknowledged_by",
        queryset=User.objects.all(),
        write_only=True,
        required=False,
        allow_null=True,
    )

    class Meta:
        model = DispatchRecord
        fields = [
            "id",
            "correspondence",
            "dispatch_mode",
            "dispatched_date",
            "dispatched_by",
            "dispatched_by_id",
            "tracking_number",
            "courier_name",
            "recipient_name",
            "recipient_address",
            "acknowledged_date",
            "acknowledged_by",
            "acknowledged_by_id",
            "notes",
            "created_at",
        ]
        read_only_fields = ["id", "correspondence", "dispatched_by", "acknowledged_by", "created_at"]


class MinuteListSerializer(MinuteSerializer):
    """Minute rows for queues, without the inline signature artwork.

    ``signature_payload`` carries base64 signature data and made up ~514 KB of
    a six-row approvals page. Detail views keep the full payload.
    """

    class Meta(MinuteSerializer.Meta):
        fields = [field for field in MinuteSerializer.Meta.fields if field != "signature_payload"]

    def to_representation(self, instance):
        data = super().to_representation(instance)
        # The parent re-injects the raw payload after field filtering.
        data.pop("signature_payload", None)
        return data


class CorrespondenceSerializer(serializers.ModelSerializer):
    workflow_template = serializers.PrimaryKeyRelatedField(read_only=True)
    workflow_template_details = serializers.SerializerMethodField()
    created_by = UserSerializer(read_only=True)
    created_by_id = serializers.PrimaryKeyRelatedField(
        source="created_by",
        queryset=Correspondence._meta.get_field("created_by").remote_field.model.objects.all(),
        write_only=True,
        required=False,
    )
    current_approver = UserSerializer(read_only=True)
    current_approver_id = serializers.PrimaryKeyRelatedField(
        source="current_approver",
        queryset=Correspondence._meta.get_field("current_approver").remote_field.model.objects.all(),
        write_only=True,
        allow_null=True,
        required=False,
    )
    acting_appointment_id = serializers.PrimaryKeyRelatedField(
        source="acting_appointment", read_only=True
    )
    acting_original_approver_id = serializers.PrimaryKeyRelatedField(
        source="acting_original_approver", read_only=True
    )
    acting_user_id = serializers.SerializerMethodField()
    acting_principal_name = serializers.SerializerMethodField()
    is_acting_seat = serializers.SerializerMethodField()
    parent_correspondence = serializers.SerializerMethodField()
    parent_correspondence_id = serializers.PrimaryKeyRelatedField(
        source="parent_correspondence",
        queryset=Correspondence.objects.all(),
        write_only=True,
        allow_null=True,
        required=False,
    )
    case = serializers.SerializerMethodField()
    case_id = serializers.PrimaryKeyRelatedField(
        source="case",
        queryset=Case.objects.all(),
        write_only=True,
        allow_null=True,
        required=False,
    )
    division = serializers.PrimaryKeyRelatedField(queryset=Division.objects.all(), allow_null=True, required=False)
    department = serializers.PrimaryKeyRelatedField(queryset=Department.objects.all(), allow_null=True, required=False)
    owning_office = serializers.PrimaryKeyRelatedField(queryset=Office.objects.all(), allow_null=True, required=False)
    current_office = serializers.PrimaryKeyRelatedField(queryset=Office.objects.all(), allow_null=True, required=False)
    reference_classification_code = serializers.CharField(write_only=True, required=False, allow_blank=True)
    reference_classification = serializers.SerializerMethodField()
    physical_location = serializers.PrimaryKeyRelatedField(
        queryset=Location.objects.filter(is_active=True), write_only=True, required=False
    )
    physical_documents = PhysicalDocumentSerializer(many=True, read_only=True)
    owning_office_name = serializers.CharField(source="owning_office.name", read_only=True)
    current_office_name = serializers.CharField(source="current_office.name", read_only=True)
    attachments = CorrespondenceAttachmentSerializer(many=True, read_only=True)
    distribution = CorrespondenceDistributionSerializer(many=True, read_only=True)
    minutes = MinuteSerializer(many=True, read_only=True)
    linked_document_ids = serializers.PrimaryKeyRelatedField(
        many=True,
        source="linked_documents",
        queryset=Correspondence._meta.get_field("linked_documents").remote_field.model.objects.all(),
        required=False,
    )
    recalled_documents = serializers.SerializerMethodField()
    completion_package = serializers.SerializerMethodField()
    auto_created_document_id = serializers.SerializerMethodField()
    lifecycle_stages = serializers.SerializerMethodField()
    dispatch_records = DispatchRecordSerializer(many=True, read_only=True)
    # Routing concept metadata
    flow_type = serializers.SerializerMethodField()
    is_inward = serializers.SerializerMethodField()
    is_outward = serializers.SerializerMethodField()
    is_internal = serializers.SerializerMethodField()
    is_external = serializers.SerializerMethodField()
    routing_metadata = serializers.SerializerMethodField()
    parallel_branches = serializers.SerializerMethodField()
    my_parallel_branch = serializers.SerializerMethodField()
    related_responses = serializers.SerializerMethodField()
    can_take_initial_action = serializers.SerializerMethodField()
    is_read = serializers.BooleanField(read_only=True)

    def get_recalled_documents(self, obj) -> list[dict]:
        """Approved copies a recall withdrew, kept linked as evidence.

        These are soft-deleted, so they cannot be opened or downloaded and
        are not in ``linked_document_ids``; the record still names them so
        the attachment reads as recalled instead of vanishing.
        """
        from dms.models import Document

        document_ids = list(
            CorrespondenceDocumentLink.objects.filter(correspondence=obj).values_list(
                "document_id", flat=True
            )
        )
        if not document_ids:
            return []
        recalled = Document.all_objects.filter(
            pk__in=document_ids, tags__contains=["recalled"]
        ).order_by("updated_at")
        return [
            {
                "id": str(document.id),
                "title": document.title,
                "recalled_at": document.updated_at,
            }
            for document in recalled
        ]

    def get_reference_classification(self, obj):
        classification = getattr(obj, "reference_classification", None)
        if classification is None:
            return None
        return {
            "id": str(classification.id),
            "code": classification.code,
            "label": classification.label,
        }

    def validate_reference_number(self, value):
        """
        Skip uniqueness validation for reference_number during creation.
        The view handles duplicate reference numbers by generating a new one.
        """
        # Allow empty or any value - uniqueness is handled in the view
        return value

    def validate_status(self, value):
        """Require the guarded completion action for status transitions to completed."""
        if value == Correspondence.Status.COMPLETED and (
            self.instance is None or self.instance.status != Correspondence.Status.COMPLETED
        ):
            raise serializers.ValidationError(
                "Use the completion action to complete correspondence."
            )
        if self.instance and self.instance.status == Correspondence.Status.COMPLETED and value != Correspondence.Status.COMPLETED:
            raise serializers.ValidationError("Cannot change status of a completed correspondence.")
        return value

    def validate(self, attrs):
        """Cross-field validation for correspondence and declared physical custody."""
        direction = attrs.get('direction', getattr(self.instance, 'direction', None))
        source = attrs.get('source', getattr(self.instance, 'source', None))
        if direction == 'outward' and not source:
            raise serializers.ValidationError({"source": "Source is required for outward correspondence."})

        has_physical_copy = attrs.get(
            "has_physical_copy", getattr(self.instance, "has_physical_copy", False)
        )
        physical_location = attrs.get("physical_location")
        if not has_physical_copy and physical_location:
            raise serializers.ValidationError({"has_physical_copy": "Select physical-copy tracking before entering its location."})
        return attrs

    def create(self, validated_data):
        model_data = validated_data.copy()
        model_data.pop("physical_location", None)
        model_data.pop("reference_classification_code", None)
        return super().create(model_data)

    def update(self, instance, validated_data):
        validated_data.pop("physical_location", None)
        validated_data.pop("reference_classification_code", None)
        return super().update(instance, validated_data)

    class Meta:
        model = Correspondence
        fields = [
            "id",
            "reference_number",
            "reference_classification",
            "subject",
            "treatment_response",
            "body_html",
            "source",
            "received_date",
            "sender_name",
            "sender_organization",
            "sender_reference",
            "status",
            "priority",
            "document_type",
            "direction",
            "archive_level",
            "division",
            "department",
            "owning_office",
            "owning_office_name",
            "current_office",
            "current_office_name",
            "letter_date",
            "dispatch_date",
            "recipient_name",
            "remarks",
            "tags",
            "created_by",
            "created_by_id",
            "current_approver",
            "current_approver_id",
            "can_take_initial_action",
            "acting_appointment_id",
            "acting_original_approver_id",
            "acting_user_id",
            "acting_principal_name",
            "is_acting_seat",
            "linked_document_ids",
            "recalled_documents",
            "auto_created_document_id",
            "attachments",
            "distribution",
            "minutes",
            "completed_at",
            "acknowledged_date",
            "completion_package",
            "completion_summary_generated_at",
            "lifecycle_stages",
            "dispatch_records",
            # Approval classification
            "required_approval_level",
            "amount",
            "strategic_flag",
            "classified_by",
            "classified_at",
            "classification_reason",
            # Parallel routing fields
            "workflow_state",
            "workflow_template",
            "workflow_template_details",
            "active_parallel_branches",
            "completed_parallel_branches",
            "parallel_branches",
            "my_parallel_branch",
            "related_responses",
            "parent_correspondence",
            "parent_correspondence_id",
            "case",
            "case_id",
            "has_physical_copy",
            "physical_location",
            "reference_classification_code",
            "physical_documents",
            # Routing concept metadata
            "flow_type",
            "is_inward",
            "is_outward",
            "is_internal",
            "is_external",
            "routing_metadata",
            "is_read",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "created_by",
            "current_approver",
            "acting_appointment_id",
            "acting_original_approver_id",
            "acting_user_id",
            "acting_principal_name",
            "is_acting_seat",
            "attachments",
            "distribution",
            "minutes",
            "completed_at",
            "created_at",
            "updated_at",
            "owning_office_name",
            "current_office_name",
            "completion_package",
            "completion_summary_generated_at",
            "workflow_template",
            "workflow_template_details",
        ]

    def get_can_take_initial_action(self, obj) -> bool:
        view = self.context.get("view")
        action = getattr(view, "action", None)
        if action not in (None, "retrieve", "create", "update", "partial_update"):
            return False
        request = self.context.get("request")
        user = getattr(request, "user", None)
        if not user or not user.is_authenticated:
            return False
        from .services import MinuteRouterService

        return MinuteRouterService.can_take_initial_office_action(user, obj)

    def get_workflow_template_details(self, obj):
        template = getattr(obj, "workflow_template", None)
        if not template:
            return None
        return {
            "id": str(template.id),
            "name": template.name,
            "description": template.description,
            "steps": [
                {
                    "id": str(step.id),
                    "order": step.order,
                    "title": step.title,
                    "required_role": step.required_role,
                    "required_grade_level": step.required_grade_level,
                    "required_approval_level": step.required_approval_level,
                    "office_id": str(step.office_id) if step.office_id else None,
                    "office_name": step.office.name if step.office_id else None,
                    "directorate_id": str(step.directorate_id) if step.directorate_id else None,
                    "directorate_name": step.directorate.name if step.directorate_id else None,
                    "division_id": str(step.division_id) if step.division_id else None,
                    "division_name": step.division.name if step.division_id else None,
                    "department_id": str(step.department_id) if step.department_id else None,
                    "department_name": step.department.name if step.department_id else None,
                }
                for step in template.steps.all()
            ],
        }

    def get_acting_user_id(self, obj) -> str | None:
        appointment = getattr(obj, "acting_appointment", None)
        if not appointment:
            return None
        return str(appointment.acting_user_id)

    def get_acting_principal_name(self, obj) -> str:
        principal = getattr(obj, "acting_original_approver", None)
        if not principal:
            return ""
        return principal.get_full_name() or principal.username

    def get_is_acting_seat(self, obj) -> bool:
        return bool(getattr(obj, "acting_appointment_id", None))

    def get_lifecycle_stages(self, obj):
        """Return lifecycle progress stages for the frontend progress bar."""
        return obj.lifecycle_stages

    def get_auto_created_document_id(self, obj):
        """Get the primary DMS document for this correspondence. Uses annotated value on list views."""
        auto_id = getattr(obj, '_auto_created_document_id', None)
        if auto_id:
            return str(auto_id)
        from correspondence.models import CorrespondenceDocumentLink

        auto_link = (
            CorrespondenceDocumentLink.objects.filter(
                correspondence=obj,
                notes__icontains="Auto-created from correspondence registration",
            )
            .select_related("document")
            .first()
        )
        if auto_link and auto_link.document:
            return str(auto_link.document.id)

        primary_link = (
            CorrespondenceDocumentLink.objects.filter(correspondence=obj)
            .select_related("document")
            .order_by("created_at")
            .first()
        )
        if primary_link and primary_link.document:
            return str(primary_link.document.id)
        return None

    def get_parent_correspondence(self, obj):
        """Return parent correspondence reference if exists."""
        if not obj.parent_correspondence:
            return None
        return {
            "id": str(obj.parent_correspondence.id),
            "reference_number": obj.parent_correspondence.reference_number,
            "subject": obj.parent_correspondence.subject,
        }

    def get_related_responses(self, obj):
        """Formal response correspondences linked to this record."""
        responses = (
            obj.response_correspondence.filter(is_deleted=False)
            .order_by("-created_at")
            .values("id", "reference_number", "subject", "status", "created_at")
        )
        return [
            {
                "id": str(r["id"]),
                "reference_number": r["reference_number"],
                "subject": r["subject"],
                "status": r["status"],
                "created_at": r["created_at"].isoformat() if r["created_at"] else None,
            }
            for r in responses
        ]

    def get_case(self, obj):
        """Return case reference if exists."""
        if not obj.case:
            return None
        return {
            "id": str(obj.case.id),
            "case_number": obj.case.case_number,
            "title": obj.case.title,
            "status": obj.case.status,
        }
    
    def get_completion_package(self, obj):
        document = getattr(obj, "completion_package", None)
        if not document:
            return None
        version = None
        # Check prefetched cache first (avoids N+1 query)
        prefetched = getattr(document, "_prefetched_objects_cache", {}).get("versions")
        if prefetched and len(prefetched) > 0:
            version = prefetched[0]
        # Fallback: check if versions were prefetched via completion_package__versions
        if version is None:
            prefetched_versions = getattr(obj, "_prefetched_objects_cache", {}).get("completion_package__versions")
            if prefetched_versions and len(prefetched_versions) > 0:
                version = prefetched_versions[0]
        # Last resort: query database (should be rare if prefetch is working)
        if version is None:
            version = document.versions.only("id", "file_name", "uploaded_at").order_by("-version_number").first()
        return {
            "document_id": str(document.id),
            "version_id": str(version.id) if version else None,
            "title": document.title,
            "file_url": "",
            "generated_at": (
                getattr(obj, "completion_summary_generated_at", None)
                or (version.uploaded_at if version else None)
            ),
        }
    
    # Routing concept metadata methods
    def get_flow_type(self, obj):
        """
        Get the flow type based on routing concept.
        Returns: 'inward-internal', 'inward-external', 'outward-internal', or 'outward-external'
        """
        return obj.get_flow_type()
    
    def get_is_inward(self, obj):
        """Check if correspondence is INWARD (coming INTO office)."""
        return obj.is_inward()
    
    def get_is_outward(self, obj):
        """Check if correspondence is OUTWARD (going OUT OF office)."""
        return obj.is_outward()
    
    def get_is_internal(self, obj):
        """Check if correspondence is INTERNAL (within NPA)."""
        return obj.is_internal()
    
    def get_is_external(self, obj):
        """Check if correspondence is EXTERNAL (outside NPA)."""
        return obj.is_external()
    
    def get_routing_metadata(self, obj):
        """
        Get routing metadata for the correspondence.
        Includes flow type, location hints, and routing information.
        """
        flow_type = obj.get_flow_type()
        return {
            "flow_type": flow_type,
            "is_inward": obj.is_inward(),
            "is_outward": obj.is_outward(),
            "is_internal": obj.is_internal(),
            "is_external": obj.is_external(),
            "should_appear_in_office_inbox": obj.should_appear_in_office_inbox(),
            "description": self._get_flow_type_description(flow_type),
        }
    
    def _get_flow_type_description(self, flow_type):
        """Get human-readable description of flow type."""
        descriptions = {
            "inward-internal": "Coming INTO office from another NPA office (minuted to you)",
            "inward-external": "Coming INTO office from external organization (physical copy received)",
            "outward-internal": "Going OUT OF office to another NPA office (you minute it out)",
            "outward-external": "Going OUT OF office to external organization (registered, printed, mailed)",
        }
        return descriptions.get(flow_type, "Unknown flow type")

    def get_parallel_branches(self, obj):
        """Detail-only: per-branch status for parallel routing + non-response handling."""
        view = self.context.get("view")
        action = getattr(view, "action", None)
        if action not in ("retrieve", "parallel_branches", "list_parallel_branches"):
            return None
        from django.utils import timezone

        from .models import Minute, minute_satisfies_assignment_outcome
        from organization.models import OfficeMembership

        minutes = list(
            Minute.objects.filter(correspondence=obj, is_parallel_branch=True)
            .select_related("to_office", "to_user", "branch_originator")
            .order_by("timestamp")
        )

        # Groups created as separate assignments have an explicit expected
        # outcome on each original branch. Later routing within a branch
        # inherits the group flag but has no expected outcome, so exclude it
        # from the recipient list and completion counts.
        assigned_group_ids = {
            m.parallel_group_id
            for m in minutes
            if m.parallel_group_id and m.assignment_outcome
        }

        top_level = []
        seen = set()
        for m in minutes:
            if m.parallel_group_id in assigned_group_ids and not m.assignment_outcome:
                continue
            target = m.to_office_id or m.to_user_id
            if not target or target in seen:
                continue
            seen.add(target)
            top_level.append(m)

        def first_outcome_response(recipient_ids, branch):
            responses = Minute.objects.filter(
                correspondence=obj,
                user_id__in=recipient_ids,
                timestamp__gt=branch.timestamp,
                is_recalled=False,
            ).order_by("timestamp")
            for response in responses:
                if minute_satisfies_assignment_outcome(
                    response, branch.assignment_outcome
                ):
                    return response
            return None

        now = timezone.now()
        branches = []
        for minute in top_level:
            completed_minute = None
            if minute.to_user_id:
                completed_minute = first_outcome_response(
                    [minute.to_user_id], minute
                )
                target_label = (
                    minute.to_user.get_full_name() or minute.to_user.username
                    if minute.to_user
                    else "Unknown"
                )
                target_kind = "user"
                target_id = minute.to_user_id
            elif minute.to_office_id:
                member_ids = list(
                    OfficeMembership.objects.filter(
                        office=minute.to_office, is_active=True
                    ).values_list("user_id", flat=True)
                )
                completed_minute = (
                    first_outcome_response(member_ids, minute) if member_ids else None
                )
                target_label = minute.to_office.name if minute.to_office else "Unknown"
                target_kind = "office"
                target_id = minute.to_office_id
            else:
                continue

            force_completed = bool(minute.branch_completed_at)
            completed = (
                force_completed
                or completed_minute is not None
                or obj.status == Correspondence.Status.COMPLETED
            )
            overdue = bool(minute.response_deadline and minute.response_deadline < now and not completed)
            status = (
                "force_completed"
                if force_completed
                else "completed"
                if completed
                else "overdue"
                if overdue
                else "pending"
            )
            completed_action = completed_minute.action_type if completed_minute else None
            if (
                completed_minute
                and minute.assignment_outcome == "treat"
                and completed_action == Minute.ActionType.TREAT
            ):
                completed_outcome = "treat"
            elif completed_minute and (
                completed_minute.to_office_id or completed_minute.to_user_id
            ):
                completed_outcome = "onward"
            elif completed_action == Minute.ActionType.TREAT:
                completed_outcome = "treat"
            elif completed_action:
                completed_outcome = "respond"
            else:
                completed_outcome = None
            branches.append(
                {
                    "minute_id": str(minute.id),
                    "group_id": str(minute.parallel_group_id) if minute.parallel_group_id else None,
                    "target_kind": target_kind,
                    "target_id": target_id,
                    "target_label": target_label,
                    "status": status,
                    "expected_outcome": minute.assignment_outcome or "respond",
                    "completed_outcome": completed_outcome,
                    "completed_action": completed_action,
                    "deadline": minute.response_deadline.isoformat() if minute.response_deadline else None,
                    "branch_originator_id": str(minute.branch_originator_id)
                    if minute.branch_originator_id
                    else None,
                }
            )
        return self._branches_for_viewer(obj, branches)

    def _branches_for_viewer(self, obj, branches):
        """Every branch for a supervisor; only the viewer's own branch otherwise.

        The thread already hides sibling branch minutes from a branch recipient,
        so the assignment panel must not list them either. A viewer with record
        access but no branch (for example a CC) sees no assignment panel.
        """
        from organization.office_access import get_office_queue_office_ids
        from correspondence.services import ParallelBranchService

        user = getattr(self.context.get("request"), "user", None)
        if not user or not getattr(user, "is_authenticated", False):
            return []

        supervises = ParallelBranchService.can_supervise_branches(user, obj)
        if supervises:
            visible = branches
        else:
            seat_ids = set(get_office_queue_office_ids(user))
            visible = [
                branch
                for branch in branches
                if (
                    branch["target_kind"] == "user"
                    and str(branch["target_id"]) == str(user.id)
                )
                or (
                    branch["target_kind"] == "office"
                    and branch["target_id"] in seat_ids
                )
            ]
        for branch in visible:
            branch["can_manage"] = supervises

        cache = getattr(self, "_parallel_branch_cache", None)
        if cache is None:
            cache = self._parallel_branch_cache = {}
        cache[obj.pk] = (supervises, visible)
        return visible

    def get_my_parallel_branch(self, obj):
        """The open branch addressed to this viewer, so their turn can include it."""
        view = self.context.get("view")
        if getattr(view, "action", None) not in (
            "retrieve",
            "parallel_branches",
            "list_parallel_branches",
        ):
            return None

        cached = getattr(self, "_parallel_branch_cache", {}).get(obj.pk)
        if cached is None:
            self.get_parallel_branches(obj)
            cached = getattr(self, "_parallel_branch_cache", {}).get(obj.pk)
        if cached is None:
            return None
        supervises, branches = cached
        if supervises:
            return None
        for branch in branches:
            if branch["status"] in ("pending", "overdue"):
                return branch
        return None



class CorrespondenceListSerializer(CorrespondenceSerializer):
    """Queue rows without the nested minutes and lifecycle artifacts.

    The full serializer embeds every minute, and each minute embeds signature
    artwork, so a six-row inbox was ~588 KB. Detail views keep the full payload.
    """

    class Meta(CorrespondenceSerializer.Meta):
        fields = [
            "id",
            "reference_number",
            "reference_classification",
            "subject",
            "source",
            "received_date",
            "sender_name",
            "sender_organization",
            "sender_reference",
            "status",
            "priority",
            "document_type",
            "direction",
            "archive_level",
            "division",
            "department",
            "owning_office",
            "owning_office_name",
            "current_office",
            "current_office_name",
            "letter_date",
            "dispatch_date",
            "recipient_name",
            "remarks",
            "tags",
            "created_by",
            "current_approver",
            "acting_principal_name",
            "is_acting_seat",
            "attachments",
            "required_approval_level",
            "amount",
            "strategic_flag",
            "workflow_state",
            "active_parallel_branches",
            "completed_parallel_branches",
            "has_physical_copy",
            "flow_type",
            "is_inward",
            "is_outward",
            "is_internal",
            "is_external",
            "is_read",
            "completed_at",
            "created_at",
            "updated_at",
        ]
        read_only_fields = CorrespondenceSerializer.Meta.read_only_fields


class ParallelRoutingGroupSerializer(serializers.ModelSerializer):
    created_by = UserSerializer(read_only=True)
    created_by_id = serializers.PrimaryKeyRelatedField(
        source="created_by",
        queryset=ParallelRoutingGroup._meta.get_field("created_by").remote_field.model.objects.all(),
        write_only=True,
    )
    correspondence_id = serializers.PrimaryKeyRelatedField(
        source="correspondence",
        queryset=Correspondence.objects.all(),
        write_only=True,
    )

    class Meta:
        model = ParallelRoutingGroup
        fields = [
            "id",
            "correspondence",
            "correspondence_id",
            "created_by",
            "created_by_id",
            "merge_strategy",
            "is_complete",
            "completed_at",
            "total_branches",
            "completed_branches",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "created_by",
            "is_complete",
            "completed_at",
            "created_at",
            "updated_at",
        ]


class DelegationSerializer(serializers.ModelSerializer):
    principal = UserSerializer(read_only=True)
    principal_id = serializers.PrimaryKeyRelatedField(
        source="principal",
        queryset=Delegation._meta.get_field("principal").remote_field.model.objects.all(),
        write_only=True,
    )
    assistant = UserSerializer(read_only=True)
    assistant_id = serializers.PrimaryKeyRelatedField(
        source="assistant",
        queryset=Delegation._meta.get_field("assistant").remote_field.model.objects.all(),
        write_only=True,
    )

    class Meta:
        model = Delegation
        fields = [
            "id",
            "principal",
            "principal_id",
            "assistant",
            "assistant_id",
            "assistant_type",
            "can_view",
            "can_respond",
            "can_approve",
            "can_minute",
            "can_forward",
            "active",
            "starts_at",
            "ends_at",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "principal", "assistant", "created_at", "updated_at"]


class CorrespondenceDelegationSerializer(serializers.ModelSerializer):
    """Serializer for per-correspondence delegations."""
    
    principal = UserSerializer(read_only=True)
    principal_id = serializers.PrimaryKeyRelatedField(
        source="principal",
        queryset=CorrespondenceDelegation._meta.get_field("principal").remote_field.model.objects.all(),
        write_only=True,
    )
    assistant = UserSerializer(read_only=True)
    assistant_id = serializers.PrimaryKeyRelatedField(
        source="assistant",
        queryset=CorrespondenceDelegation._meta.get_field("assistant").remote_field.model.objects.all(),
        write_only=True,
    )
    correspondence_id = serializers.PrimaryKeyRelatedField(
        source="correspondence",
        queryset=Correspondence.objects.all(),
        write_only=True,
    )
    correspondence = serializers.SerializerMethodField()
    is_active = serializers.SerializerMethodField()

    class Meta:
        model = CorrespondenceDelegation
        fields = [
            "id",
            "correspondence",
            "correspondence_id",
            "principal",
            "principal_id",
            "assistant",
            "assistant_id",
            "assistant_type",
            "delegation",
            "notes",
            "status",
            "delegated_at",
            "expires_at",
            "completed_at",
            "revoked_at",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id", "correspondence", "principal", "assistant",
            "assistant_type", "delegated_at", "completed_at", "revoked_at",
            "created_at", "updated_at", "is_active",
        ]
        # Disable automatic unique constraint validation - we handle this in the viewset
        # by revoking existing active delegations before creating new ones
        extra_kwargs = {
            "notes": {"required": False, "allow_blank": True},
        }
    
    def get_validators(self):
        """Remove default unique constraint validators - handled in viewset."""
        # Return empty list - we handle uniqueness in the viewset by revoking
        # existing active delegations before creating new ones
        return []
    
    def get_correspondence(self, obj):
        """Return basic correspondence info."""
        return {
            "id": str(obj.correspondence.id),
            "reference_number": obj.correspondence.reference_number,
            "subject": obj.correspondence.subject,
            "status": obj.correspondence.status,
            "priority": obj.correspondence.priority,
        }
    
    def get_is_active(self, obj):
        """Check if delegation is still active."""
        return obj.is_active()


# =============================================================================
# CASE/FILE MANAGEMENT SERIALIZERS
# =============================================================================

class CaseCorrespondenceLinkSerializer(serializers.ModelSerializer):
    correspondence = CorrespondenceSerializer(read_only=True)
    correspondence_id = serializers.PrimaryKeyRelatedField(
        source="correspondence",
        queryset=Correspondence.objects.all(),
        write_only=True,
    )
    
    class Meta:
        model = CaseCorrespondenceLink
        fields = ["id", "case", "correspondence", "correspondence_id", "is_primary", "notes", "created_at", "updated_at"]
        read_only_fields = ["id", "created_at", "updated_at"]


class CaseDocumentLinkSerializer(serializers.ModelSerializer):
    document_id = serializers.SerializerMethodField()
    document_title = serializers.SerializerMethodField()
    
    class Meta:
        model = CaseDocumentLink
        fields = ["id", "case", "document_id", "document_title", "notes", "created_at", "updated_at"]
        read_only_fields = ["id", "created_at", "updated_at"]
    
    def get_document_id(self, obj):
        """Get document ID, handling soft-deleted documents."""
        if obj.document:
            return str(obj.document.id)
        return None
    
    def get_document_title(self, obj):
        """Get document title, handling soft-deleted documents."""
        if obj.document:
            return obj.document.title
        return None


class CaseFormLinkSerializer(serializers.ModelSerializer):
    form_document_id = serializers.SerializerMethodField()
    document_id = serializers.SerializerMethodField()
    form_title = serializers.SerializerMethodField()

    class Meta:
        model = CaseFormLink
        fields = [
            "id",
            "case",
            "form_document_id",
            "document_id",
            "form_title",
            "notes",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def get_form_document_id(self, obj):
        """FormDocument PK — used for link/unlink and form-document APIs."""
        if obj.form_document_id:
            return str(obj.form_document_id)
        return None

    def get_document_id(self, obj):
        """Underlying DMS Document PK — used for /forms/{id} and /dms/{id} navigation."""
        if obj.form_document and obj.form_document.document_id:
            return str(obj.form_document.document_id)
        return None

    def get_form_title(self, obj):
        """Get form title, handling soft-deleted documents."""
        if obj.form_document and obj.form_document.document:
            return obj.form_document.document.title
        return None


class CaseTemplateSerializer(serializers.ModelSerializer):
    created_by = UserSerializer(read_only=True)
    case_type_display = serializers.CharField(source="get_case_type_display", read_only=True)
    
    class Meta:
        model = CaseTemplate
        fields = [
            "id",
            "name",
            "slug",
            "description",
            "case_type",
            "case_type_display",
            "is_active",
            "default_priority",
            "structure",
            "created_by",
            "usage_count",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_by", "usage_count", "created_at", "updated_at"]


class CaseCommentSerializer(serializers.ModelSerializer):
    author = UserSerializer(read_only=True)
    mentions = UserSerializer(many=True, read_only=True)
    resolved_by = UserSerializer(read_only=True)
    replies_count = serializers.SerializerMethodField()
    
    class Meta:
        model = CaseComment
        fields = [
            "id",
            "case",
            "author",
            "content",
            "parent",
            "mentions",
            "is_resolved",
            "resolved_at",
            "resolved_by",
            "replies_count",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "author", "created_at", "updated_at"]
    
    def get_replies_count(self, obj):
        return obj.replies.count()


class CaseSerializer(serializers.ModelSerializer):
    created_by = UserSerializer(read_only=True)
    created_by_id = serializers.PrimaryKeyRelatedField(
        source="created_by",
        queryset=Case._meta.get_field("created_by").remote_field.model.objects.all(),
        write_only=True,
        required=False,
    )
    assigned_to = UserSerializer(read_only=True)
    assigned_to_id = serializers.PrimaryKeyRelatedField(
        source="assigned_to",
        queryset=Case._meta.get_field("assigned_to").remote_field.model.objects.all(),
        write_only=True,
        allow_null=True,
        required=False,
    )
    division = serializers.PrimaryKeyRelatedField(queryset=Division.objects.all(), allow_null=True, required=False)
    department = serializers.PrimaryKeyRelatedField(queryset=Department.objects.all(), allow_null=True, required=False)
    owning_office = serializers.PrimaryKeyRelatedField(queryset=Office.objects.all(), allow_null=True, required=False)
    current_office = serializers.PrimaryKeyRelatedField(queryset=Office.objects.all(), allow_null=True, required=False)
    completion_package = serializers.SerializerMethodField()
    
    # Related items (read-only)
    correspondence_count = serializers.SerializerMethodField()
    documents_count = serializers.SerializerMethodField()
    forms_count = serializers.SerializerMethodField()
    activities_count = serializers.SerializerMethodField()
    
    class Meta:
        model = Case
        fields = [
            "id",
            "case_number",
            "title",
            "description",
            "case_type",
            "status",
            "priority",
            "division",
            "department",
            "owning_office",
            "current_office",
            "created_by",
            "created_by_id",
            "assigned_to",
            "assigned_to_id",
            "opened_at",
            "resolved_at",
            "closed_at",
            "tags",
            "metadata",
            "completion_package",
            "completion_package_generated_at",
            "correspondence_count",
            "documents_count",
            "forms_count",
            "activities_count",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "case_number",
            "created_by",
            "assigned_to",
            "opened_at",
            "resolved_at",
            "closed_at",
            "completion_package",
            "completion_package_generated_at",
            "correspondence_count",
            "documents_count",
            "forms_count",
            "activities_count",
            "created_at",
            "updated_at",
        ]
    
    def get_completion_package(self, obj):
        """Return completion package document info if exists."""
        if not obj.completion_package:
            return None
        version = obj.completion_package.versions.order_by("-version_number").only("id").first()
        return {
            "id": str(obj.completion_package.id),
            "document_id": str(obj.completion_package.id),
            "version_id": str(version.id) if version else None,
            "title": obj.completion_package.title,
            "file_url": "",
        }
    
    def get_correspondence_count(self, obj):
        """Get count of related correspondence."""
        return obj.correspondence.count()
    
    def get_documents_count(self, obj):
        """Get count of related documents."""
        return obj.document_links.count()
    
    def get_forms_count(self, obj):
        """Get count of related forms."""
        return obj.form_links.count()
    
    def get_activities_count(self, obj):
        """Get count of related activities."""
        return obj.get_all_activities().count()


class CaseDetailSerializer(CaseSerializer):
    """Extended serializer with full related items."""
    correspondence = CaseCorrespondenceLinkSerializer(many=True, read_only=True, source="correspondence_links")
    documents = CaseDocumentLinkSerializer(many=True, read_only=True, source="document_links")
    forms = CaseFormLinkSerializer(many=True, read_only=True, source="form_links")
    activities = serializers.SerializerMethodField()
    
    class Meta(CaseSerializer.Meta):
        fields = CaseSerializer.Meta.fields + ["correspondence", "documents", "forms", "activities"]
    
    def get_activities(self, obj):
        """Get all activities (minutes) related to this case."""
        from correspondence.serializers import MinuteSerializer
        activities = obj.get_all_activities()
        return MinuteSerializer(activities, many=True).data


class CaseWorkflowRuleSerializer(serializers.ModelSerializer):
    case_type_display = serializers.CharField(source="get_case_type_display", read_only=True)
    trigger_type_display = serializers.CharField(source="get_trigger_type_display", read_only=True)
    action_type_display = serializers.CharField(source="get_action_type_display", read_only=True)
    
    class Meta:
        model = CaseWorkflowRule
        fields = [
            "id",
            "name",
            "description",
            "case_type",
            "case_type_display",
            "priority",
            "trigger_type",
            "trigger_type_display",
            "trigger_conditions",
            "action_type",
            "action_type_display",
            "action_config",
            "is_active",
            "priority_order",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]


class CaseSLASerializer(serializers.ModelSerializer):
    case = CaseSerializer(read_only=True)
    status = serializers.SerializerMethodField()
    
    class Meta:
        model = CaseSLA
        fields = [
            "id",
            "case",
            "target_days",
            "target_date",
            "warning_threshold_percent",
            "critical_threshold_percent",
            "warning_sent",
            "critical_sent",
            "breached",
            "breached_at",
            "status",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "status", "created_at", "updated_at"]
    
    def get_status(self, obj):
        return obj.check_status()


class CorrespondenceTemplateSerializer(serializers.ModelSerializer):
    """Serializer for correspondence/minute content templates."""
    
    created_by = UserSerializer(read_only=True)
    updated_by = UserSerializer(read_only=True)
    
    class Meta:
        model = CorrespondenceTemplate
        fields = [
            "id",
            "title",
            "description",
            "scope",
            "scope_id",
            "template_type",
            "action_type",
            "content_html",
            "content_text",
            "is_default",
            "is_active",
            "created_by",
            "updated_by",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_by", "updated_by", "created_at", "updated_at"]


class CorrespondenceDraftSerializer(serializers.ModelSerializer):
    """Serializer for correspondence drafts.

    Registration drafts are form-data-only and do not carry minute content.
    Minute and treatment drafts still require content.
    """

    content = serializers.CharField(required=False, allow_blank=True)
    user = UserSerializer(read_only=True)
    correspondence_id = serializers.PrimaryKeyRelatedField(
        source="correspondence",
        queryset=Correspondence.objects.all(),
        write_only=True,
        required=False,
        allow_null=True,
    )
    correspondence = serializers.SerializerMethodField()
    
    class Meta:
        model = CorrespondenceDraft
        fields = [
            "id",
            "correspondence",
            "correspondence_id",
            "user",
            "draft_type",
            "content",
            "subject",
            "form_data",
            "forward_to",
            "on_behalf_of",
            "action_type",
            "files_metadata",
            "routing_data",
            "response_type",
            "selected_document_id",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "user", "correspondence", "created_at", "updated_at"]

    def validate(self, attrs):
        draft_type = attrs.get("draft_type") or getattr(self.instance, "draft_type", None)
        if draft_type != CorrespondenceDraft.DraftType.REGISTRATION:
            content = attrs.get("content")
            if content is not None and not content.strip():
                raise serializers.ValidationError(
                    {"content": "Draft content is required for minute and treatment drafts."}
                )
            if self.instance is None and content is None:
                raise serializers.ValidationError(
                    {"content": "Draft content is required for minute and treatment drafts."}
                )
        return attrs

    def get_correspondence(self, obj):
        """Return minimal correspondence info."""
        if obj.correspondence is None:
            return None
        return {
            "id": str(obj.correspondence.id),
            "reference_number": obj.correspondence.reference_number,
            "subject": obj.correspondence.subject,
        }

class CorrespondenceAccessLogSerializer(serializers.ModelSerializer):
    user = UserSerializer(read_only=True)
    user_id = serializers.PrimaryKeyRelatedField(
        source="user",
        queryset=User.objects.all(),
        write_only=True,
        allow_null=True,
        required=False,
    )

    class Meta:
        model = CorrespondenceAccessLog
        fields = ["id", "correspondence", "user", "user_id", "action", "timestamp"]
        read_only_fields = ["id", "user", "timestamp"]
