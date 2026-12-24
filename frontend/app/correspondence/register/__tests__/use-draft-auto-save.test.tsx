import { act, cleanup, renderHook } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { REGISTER_CONSTANTS } from '../register-constants';
import { createInitialFormData } from '../register-utils';

const mocks = vi.hoisted(() => ({
  apiFetch: vi.fn(),
  invalidateSidebarCounts: vi.fn(),
  logError: vi.fn(),
}));

vi.mock('@/lib/api-client', () => ({ apiFetch: mocks.apiFetch }));
vi.mock('@/hooks/use-sidebar-counts', () => ({ invalidateSidebarCounts: mocks.invalidateSidebarCounts }));
vi.mock('@/lib/client-logger', () => ({ logError: mocks.logError }));

import { useDraftAutoSave } from '../use-draft-auto-save';

const distributions = { directorates: [], divisions: [], departments: [] };
const storage = new Map<string, string>();

type HookProps = { subject: string; officeId: string; mounted: boolean };

const renderDraftHook = (initialProps: Partial<HookProps> = {}) =>
  renderHook(
    ({ subject, officeId, mounted }: HookProps) =>
      useDraftAutoSave(
        'inward',
        { ...createInitialFormData(officeId), subject },
        distributions,
        mounted,
      ),
    { initialProps: { subject: '', officeId: '', mounted: false, ...initialProps } },
  );

describe('useDraftAutoSave', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    storage.clear();
    vi.stubGlobal('localStorage', {
      getItem: (key: string) => storage.get(key) ?? null,
      setItem: (key: string, value: string) => storage.set(key, value),
      removeItem: (key: string) => storage.delete(key),
      clear: () => storage.clear(),
    });
    mocks.apiFetch.mockReset();
    mocks.apiFetch.mockImplementation(async (path: string, options?: { method?: string }) => {
      if (!options?.method) return { results: [] };
      if (options.method === 'POST') return { id: 'server-draft-1' };
      return undefined;
    });
  });

  afterEach(() => {
    cleanup();
    vi.runOnlyPendingTimers();
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it('does not create a draft when the page opens and auto-selects an office', async () => {
    const { rerender } = renderDraftHook();

    // The page mounts, then the user's primary office arrives and is selected.
    rerender({ subject: '', officeId: '', mounted: true });
    rerender({ subject: '', officeId: 'office-1', mounted: true });

    await act(async () => {
      await vi.advanceTimersByTimeAsync(4000);
    });

    expect(localStorage.getItem(REGISTER_CONSTANTS.DRAFT_KEY)).toBeNull();
    expect(mocks.apiFetch).not.toHaveBeenCalledWith(
      '/correspondence/drafts/',
      expect.objectContaining({ method: 'POST' }),
    );
  });

  it('discards a typed draft from local storage and the server', async () => {
    const { result, rerender } = renderDraftHook({ officeId: 'office-1', mounted: true });

    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });
    rerender({ subject: 'Typed subject', officeId: 'office-1', mounted: true });

    await act(async () => {
      await vi.advanceTimersByTimeAsync(3000);
    });

    expect(JSON.parse(localStorage.getItem(REGISTER_CONSTANTS.DRAFT_KEY) ?? 'null'))
      .toMatchObject({ formData: { subject: 'Typed subject' } });
    expect(mocks.apiFetch).toHaveBeenCalledWith(
      '/correspondence/drafts/',
      expect.objectContaining({ method: 'POST' }),
    );

    await act(async () => {
      result.current.clearDraft();
    });
    await act(async () => {
      await Promise.resolve();
    });

    expect(localStorage.getItem(REGISTER_CONSTANTS.DRAFT_KEY)).toBeNull();
    expect(mocks.apiFetch).toHaveBeenCalledWith(
      '/correspondence/drafts/server-draft-1/',
      expect.objectContaining({ method: 'DELETE' }),
    );
  });
});
