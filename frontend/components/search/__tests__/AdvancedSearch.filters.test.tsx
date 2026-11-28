import React from 'react';
import { cleanup, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const searchMock = vi.hoisted(() => vi.fn());

vi.mock('@/lib/api/search', () => ({
  search: searchMock,
  getSearchSuggestions: vi.fn().mockResolvedValue([]),
  createSavedSearch: vi.fn(),
  getSavedSearches: vi.fn().mockResolvedValue([]),
  getSearchHistory: vi.fn().mockResolvedValue([]),
}));

vi.mock('@/hooks/use-organization-catalogs', () => ({
  useOrganizationCatalogs: () => ({ divisions: [], departments: [] }),
}));

vi.mock('@/hooks/use-user-lookup', () => ({
  useUserLookup: () => new Map(),
}));

import { AdvancedSearch } from '../AdvancedSearch';

class ResizeObserverMock {
  observe() {}
  unobserve() {}
  disconnect() {}
}

beforeEach(() => {
  vi.stubGlobal('ResizeObserver', ResizeObserverMock);
  HTMLElement.prototype.hasPointerCapture = vi.fn(() => false);
  HTMLElement.prototype.setPointerCapture = vi.fn();
  HTMLElement.prototype.releasePointerCapture = vi.fn();
  HTMLElement.prototype.scrollIntoView = vi.fn();
  searchMock.mockReset();
  searchMock.mockResolvedValue({
    results: [],
    total_count: 0,
    limit: 50,
    offset: 0,
    has_more: false,
  });
  window.history.replaceState({}, '', '/');
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  delete (HTMLElement.prototype as Partial<HTMLElement>).scrollIntoView;
});

describe('AdvancedSearch compact filters', () => {
  it('keeps the filter fields behind the Filters control', async () => {
    render(<AdvancedSearch context="all" />);

    expect(screen.queryByRole('combobox', { name: 'Filter by document type' })).toBeNull();
    expect(screen.getByRole('button', { name: 'Filters' })).toBeTruthy();
  });

  it('keeps the filter panel within the available viewport height while preserving its footer', async () => {
    const user = userEvent.setup();
    render(<AdvancedSearch context="correspondence" />);

    await user.click(screen.getByRole('button', { name: 'Filters' }));

    const panel = await screen.findByRole('dialog');
    const fields = panel.querySelector('.overflow-y-auto');
    const footer = screen.getByRole('button', { name: 'Apply filters' }).parentElement;

    expect(panel.className).toContain('max-h-[var(--radix-popover-content-available-height)]');
    expect(fields?.className).toContain('min-h-0');
    expect(footer).not.toBe(fields);
  });

  it('applies a filter from the popover and reports it on the control', async () => {
    const user = userEvent.setup();
    render(<AdvancedSearch context="all" />);

    await user.click(screen.getByRole('button', { name: 'Filters' }));
    await user.click(await screen.findByRole('combobox', { name: 'Filter by document type' }));
    await user.click(await screen.findByRole('option', { name: 'Memo' }));
    await user.click(screen.getByRole('button', { name: 'Apply filters' }));

    await waitFor(() => expect(searchMock).toHaveBeenCalledTimes(1));
    expect(searchMock.mock.calls[0][0]).toEqual(
      expect.objectContaining({
        query: undefined,
        filters: { document_type: 'memo' },
        search_type: 'all',
        offset: 0,
      }),
    );
    expect(await screen.findByRole('button', { name: 'Filters, 1 active' })).toBeTruthy();
  });

  it('resets applied filters without firing a search for an empty form', async () => {
    const user = userEvent.setup();
    render(<AdvancedSearch context="all" />);

    await user.click(screen.getByRole('button', { name: 'Filters' }));
    await user.click(await screen.findByRole('combobox', { name: 'Filter by status' }));
    await user.click(await screen.findByRole('option', { name: 'Pending' }));
    await user.click(screen.getByRole('button', { name: 'Apply filters' }));
    await waitFor(() => expect(searchMock).toHaveBeenCalledTimes(1));

    await user.click(screen.getByRole('button', { name: 'Filters, 1 active' }));
    await user.click(screen.getByRole('button', { name: 'Reset' }));

    expect(screen.getByRole('button', { name: 'Filters' })).toBeTruthy();
    expect(searchMock).toHaveBeenCalledTimes(1);
  });
});
