"use client";
import { ERROR_UNKNOWN } from '@/lib/constants';

import { logError } from '@/lib/client-logger';
import { useMemo, useRef, useReducer, useEffect, useCallback, useState, Suspense } from 'react';
import { useAbortController } from '@/hooks/use-abort-controller';
import { useRouter, useSearchParams } from 'next/navigation';
import { Button } from '@/components/ui/button';
import { toast } from "@/components/ui/sonner";
import { apiFetch } from '@/lib/api-client';
import { toDateInputValue } from '@/lib/datetime';
import { AlertCircle, ArrowLeft, Loader2, RefreshCw, History, Trash2 } from 'lucide-react';
import { cn } from '@/lib/utils';
import { useOrganizationCatalogs } from '@/hooks/use-organization-catalogs';
import { mapApiCorrespondence } from '@/lib/api/correspondence-mappers';
import { useCorrespondence, CorrespondenceProvider } from '@/contexts/CorrespondenceContext';
import { useCurrentUser } from '@/hooks/use-current-user';
import { useUserPermissions } from '@/hooks/use-user-permissions';
import { useApiRetry } from '@/hooks/use-api-retry';
import { useRoleChecks } from '@/hooks/use-role-checks';
import { handleAuthenticationError } from '@/lib/auth-errors';
import { PermissionDeniedCard } from '@/components/shared/PermissionDeniedCard';
import { ErrorBoundary } from '@/components/shared/ErrorBoundary';
import { usePermissionCheck } from '@/hooks/use-permission-check';
import { appType } from '@/lib/app-type';
import { ConfirmDialog } from '@/components/ui/confirm-dialog';
import { FORM_STEPS, type FormStep } from './register-constants';
import {
  FormData,
  FlowType,
  validateFormData,
  validateStep,
  buildSubmissionFormData,
  createDistributionEntries,
  getExistingCorrespondenceId,
} from './register-utils';
import { registerReducer, createInitialState } from './register-state-reducer';
import { useDraftAutoSave } from './use-draft-auto-save';
import { OfficeSelectionCard } from './components/OfficeSelectionCard';
import { BasicInfoStep } from './components/BasicInfoStep';
import { PartiesStep } from './components/PartiesStep';
import { DocumentsStep } from './components/DocumentsStep';

// Force dynamic rendering - prevent static generation
export const dynamic = 'force-dynamic';

