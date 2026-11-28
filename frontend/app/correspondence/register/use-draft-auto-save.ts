"use client";

import { useEffect, useRef, useCallback, useState } from 'react';
import { REGISTER_CONSTANTS } from './register-constants';
import { logError } from '@/lib/client-logger';
import { FormData, FlowType, DistributionState } from './register-utils';
import { apiFetch } from '@/lib/api-client';
import { invalidateSidebarCounts } from '@/hooks/use-sidebar-counts';

interface DraftData {
  flowType: FlowType;
  formData: FormData;
  directorateDistribution: string[];
  divisionDistribution: string[];
  departmentDistribution: string[];
  savedAt: string;
}

interface ServerDraft {
  id: string;
  form_data: Record<string, unknown>;
  draft_type: string;
  created_at: string;
  updated_at: string;
}

const SERVER_SAVE_DEBOUNCE_MS = 3000;

/**
 * A draft only exists once the user has typed something. Selecting an office is
 * automatic, so it must not create one — that used to leave every visit with a
 * "draft from an earlier visit" banner and a server row per session.
 */
const draftSignature = (draft: {
  formData: FormData;
  directorateDistribution: string[];
  divisionDistribution: string[];
  departmentDistribution: string[];
}) => {
  const f = draft.formData;
  return JSON.stringify([
    f.subject?.trim() ?? '',
    f.senderName?.trim() ?? '',
    f.senderOrganization?.trim() ?? '',
    f.senderReference?.trim() ?? '',
    f.recipientName?.trim() ?? '',
    f.remarks?.trim() ?? '',
    f.letterDate ?? '',
    f.dispatchDate ?? '',
    f.receivedDate ?? '',
    draft.directorateDistribution.length,
    draft.divisionDistribution.length,
    draft.departmentDistribution.length,
  ]);
};

const hasUserContent = (draft: {
  formData: FormData;
  directorateDistribution: string[];
  divisionDistribution: string[];
  departmentDistribution: string[];
}) => {
  const f = draft.formData;
  return Boolean(
    (f.subject && f.subject.trim().length > 2) ||
      (f.senderName && f.senderName.trim()) ||
      (f.senderOrganization && f.senderOrganization.trim()) ||
      (f.senderReference && f.senderReference.trim()) ||
      (f.recipientName && f.recipientName.trim()) ||
      (f.remarks && f.remarks.trim()) ||
      draft.directorateDistribution.length ||
      draft.divisionDistribution.length ||
      draft.departmentDistribution.length
  );
};