const CorrespondenceRegisterForm = () => {
  const router = useRouter();
  const searchParams = useSearchParams();
  const editId = searchParams.get('edit');
  const {
    directorates,
    divisions,
    departments,
    offices,
    officeMemberships,
  } = useOrganizationCatalogs('offices', 'directorates', 'divisions', 'departments');
  const { syncFromApi } = useCorrespondence();
  const {currentUser, hydrated: _hydrated } = useCurrentUser();
  const permissions = useUserPermissions(currentUser);
  const { result: registerPermission, loading: registerPermissionLoading } = usePermissionCheck(
    "can_register_correspondence",
    Boolean(currentUser)
  );
  const { fetchWithRetry } = useApiRetry();
  const roleChecks = useRoleChecks();
  const { getSignal } = useAbortController();
  const { getSignal: getEditLoadSignal } = useAbortController();
  const submittingRef = useRef(false);
  const [loadingCorrespondence, setLoadingCorrespondence] = useState(!!editId);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [showResetConfirm, setShowResetConfirm] = useState(false);
  const [referenceClassifications, setReferenceClassifications] = useState<
    Array<{ code: string; label: string }>
  >([]);
  const [referenceWarning, setReferenceWarning] = useState<string | null>(null);
  const [validateOnStepChange, _setValidateOnStepChange] = useState(true);

  const isSuperAdmin = roleChecks.isSuperAdmin || roleChecks.isSystemAdmin;

  // Initialize state with useReducer - use stable initial state to avoid hydration issues
  const [state, dispatch] = useReducer(registerReducer, createInitialState());

  // Extract state values
  const {
    currentStep,
    formData,
    documentFiles,
    linkedDocumentIds,
    flowType,
    distributions,
    ui: { submitting, errors, hasDraft, mounted },
  } = state;

  // Load correspondence data if in edit mode - extracted as useCallback so it can be called from retry button
  const loadCorrespondenceForEdit = useCallback(async () => {
    if (!editId) return;
    
    const signal = getEditLoadSignal();
    
    try {
      setLoadingCorrespondence(true);
      setLoadError(null);
      const response = await apiFetch<Record<string, unknown>>(
        `/correspondence/items/${editId}/`,
        { signal }
      );
      
      if (!response) {
        throw new Error('No response from server');
      }
      
      // Map API response using the same mapping function used elsewhere
      const corr = mapApiCorrespondence(response);
      
      dispatch({
        type: 'UPDATE_FORM_DATA',
        payload: {
          subject: corr.subject || '',
          senderName: corr.senderName || '',
          senderOrganization: corr.senderOrganization || '',
          senderEmail: corr.senderEmail || '',
          senderPhone: corr.senderPhone || '',
          receivedDate: toDateInputValue(corr.receivedDate),
          letterDate: toDateInputValue(corr.letterDate),
          dispatchDate: toDateInputValue(corr.dispatchDate),
          priority: corr.priority || 'medium',
          referenceNumber: corr.referenceNumber || '',
          divisionId: corr.divisionId || '',
          documentType: corr.documentType || 'letter',
          tags: Array.isArray(corr.tags) ? corr.tags.join(', ') : (corr.tags || ''),
          owningOfficeId: corr.owningOfficeId || '',
          senderReference: corr.senderReference || '',
          recipientName: corr.recipientName || '',
          recipientEmail: '',
          recipientPhone: '',
          remarks: corr.remarks || '',
          correspondenceSource: corr.source,
        },
      });

      // Set flow type
      if (corr.direction) {
        const flowType = corr.direction === 'downward' ? 'outward' : 'inward';
        dispatch({ type: 'SET_FLOW_TYPE', payload: flowType as FlowType });
      }

      // Load distributions if available (note: mapped field is 'distribution', not 'distributions')
      if (corr.distribution && Array.isArray(corr.distribution)) {
        const dist = {
          directorates: corr.distribution.filter((d: Record<string, unknown>) => d.type === 'directorate').map((d: Record<string, unknown>) => String(d.directorateId || '')).filter(Boolean),
          divisions: corr.distribution.filter((d: Record<string, unknown>) => d.type === 'division').map((d: Record<string, unknown>) => String(d.divisionId || '')).filter(Boolean),
          departments: corr.distribution.filter((d: Record<string, unknown>) => d.type === 'department').map((d: Record<string, unknown>) => String(d.departmentId || '')).filter(Boolean),
        };
        dispatch({ type: 'SET_DISTRIBUTIONS', payload: dist });
      }
    } catch (error: unknown) {
      // Ignore abort errors
      if (error && typeof error === 'object' && 'name' in error && error.name === 'AbortError') {
        return;
      }
      logError('Failed to load correspondence for editing', error);
      logError('Error loading correspondence:', error);
      const errorMessage = error instanceof Error && error.message ? error.message : ERROR_UNKNOWN;
      setLoadError(errorMessage);
      toast.error(`Failed to load correspondence: ${errorMessage}`, {
        description: editId ? `Could not load correspondence ${editId}` : 'Please try again or contact support',
      });
    } finally {
      if (!signal.aborted) {
        setLoadingCorrespondence(false);
      }
    }
  }, [editId, dispatch]);

  // Trigger load when editId, mounted, and authentication are ready
  useEffect(() => {
    if (!editId || !mounted || !currentUser?.id) return;
    void loadCorrespondenceForEdit();
  }, [editId, mounted, currentUser?.id, loadCorrespondenceForEdit]);

  // Set mounted on client — reference is server-generated as HQ/<tier>/<division>/<dept>/seq
  useEffect(() => {
    dispatch({ type: 'SET_MOUNTED', payload: true });
  }, []);

  // Auto-fetch the next reference preview for the selected office + classification.
  // The reference is read-only: the registering office always owns it.
  useEffect(() => {
    if (!mounted || editId) return;
    const incomingReference = formData.senderReference.trim();
    if (flowType === 'inward' && incomingReference) {
      setReferenceWarning(null);
      dispatch({
        type: "UPDATE_FORM_DATA",
        payload: { referenceNumber: incomingReference },
      });
      return;
    }
    if (!formData.owningOfficeId) {
      setReferenceWarning(null);
      dispatch({ type: "UPDATE_FORM_DATA", payload: { referenceNumber: "" } });
      return;
    }
    const params = new URLSearchParams({ owning_office: formData.owningOfficeId });
    if (formData.divisionId) params.set("division", formData.divisionId);
    if (formData.referenceClassificationCode) {
      params.set("classification", formData.referenceClassificationCode);
    }
    apiFetch<{
      reference_number?: string;
      warning?: string;
      scheme?: { classifications?: Array<{ code: string; label: string }> } | null;
    }>(`/correspondence/items/reference-preview/?${params.toString()}`)
      .then((res) => {
        const scheme = res?.scheme ?? null;
        setReferenceWarning(res?.warning || null);
        const options = scheme?.classifications ?? [];
        setReferenceClassifications(
          options.map((item) => ({ code: item.code, label: item.label }))
        );

        const selected = formData.referenceClassificationCode;
        const stillValid = options.some((item) => item.code === selected);
        if (options.length > 0 && !stillValid) {
          const preferred =
            options.find((item) => item.code === "AD")?.code ?? options[0].code;
          dispatch({
            type: "UPDATE_FORM_DATA",
            payload: { referenceClassificationCode: preferred },
          });
        } else if (options.length === 0 && selected) {
          dispatch({
            type: "UPDATE_FORM_DATA",
            payload: { referenceClassificationCode: "" },
          });
        }

        const preview = res?.reference_number;
        dispatch({
          type: "UPDATE_FORM_DATA",
          payload: { referenceNumber: typeof preview === "string" ? preview : "" },
        });
      })
      .catch(() => {
        setReferenceWarning("Could not load the reference preview. Try again.");
        dispatch({ type: "UPDATE_FORM_DATA", payload: { referenceNumber: "" } });
      });
  }, [
    mounted,
    editId,
    flowType,
    formData.senderReference,
    formData.owningOfficeId,
    formData.divisionId,
    formData.referenceClassificationCode,
  ]);

  // Draft auto-save hook - memoize callbacks to prevent infinite loops
  const handleDraftLoaded = useCallback((draft: { flowType?: FlowType; formData?: FormData; directorateDistribution?: string[]; divisionDistribution?: string[]; departmentDistribution?: string[] }) => {
    // Load draft data
    if (draft.flowType) {
      dispatch({ type: 'SET_FLOW_TYPE', payload: draft.flowType });
    }
    if (draft.formData) {
      // Legacy drafts can contain a stale/placeholder reference. Allocation is
      // always refreshed from the selected office after loading.
      dispatch({
        type: 'SET_FORM_DATA',
        payload: { ...draft.formData, referenceNumber: '' },
      });
    }
    dispatch({
      type: 'SET_DISTRIBUTIONS',
      payload: {
        directorates: draft.directorateDistribution || [],
        divisions: draft.divisionDistribution || [],
        departments: draft.departmentDistribution || [],
      },
    });
    dispatch({ type: 'SET_HAS_DRAFT', payload: true });
  }, []);

  const handleHasDraftChange = useCallback((hasDraft: boolean) => {
    dispatch({ type: 'SET_HAS_DRAFT', payload: hasDraft });
  }, []);

  const { clearDraft, restoredAt } = useDraftAutoSave(
    flowType,
    formData,
    distributions,
    mounted,
    handleDraftLoaded,
    handleHasDraftChange
  );

  // Memoized computations
  const directorateMap = useMemo(
    () => new Map(directorates.map((item) => [item.id as string, item.name])),
    [directorates]
  );

  const divisionMap = useMemo(
    () => new Map(divisions.map((item) => [item.id as string, item.name])),
    [divisions]
  );

  const departmentMap = useMemo(
    () => new Map(departments.map((item) => [item.id as string, item.name])),
    [departments]
  );

  const activeOffices = useMemo(
    () =>
      offices
        .filter((office) => office.isActive)
        .map((office) => ({
          ...office,
          directorateName: office.directorateId ? directorateMap.get(office.directorateId) : undefined,
          divisionName: office.divisionId ? divisionMap.get(office.divisionId) : undefined,
          departmentName: office.departmentId ? departmentMap.get(office.departmentId) : undefined,
        }))
        .sort((a, b) => a.name.localeCompare(b.name)),
    [offices, directorateMap, divisionMap, departmentMap]
  );

  const userOfficeMemberships = useMemo(
    () =>
      officeMemberships.filter(
        (membership) => membership.userId === currentUser?.id && membership.isActive
      ),
    [officeMemberships, currentUser?.id]
  );

  const membershipOffices = useMemo(() => {
    if (isSuperAdmin) return activeOffices;
    const membershipOfficeIds = new Set(userOfficeMemberships.map((membership) => membership.officeId));
    return activeOffices.filter((office) => membershipOfficeIds.has(office.id));
  }, [activeOffices, userOfficeMemberships, isSuperAdmin]);

  // Set primary office on mount (only on client after mounted)
  // Also auto-select if user has only one office membership
  useEffect(() => {
    if (!mounted || !currentUser || formData.owningOfficeId) return;
    
    // If user has only one office membership, auto-select it
    if (membershipOffices.length === 1) {
      dispatch({
        type: 'UPDATE_FORM_DATA',
        payload: {
          owningOfficeId: membershipOffices[0].id,
        },
      });
      return;
    }
    
    // Otherwise, try to find primary office membership
    const membership = officeMemberships.find(
      (item) => item.userId === currentUser.id && item.isPrimary && item.isActive
    );
    if (membership?.officeId) {
      dispatch({
        type: 'UPDATE_FORM_DATA',
        payload: {
          owningOfficeId: membership.officeId,
        },
      });
    }
  }, [mounted, currentUser, officeMemberships, formData.owningOfficeId, membershipOffices]);

  // Update sender name when flow type or office changes
  useEffect(() => {
    if (!mounted) return; // Only run after client mount
    if (flowType !== 'outward') {
      dispatch({
        type: 'UPDATE_FORM_DATA',
        payload: { dispatchDate: '', recipientName: '' },
      });
      return;
    }
    if (!formData.owningOfficeId) return;
    const office = activeOffices.find((entry) => entry.id === formData.owningOfficeId);
    if (!office) return;
    if (!formData.senderName || formData.senderName === office.name) {
      dispatch({ type: 'UPDATE_FORM_DATA', payload: { senderName: office.name || '' } });
    }
  }, [mounted, flowType, formData.owningOfficeId, formData.senderName, activeOffices]);



  // Handlers - MUST be called before any early returns
  const handleFormDataChange = useCallback((updates: Partial<FormData>) => {
    dispatch({ type: 'UPDATE_FORM_DATA', payload: updates });
  }, []);

  const handleErrorClear = useCallback((field: string) => {
    const newErrors = { ...errors };
    delete newErrors[field];
    dispatch({ type: 'SET_ERRORS', payload: newErrors });
  }, [errors]);

  const handleDistributionChange = useCallback(
    (type: 'directorates' | 'divisions' | 'departments', ids: string[]) => {
      dispatch({ type: 'UPDATE_DISTRIBUTION', payload: { type, ids } });
    },
    []
  );

  const handleDocumentFilesAdd = useCallback((files: File[]) => {
    dispatch({ type: 'ADD_DOCUMENT_FILES', payload: files });
  }, []);

  const handleDocumentFileRemove = useCallback((index: number) => {
    dispatch({ type: 'REMOVE_DOCUMENT_FILE', payload: index });
  }, []);

  const stepIndex = FORM_STEPS.findIndex((s) => s.id === currentStep);

  /** Forward navigation validates the step being left; going back never does. */
  const goToStep = useCallback(
    (nextStep: FormStep) => {
      if (nextStep === currentStep) return;
      if (validateOnStepChange) {
        const stepErrors = validateStep(
          currentStep,
          formData,
          flowType,
          documentFiles,
          distributions,
          linkedDocumentIds.length,
        );
        if (Object.keys(stepErrors).length > 0) {
          dispatch({ type: 'SET_ERRORS', payload: stepErrors });
          toast.error('Please fix the errors in the current step before moving on');
          return;
        }
      }
      dispatch({ type: 'SET_STEP', payload: nextStep });
    },
    [currentStep, formData, flowType, documentFiles, distributions, linkedDocumentIds, validateOnStepChange],
  );

  const goToNextStep = useCallback(() => {
    const next = FORM_STEPS[stepIndex + 1];
    if (next) goToStep(next.id);
  }, [goToStep, stepIndex]);

  const goToPrevStep = useCallback(() => {
    const previous = FORM_STEPS[stepIndex - 1];
    if (previous) dispatch({ type: 'SET_STEP', payload: previous.id });
  }, [stepIndex]);

  const handleClearDraft = useCallback(() => {
    setShowResetConfirm(true);
  }, []);

  const confirmClearDraft = useCallback(() => {
    clearDraft();
    dispatch({ type: 'RESET_FORM', payload: { owningOfficeId: formData.owningOfficeId } });
    dispatch({ type: 'SET_HAS_DRAFT', payload: false });
    setShowResetConfirm(false);
    toast.info('Draft cleared');
  }, [clearDraft, formData.owningOfficeId]);

  const handleSubmit = useCallback(
    async (event?: React.FormEvent<HTMLFormElement>) => {
      if (submittingRef.current) return;
      submittingRef.current = true;
      if (event) event.preventDefault();

      // Validate form
      const validationErrors = validateFormData(formData, flowType, documentFiles, distributions, linkedDocumentIds.length);
      if (Object.keys(validationErrors).length > 0) {
        dispatch({ type: 'SET_ERRORS', payload: validationErrors });
        toast.error('Please fix the errors in the form');

        // Navigate to step with errors
        if (
          validationErrors.subject ||
          validationErrors.owningOfficeId ||
          validationErrors.receivedDate ||
          validationErrors.letterDate ||
          validationErrors.dispatchDate
        ) {
          dispatch({ type: 'SET_STEP', payload: 'basics' });
        } else if (
          validationErrors.senderName ||
          validationErrors.senderOrganization ||
          validationErrors.recipientName ||
          validationErrors.distribution ||
          validationErrors.correspondenceSource
        ) {
          dispatch({ type: 'SET_STEP', payload: 'sender' });
        } else if (validationErrors.documentFiles) {
          dispatch({ type: 'SET_STEP', payload: 'documents' });
        }
        return;
      }

      dispatch({ type: 'SET_SUBMITTING', payload: true });

      const signal = getSignal();

      try {
        const formDataToSubmit = buildSubmissionFormData(formData, flowType, documentFiles, distributions);

        // Submit with retry logic - use PATCH for edit, POST for create
        const response = await fetchWithRetry(async () => {
          if (editId) {
            // Update existing correspondence
            return apiFetch<{ id?: string; reference_number?: string }>(
              `/correspondence/items/${editId}/`,
              {
                method: 'PATCH',
                body: formDataToSubmit,
                headers: {},
                signal,
              }
            );
          } else {
            // Create new correspondence
            return apiFetch<{ id?: string; reference_number?: string }>(
              '/correspondence/items/',
              {
                method: 'POST',
                body: formDataToSubmit,
                headers: {},
                signal,
              }
            );
          }
        });

        const correspondenceId = response?.id || editId;

        if (correspondenceId && flowType === 'outward') {
          await createDistributionEntries(
            correspondenceId,
            distributions,
            (path, options) => apiFetch(path, { ...options, signal }),
            logError
          );
        }

        if (correspondenceId && linkedDocumentIds.length > 0) {
          await Promise.all(
            linkedDocumentIds.map((docId) =>
              apiFetch('/correspondence/document-links/', {
                method: 'POST',
                body: JSON.stringify({ correspondence: correspondenceId, document: docId }),
                signal,
              }).catch((err) => logError('Failed to link document', err))
            )
          );
        }

        await syncFromApi();
        clearDraft();
        dispatch({ type: 'SET_HAS_DRAFT', payload: false });

        // Reset form only if creating new (not editing)
        if (!editId) {
          dispatch({ type: 'RESET_FORM', payload: { owningOfficeId: formData.owningOfficeId } });
        }

        const referenceNumber = response?.reference_number ?? formData.referenceNumber;
        const successMessage = editId 
          ? 'Correspondence updated successfully' 
          : 'Correspondence registered successfully';
        
        toast.success(successMessage, {
          description: `Reference: ${referenceNumber}`,
          action: {
            label: 'View',
            onClick: () => router.push(`/correspondence/${correspondenceId}`),
          },
        });

        setTimeout(() => {
          // Redirect to My Sent if editing, otherwise to detail page
          if (editId) {
            router.push(`/correspondence/${correspondenceId}`);
          } else {
            router.push(`/correspondence/${correspondenceId}`);
          }
        }, 1500);
      } catch (error: unknown) {
        // Handle authentication errors
        if (handleAuthenticationError(error)) {
          return;
        }

        // Handle abort errors gracefully
        if (error && typeof error === 'object' && 'name' in error && error.name === 'AbortError') {
          return;
        }

        const description = (error && typeof error === 'object' && 'message' in error && typeof (error instanceof Error ? error.message : ERROR_UNKNOWN) === 'string') ? (error instanceof Error ? error.message : ERROR_UNKNOWN) : (editId ? 'Unable to update correspondence' : 'Unable to register correspondence');
        const existingCorrespondenceId = getExistingCorrespondenceId(error);
        if (existingCorrespondenceId) {
          toast.error(description, {
            description: 'This document is already registered in ECM.',
            duration: 12000,
            action: {
              label: 'Open existing record',
              onClick: () => router.push(`/correspondence/${existingCorrespondenceId}`),
            },
          });
        } else {
          toast.error(description);
        }
        logError(editId ? 'Failed to update correspondence' : 'Failed to register correspondence', error);
      } finally {
        dispatch({ type: 'SET_SUBMITTING', payload: false });
        submittingRef.current = false;
      }
    },
    [formData, flowType, documentFiles, distributions, linkedDocumentIds, fetchWithRetry, clearDraft, router, syncFromApi, editId]
  );

  // Permission check - MUST be after all hooks but before early returns
  const isSuperAdminFallback = isSuperAdmin;

  const shouldAllowAccess =
    isSuperAdminFallback ||
    permissions.canRegisterCorrespondence;

  return (
    <>
      {!mounted ? (
        <div className="container mx-auto p-6">
          <div className="space-y-6">
            <div className="h-8 w-64 bg-muted animate-pulse rounded" />
            <div className="h-4 w-96 bg-muted animate-pulse rounded" />
            <div className="grid gap-6 lg:grid-cols-3">
              <div className="lg:col-span-2 space-y-4">
                <div className="h-48 bg-muted animate-pulse rounded-lg" />
                <div className="h-96 bg-muted animate-pulse rounded-lg" />
              </div>
              <div className="h-64 bg-muted animate-pulse rounded-lg" />
            </div>
          </div>
        </div>
      ) : !mounted || !currentUser ? (
        <div className="container mx-auto p-6">
          <div className="flex items-center justify-center py-20">
            <div className="text-center space-y-4">
              <Loader2 className="h-8 w-8 animate-spin mx-auto text-primary-text" />
              <p className="text-muted-foreground">Verifying permissions...</p>
            </div>
          </div>
        </div>
      ) : !shouldAllowAccess ? (
        <div className="container mx-auto p-6">
          <PermissionDeniedCard
            title="Registration Restricted"
            check={registerPermission}
            loading={registerPermissionLoading}
            fallbackMessage="You do not have permission to register correspondence."
            onBack={() => router.push('/correspondence/inbox')}
            backLabel="Back to Inbox"
          />
        </div>
      ) : (
        <ErrorBoundary>
          <div className="container mx-auto px-4 py-4 md:px-6 md:py-5 flex-1">
        {/* One column: the form is the page. */}
        <div className="mx-auto w-full max-w-5xl space-y-4">
        <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-2">
          <div className="min-w-0">
            <h1 className={appType.pageTitleList}>
              {editId ? 'Edit Correspondence' : 'Register Correspondence'}
            </h1>
            <p className={appType.pageSubtitle}>
              {editId
                ? 'Update correspondence details and dispatch'
                : 'Capture and register inward or outward correspondence from your office'}
            </p>
          </div>
          <div className="ml-auto flex shrink-0 items-center gap-1">
            {hasDraft && !editId ? (
              <Button
                type="button"
                variant="ghost"
                size="sm"
                onClick={handleClearDraft}
                className="text-muted-foreground hover:text-destructive"
              >
                <Trash2 className="h-3.5 w-3.5" />
                Discard draft
              </Button>
            ) : null}
          </div>
        </div>

        {restoredAt && !editId && (
          <p className="flex items-center gap-1.5 text-xs text-muted-foreground">
            <History className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
            Draft restored from{' '}
            {new Date(restoredAt).toLocaleString(undefined, {
              day: '2-digit',
              month: 'short',
              hour: '2-digit',
              minute: '2-digit',
            })}
          </p>
        )}

        {/* Flow, office, reference — one compact row instead of a card. */}
        <OfficeSelectionCard
          offices={membershipOffices}
          selectedOfficeId={formData.owningOfficeId}
          flowType={flowType}
          error={errors.owningOfficeId}
          referenceNumber={formData.referenceNumber}
          onOfficeSelect={(officeId) => {
            dispatch({
              type: 'UPDATE_FORM_DATA',
              payload: {
                owningOfficeId: officeId,
                referenceNumber: '',
              },
            });
            if (errors.owningOfficeId) handleErrorClear('owningOfficeId');
          }}
          onFlowTypeChange={(newFlowType) => {
            dispatch({ type: 'SET_FLOW_TYPE', payload: newFlowType });
          }}
        />

            {loadingCorrespondence ? (
              <div className="rounded-2xl border border-border py-12 text-center">
                <Loader2 className="h-8 w-8 animate-spin mx-auto mb-4 text-primary-text" />
                <p className="text-muted-foreground">Loading correspondence...</p>
              </div>
            ) : loadError ? (
              <div className="rounded-2xl border border-border py-12 text-center">
                <AlertCircle className="h-12 w-12 mx-auto mb-4 text-destructive" />
                <h3 className="text-lg font-semibold mb-2">Failed to Load Correspondence</h3>
                <p className="text-muted-foreground mb-2">{loadError}</p>
                <p className="text-sm text-muted-foreground mb-4">
                  The correspondence may have been deleted or you may not have permission to edit it.
                </p>
                <div className="flex gap-2 justify-center">
                  <Button variant="outline" size="sm" onClick={() => router.push('/correspondence/my-sent')}>
                    <ArrowLeft className="h-4 w-4 mr-2" />
                    Back to Sent
                  </Button>
                  <Button variant="outline" size="sm" onClick={() => {
                    setLoadError(null);
                    void loadCorrespondenceForEdit();
                  }}>
                    <RefreshCw className="h-4 w-4 mr-2" />
                    Retry
                  </Button>
                </div>
              </div>
            ) : (
              <form onSubmit={handleSubmit} className="space-y-3">
                {/* Steps are page chrome, not tabs inside a card. */}
                <div data-step-tabs className="flex flex-wrap items-center gap-1">
                  {FORM_STEPS.map((step, index) => {
                    const active = step.id === currentStep;
                    return (
                      <button
                        key={step.id}
                        type="button"
                        onClick={() => goToStep(step.id)}
                        aria-current={active ? 'step' : undefined}
                        className={cn(
                          'inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs transition-colors',
                          active
                            ? 'bg-foreground/[0.06] font-medium text-foreground'
                            : 'text-muted-foreground hover:bg-accent hover:text-foreground',
                        )}
                      >
                        <span
                          className={cn(
                            'flex h-4 w-4 items-center justify-center rounded-full text-[10px] tabular-nums',
                            active
                              ? 'bg-primary text-primary-foreground'
                              : 'bg-muted text-muted-foreground',
                          )}
                          aria-hidden="true"
                        >
                          {index + 1}
                        </span>
                        {step.label}
                      </button>
                    );
                  })}
                </div>

                {/* One surface, one step at a time. */}
                <section className="overflow-hidden rounded-2xl border border-border bg-background">
                  <div className="p-4 sm:p-5">
                    {currentStep === 'basics' && (
                      <BasicInfoStep
                        formData={formData}
                        referenceClassifications={referenceClassifications}
                        referenceWarning={referenceWarning}
                        flowType={flowType}
                        errors={errors}
                        onFormDataChange={handleFormDataChange}
                        onErrorClear={handleErrorClear}
                        onNext={goToNextStep}
                      />
                    )}
                    {currentStep === 'sender' && (
                      <PartiesStep
                        formData={formData}
                        flowType={flowType}
                        distributions={distributions}
                        directorates={directorates}
                        divisions={divisions}
                        departments={departments}
                        errors={errors}
                        onFormDataChange={handleFormDataChange}
                        onDistributionChange={handleDistributionChange}
                        onErrorClear={handleErrorClear}
                        onPrev={goToPrevStep}
                        onNext={goToNextStep}
                      />
                    )}
                    {currentStep === 'documents' && (
                      <DocumentsStep
                        formData={formData}
                        documentFiles={documentFiles}
                        linkedDocumentIds={linkedDocumentIds}
                        errors={errors}
                        submitting={submitting}
                        onFormDataChange={handleFormDataChange}
                        onDocumentFilesAdd={handleDocumentFilesAdd}
                        onDocumentFileRemove={handleDocumentFileRemove}
                        onLinkedDocsChange={(ids) => dispatch({ type: 'SET_LINKED_DOCUMENTS', payload: ids })}
                        onErrorClear={handleErrorClear}
                        onPrev={goToPrevStep}
                        onSubmit={() => handleSubmit()}
                      />
                    )}
                  </div>
                </section>
              </form>
            )}
        </div>
        </div>
        <ConfirmDialog
          open={showResetConfirm}
          onOpenChange={setShowResetConfirm}
          title="Discard this draft?"
          description="Every field is cleared and the saved draft is removed. This cannot be undone."
          confirmLabel="Discard draft"
          tone="destructive"
          onConfirm={confirmClearDraft}
        />
      </ErrorBoundary>
    )}
  </>
  );
};

const CorrespondenceRegister = () => (
  <Suspense fallback={null}>
    <CorrespondenceProvider>
      <CorrespondenceRegisterForm />
    </CorrespondenceProvider>
  </Suspense>
);

export default CorrespondenceRegister;