export const useDraftAutoSave = (
  flowType: FlowType,
  formData: FormData,
  distributions: DistributionState,
  mounted: boolean,
  onDraftLoaded?: (draft: DraftData) => void,
  onHasDraftChange?: (hasDraft: boolean) => void
) => {
  const timeoutRef = useRef<NodeJS.Timeout | null>(null);
  const serverTimeoutRef = useRef<NodeJS.Timeout | null>(null);
  const hasLoadedDraftRef = useRef(false);
  const draftIdRef = useRef<string | null>(null);
  /** Signature of the state the user started from; unchanged state is never persisted. */
  const cleanSignatureRef = useRef<string | null>(null);
  const [restoredAt, setRestoredAt] = useState<string | null>(null);

  const snapshot = useCallback(
    () => ({
      flowType,
      formData,
      directorateDistribution: distributions.directorates,
      divisionDistribution: distributions.divisions,
      departmentDistribution: distributions.departments,
      savedAt: new Date().toISOString(),
    }),
    [flowType, formData, distributions]
  );

  const saveDraftToServer = useCallback(async (data: DraftData) => {
    try {
      const method = draftIdRef.current ? 'PATCH' : 'POST';
      const url = draftIdRef.current
        ? `/correspondence/drafts/${draftIdRef.current}/`
        : '/correspondence/drafts/';

      const body: Record<string, unknown> = {
        form_data: data,
        draft_type: 'registration',
      };

      if (data.formData.subject) {
        body.subject = data.formData.subject;
      }

      const result = await apiFetch<{ id: string }>(url, {
        method,
        body: JSON.stringify(body),
      });

      if (result?.id) {
        draftIdRef.current = result.id;
      }

      invalidateSidebarCounts();
    } catch (err) {
      console.warn('Failed to save draft to server', err);
    }
  }, []);

  const loadServerDraft = useCallback(async () => {
    try {
      const drafts = await apiFetch<{ results: ServerDraft[] }>(
        '/correspondence/drafts/?draft_type=registration&ordering=-updated_at'
      );

      if (!drafts?.results?.length) return;

      const latest = drafts.results[0];
      draftIdRef.current = latest.id;

      const draft = latest.form_data as unknown as DraftData;

      if (!hasUserContent(draft)) return;

      const localDraft = localStorage.getItem(REGISTER_CONSTANTS.DRAFT_KEY);
      if (localDraft) {
        try {
          const local = JSON.parse(localDraft) as DraftData;
          const serverTime = new Date(latest.updated_at).getTime();
          const localTime = new Date(local.savedAt).getTime();
          if (localTime > serverTime) {
            return;
          }
        } catch {
          // fall through to server draft
        }
      }

      onDraftLoaded?.(draft);
      onHasDraftChange?.(true);
      cleanSignatureRef.current = draftSignature(draft);
      setRestoredAt(draft.savedAt || latest.updated_at);
    } catch (err) {
      logError('Failed to load server draft:', err);
    }
  }, [onDraftLoaded, onHasDraftChange]);

  // Load draft on mount (localStorage first, then server) — only if it has content.
  useEffect(() => {
    if (!mounted || hasLoadedDraftRef.current) return;
    hasLoadedDraftRef.current = true;

    const savedDraft = localStorage.getItem(REGISTER_CONSTANTS.DRAFT_KEY);
    if (savedDraft) {
      try {
        const draft = JSON.parse(savedDraft) as DraftData;
        if (!hasUserContent(draft)) {
          localStorage.removeItem(REGISTER_CONSTANTS.DRAFT_KEY);
        } else {
          onDraftLoaded?.(draft);
          onHasDraftChange?.(true);
          cleanSignatureRef.current = draftSignature(draft);
          setRestoredAt(draft.savedAt);
        }
      } catch (err) {
        logError('Failed to load draft:', err);
        localStorage.removeItem(REGISTER_CONSTANTS.DRAFT_KEY);
      }
    }

    void loadServerDraft();
  }, [mounted, onDraftLoaded, onHasDraftChange, loadServerDraft]);

  // Remember the starting point once the auto-selected office has settled, so
  // merely opening the page never counts as a change worth saving.
  useEffect(() => {
    if (!mounted || cleanSignatureRef.current !== null) return;
    const timer = setTimeout(() => {
      cleanSignatureRef.current = draftSignature(snapshot());
    }, 0);
    return () => clearTimeout(timer);
  }, [mounted, snapshot]);

  // Persist locally, only once the form differs from the state we started in.
  useEffect(() => {
    if (!mounted) return;

    if (timeoutRef.current) {
      clearTimeout(timeoutRef.current);
    }

    timeoutRef.current = setTimeout(() => {
      const draft = snapshot();
      if (!hasUserContent(draft)) {
        localStorage.removeItem(REGISTER_CONSTANTS.DRAFT_KEY);
        onHasDraftChange?.(false);
        return;
      }
      // Untouched since load: keep whatever draft is already stored.
      if (draftSignature(draft) === cleanSignatureRef.current) return;
      localStorage.setItem(REGISTER_CONSTANTS.DRAFT_KEY, JSON.stringify(draft));
      onHasDraftChange?.(true);
    }, REGISTER_CONSTANTS.DRAFT_SAVE_DEBOUNCE_MS);

    return () => {
      if (timeoutRef.current) {
        clearTimeout(timeoutRef.current);
      }
    };
  }, [mounted, snapshot, onHasDraftChange]);

  // Persist to the server with a longer debounce, on the same condition.
  useEffect(() => {
    if (!mounted) return;

    if (serverTimeoutRef.current) {
      clearTimeout(serverTimeoutRef.current);
    }

    serverTimeoutRef.current = setTimeout(() => {
      const draft = snapshot();
      if (!hasUserContent(draft) || draftSignature(draft) === cleanSignatureRef.current) return;
      void saveDraftToServer(draft);
    }, SERVER_SAVE_DEBOUNCE_MS);

    return () => {
      if (serverTimeoutRef.current) {
        clearTimeout(serverTimeoutRef.current);
      }
    };
  }, [mounted, snapshot, saveDraftToServer]);

  const clearDraft = useCallback(() => {
    localStorage.removeItem(REGISTER_CONSTANTS.DRAFT_KEY);
    if (timeoutRef.current) {
      clearTimeout(timeoutRef.current);
    }
    if (serverTimeoutRef.current) {
      clearTimeout(serverTimeoutRef.current);
    }
    if (draftIdRef.current) {
      apiFetch(`/correspondence/drafts/${draftIdRef.current}/`, {
        method: 'DELETE',
      }).catch(() => {});
      draftIdRef.current = null;
    }
    setRestoredAt(null);
    // The cleared form is the new baseline, so it is not re-saved immediately.
    cleanSignatureRef.current = null;
    invalidateSidebarCounts();
  }, []);

  return { clearDraft, restoredAt };
};
