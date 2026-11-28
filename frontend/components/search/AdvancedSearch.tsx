"use client";

import { useState, useEffect, useMemo, useRef } from 'react';
import { useAbortController } from '@/hooks/use-abort-controller';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Switch } from '@/components/ui/switch';
import { Label } from '@/components/ui/label';
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover';
import { toast } from "@/components/ui/sonner";
import {
  Search,
  BookmarkPlus,
  FileText,
  Mail,
  Loader2,
  FolderTree,
  SlidersHorizontal,
  X,
  RotateCcw,
} from 'lucide-react';
import {
  search,
  getSearchSuggestions,
  createSavedSearch,
  getSavedSearches,
  getSearchHistory,
  type SearchRequest,
  type SearchResult,
  type SearchResponse,
  type SearchScope,
  type UnifiedSearchResult,
  type SavedSearch,
  type SearchHistory,
} from '@/lib/api/search';
import { logError } from '@/lib/client-logger';
import { SENSITIVITY_OPTIONS } from '@/lib/constants';
import { useDebounce } from '@/hooks/use-debounce';
import { useOrganizationCatalogs } from '@/hooks/use-organization-catalogs';
import { usePaginatedUserSearch } from '@/hooks/use-paginated-user-search';
import { useUserLookup } from '@/hooks/use-user-lookup';
import { formatDate } from '@/lib/correspondence-helpers';
import { highlightText } from '@/lib/search-highlight';
import { useKeyboardShortcuts } from '@/hooks/use-keyboard-shortcuts';
import { isRecord } from '@/lib/type-utils';
import { buildSearchHighlightParams } from '@/lib/search-highlight';
import { unitsInScope } from '@/lib/search-scope';

interface AdvancedSearchProps {
  onResultSelect?: (result: Record<string, unknown>, query: string) => void;
  context?: 'all' | 'documents' | 'correspondence' | 'cases';
  /** Boundary the server applies; unit filters never offer anything outside it. */
  scope?: SearchScope | null;
}

const isUnifiedSearchResult = (value: unknown): value is UnifiedSearchResult =>
  isRecord(value) && ('documents' in value || 'correspondence' in value || 'cases' in value);

type SearchType = 'documents' | 'correspondence' | 'cases' | 'all';
type SearchFilters = NonNullable<SearchRequest['filters']>;

/** Values a click or URL can search with before React state has caught up. */
interface SearchOverrides {
  query?: string;
  filters?: SearchFilters;
  searchType?: SearchType;
}

const DATE_PRESETS: Record<string, { from: string; to: string }> = (() => {
  const today = new Date();
  const iso = (date: Date) => date.toISOString().split('T')[0];
  return {
    today: { from: iso(today), to: iso(today) },
    this_week: { from: iso(new Date(today.getTime() - 7 * 24 * 60 * 60 * 1000)), to: iso(today) },
    this_month: { from: iso(new Date(today.getFullYear(), today.getMonth(), 1)), to: iso(today) },
    last_month: {
      from: iso(new Date(today.getFullYear(), today.getMonth() - 1, 1)),
      to: iso(new Date(today.getFullYear(), today.getMonth(), 0)),
    },
    this_year: { from: iso(new Date(today.getFullYear(), 0, 1)), to: iso(today) },
    last_year: {
      from: iso(new Date(today.getFullYear() - 1, 0, 1)),
      to: iso(new Date(today.getFullYear() - 1, 11, 31)),
    },
  };
})();

/** A date range is one filter, not two, and empty values never count. */
const countActiveFilters = (values: SearchFilters | undefined): number => {
  if (!values) return 0;
  let count = 0;
  let hasDateRange = false;
  for (const [key, value] of Object.entries(values)) {
    if (value === undefined || value === null || value === '') continue;
    if (Array.isArray(value) && value.length === 0) continue;
    if (key === 'date_from' || key === 'date_to') {
      hasDateRange = true;
      continue;
    }
    count += 1;
  }
  return count + (hasDateRange ? 1 : 0);
};

const DOCUMENT_TYPE_OPTIONS = [
  { value: 'memo', label: 'Memo' },
  { value: 'letter', label: 'Letter' },
  { value: 'circular', label: 'Circular' },
  { value: 'policy', label: 'Policy' },
  { value: 'report', label: 'Report' },
  { value: 'form', label: 'Form' },
];

const STATUS_OPTIONS = [
  { value: 'draft', label: 'Draft' },
  { value: 'published', label: 'Published' },
  { value: 'archived', label: 'Archived' },
  { value: 'pending', label: 'Pending' },
  { value: 'in-progress', label: 'In progress' },
  { value: 'completed', label: 'Completed' },
];

const dateText = (value: unknown): string => {
  if (typeof value !== 'string' || !value) return '';
  try {
    return formatDate(value);
  } catch {
    return '';
  }
};

const typeLabel = (type: string, documentType: unknown): string => {
  if (type === 'case') return 'Case';
  if (type === 'correspondence') return 'Correspondence';
  return typeof documentType === 'string' && documentType
    ? documentType.charAt(0).toUpperCase() + documentType.slice(1)
    : 'Document';
};

const referenceText = (result: Record<string, unknown>, isCase: boolean): string => {
  const ref = isCase ? result.case_number : result.reference_number;
  return typeof ref === 'string' || typeof ref === 'number' ? String(ref) : '';
};

const authorText = (result: Record<string, unknown>): string => {
  if (typeof result.author === 'string') return result.author;
  if (isRecord(result.author) && typeof result.author.name === 'string') return result.author.name;
  return '';
};

function FilterField({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="min-w-0 space-y-1.5">
      <span className="block text-[11px] font-medium text-muted-foreground">{label}</span>
      {children}
    </div>
  );
}

export const AdvancedSearch = ({ onResultSelect, context, scope }: AdvancedSearchProps) => {
  const { divisions: catalogDivisions, departments: catalogDepartments } =
    useOrganizationCatalogs('divisions', 'departments');
  // A unit outside the search boundary could only produce an empty page, so the
  // filters never offer one.
  const divisions = unitsInScope(catalogDivisions, scope?.division_ids);
  const departments = unitsInScope(catalogDepartments, scope?.department_ids);
  const [authorFilterOpen, setAuthorFilterOpen] = useState(false);
  const [query, setQuery] = useState('');
  const [filters, setFilters] = useState<SearchFilters>({});
  const [filtersOpen, setFiltersOpen] = useState(false);
  const searchInputRef = useRef<HTMLInputElement | null>(null);
  const {
    query: authorSearchQuery,
    setQuery: setAuthorSearchQuery,
    users: authorUsers,
    loading: authorsLoading,
    loadingMore: authorsLoadingMore,
    error: authorsError,
    hasMore: hasMoreAuthors,
    loadMore: loadMoreAuthors,
  } = usePaginatedUserSearch({ enabled: authorFilterOpen, pageSize: 50 });
  const selectedAuthorId = filters.author_id;
  const selectedAuthorLookup = useUserLookup(selectedAuthorId ? [selectedAuthorId] : []);
  const selectedAuthorName = selectedAuthorId
    ? selectedAuthorLookup.get(selectedAuthorId)?.name ?? 'Selected author'
    : 'All authors';
  const [searchType, setSearchType] = useState<SearchType>(
    context === 'all' || !context ? 'all' : context
  );
  const [searchMode, setSearchMode] = useState<'keyword' | 'semantic'>('keyword');
  const [results, setResults] = useState<SearchResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [suggestions, setSuggestions] = useState<string[]>([]);
  const [savedSearches, setSavedSearches] = useState<SavedSearch[]>([]);
  const [searchHistory, setSearchHistory] = useState<SearchHistory[]>([]);
  const pageSize = 50;
  // The page the server last returned is the source of truth, so a reset and a
  // load-more can never disagree about where the next page starts.
  const page = Math.floor((results?.offset ?? 0) / pageSize);
  const { getSignal } = useAbortController();
  const { getSignal: getSuggestionsSignal, reset: resetSuggestions } = useAbortController();
  const inFlightRequestRef = useRef<string | null>(null);
  // Raw text the user last typed; programmatic query changes (tag chip, history,
  // saved search) must not trigger a search-as-you-type request.
  const lastTypedQueryRef = useRef('');
  // Query text of the last submitted search, so the typing pause does not repeat it.
  const lastSubmittedQueryRef = useRef('');
  // Text an explicit submit closed autocomplete for; only that submit suppresses it.
  const dismissedSuggestionsForRef = useRef('');

  const debouncedQuery = useDebounce(query, 300);

  const activeFilterCount = countActiveFilters(filters);
  const hasFilters = activeFilterCount > 0;
  // URL-supplied or saved filters can carry a range no preset describes; show
  // that honestly instead of claiming "Any time".
  const dateRangePreset = useMemo(() => {
    if (!filters.date_from && !filters.date_to) return 'any';
    const match = Object.entries(DATE_PRESETS).find(
      ([, preset]) => preset.from === filters.date_from && preset.to === filters.date_to,
    );
    return match ? match[0] : 'custom';
  }, [filters.date_from, filters.date_to]);
  const showDocumentFilters = searchType === 'documents' || searchType === 'all';
  const showCorrespondenceFilters = searchType === 'correspondence' || searchType === 'all';

  // Keyboard shortcuts
  useKeyboardShortcuts([
    {
      key: 'k',
      ctrl: true,
      action: () => searchInputRef.current?.focus(),
      description: 'Focus search (Cmd/Ctrl+K)',
    },
  ]);

  useEffect(() => {
    // The typing pause must not reopen autocomplete over results that were just
    // submitted for the same text; typing again moves past that point.
    const alreadySubmitted = debouncedQuery.trim() === dismissedSuggestionsForRef.current;
    if (debouncedQuery && debouncedQuery.length > 2 && !alreadySubmitted) {
      const signal = getSuggestionsSignal();
      loadSuggestions(debouncedQuery, signal);
    } else {
      setSuggestions([]);
    }

    return () => {
      resetSuggestions();
    };
  }, [debouncedQuery]);

  useEffect(() => {
    loadSavedSearches();
    loadSearchHistory();

    // Handle URL query parameters
    if (typeof window !== 'undefined') {
      const params = new URLSearchParams(window.location.search);
      const urlQuery = params.get('q');
      const urlSearchType = params.get('search_type') as SearchType | null;
      const urlFilters: SearchFilters = {};

      // Parse filter parameters
      params.forEach((value, key) => {
        if (key.startsWith('filters[') && key.endsWith(']')) {
          const filterKey = key.slice(8, -1);
          if (filterKey === 'tags') {
            urlFilters.tags = value.split(',').map((v) => v.trim()).filter(Boolean);
          } else {
            (urlFilters as Record<string, unknown>)[filterKey] = value;
          }
        }
      });

      if (urlQuery) {
        setQuery(urlQuery);
        // Auto-search if query is provided
        const autoSearchTimer = setTimeout(() => {
          if (urlSearchType) setSearchType(urlSearchType);
          if (Object.keys(urlFilters).length > 0) setFilters(urlFilters);
          handleSearch(true, undefined, {
            query: urlQuery,
            filters: urlFilters,
            searchType: urlSearchType ?? undefined,
          });
        }, 100);
        return () => clearTimeout(autoSearchTimer);
      } else {
        if (urlSearchType) setSearchType(urlSearchType);
        if (Object.keys(urlFilters).length > 0) setFilters(urlFilters);
      }
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Update search type when context prop changes (page tabs own the type)
  useEffect(() => {
    if (context) {
      setSearchType(context);
    }
  }, [context]);

  const loadSuggestions = async (q: string, signal?: AbortSignal) => {
    try {
      const suggs = await getSearchSuggestions(q, 5, signal);
      // A late reply for text that was already submitted must not reopen the list.
      if (!signal?.aborted && q.trim() !== dismissedSuggestionsForRef.current) {
        setSuggestions(Array.from(new Set(suggs)));
      }
    } catch (error: unknown) {
      if (error instanceof Error && error.name === 'AbortError') {
        return;
      }
      // Silently fail
    }
  };

  const loadSavedSearches = async () => {
    try {
      const saved = await getSavedSearches();
      setSavedSearches(saved);
    } catch (_error: unknown) {
      // Silently fail
    }
  };

  const loadSearchHistory = async () => {
    try {
      const history = await getSearchHistory(10);
      setSearchHistory(history);
    } catch (_error: unknown) {
      // Silently fail
    }
  };

  const handleSearch = async (
    resetPage = true,
    pageOverride?: number,
    overrides: SearchOverrides = {},
    /** Explicit submits own the surface; the typing pause does not. */
    closeSuggestions = false,
  ) => {
    const activeQuery = overrides.query ?? query;
    const activeFilters = overrides.filters ?? filters;
    const activeSearchType = overrides.searchType ?? searchType;

    if (!activeQuery.trim() && countActiveFilters(activeFilters) === 0) {
      toast.error('Please enter a search query or apply filters');
      return;
    }

    lastSubmittedQueryRef.current = activeQuery.trim();
    if (closeSuggestions) {
      dismissedSuggestionsForRef.current = activeQuery.trim();
      // An in-flight reply for an earlier partial word must not reopen the list.
      resetSuggestions();
      setSuggestions([]);
    }

    const currentPage = pageOverride !== undefined ? pageOverride : (resetPage ? 0 : page);

    const searchRequest: SearchRequest = {
      query: activeQuery.trim() || undefined,
      filters: activeFilters,
      limit: pageSize,
      offset: currentPage * pageSize,
      search_type: activeSearchType,
      search_mode:
        searchMode === 'semantic' && (activeSearchType === 'documents' || activeSearchType === 'all')
          ? 'semantic'
          : 'keyword',
    };

    // A repeat Enter/tag click must not abort and re-send the request already in
    // flight; once it settles, submitting the same values searches again.
    const requestKey = JSON.stringify(searchRequest);
    if (inFlightRequestRef.current === requestKey) {
      return;
    }
    inFlightRequestRef.current = requestKey;

    const signal = getSignal();

    try {
      setLoading(true);

      const result: SearchResponse = await search(searchRequest, signal);

      if (signal.aborted) {
        return;
      }

      // Handle unified search results (when search_type is 'all')
      if (activeSearchType === 'all' && isUnifiedSearchResult(result)) {
        const unifiedResult = result;
        const newResults = [
          ...(unifiedResult.documents?.results || [])
            .filter(isRecord)
            .map((r: Record<string, unknown>) => ({ ...r, _type: 'document' })),
          ...(unifiedResult.correspondence?.results || [])
            .filter(isRecord)
            .map((r: Record<string, unknown>) => ({ ...r, _type: 'correspondence' })),
          ...(unifiedResult.cases?.results || [])
            .filter(isRecord)
            .map((r: Record<string, unknown>) => ({ ...r, _type: 'case' })),
        ];
        const combinedResults: SearchResult = {
          results: resetPage ? newResults : [...(results?.results || []), ...newResults],
          total_count: unifiedResult.total_count ?? newResults.length,
          limit: pageSize,
          offset: currentPage * pageSize,
          has_more: Boolean(unifiedResult.has_more ?? unifiedResult.documents?.has_more ?? unifiedResult.correspondence?.has_more ?? unifiedResult.cases?.has_more),
        };
        setResults(combinedResults);
      } else {
        const typed = result as SearchResult;
        const newResults = resetPage ? typed.results : [...(results?.results || []), ...typed.results];
        setResults({ ...typed, results: newResults });
      }
    } catch (error: unknown) {
      if (error instanceof Error && error.name === 'AbortError') {
        return;
      }
      logError('Search failed', error);
      toast.error('Search failed. Please try again.');
    } finally {
      // Only the request that still owns the slot may clear it; a newer one may have taken over.
      if (inFlightRequestRef.current === requestKey) {
        inFlightRequestRef.current = null;
      }
      if (!signal.aborted) {
        setLoading(false);
      }
    }
  };

  // Search-as-you-type: once typing settles, search with the current filters. Enter still
  // submits immediately, and changing a filter alone never triggers a search.
  useEffect(() => {
    const settledQuery = debouncedQuery.trim();
    if (!settledQuery || settledQuery !== lastTypedQueryRef.current.trim()) return;
    if (settledQuery === lastSubmittedQueryRef.current) return;

    handleSearch(true, undefined, { query: settledQuery });
    // handleSearch is recreated each render; re-running on it would loop searches.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [debouncedQuery]);

  const handleSaveSearch = async () => {
    if (!query.trim() && countActiveFilters(filters) === 0) {
      toast.error('Cannot save empty search');
      return;
    }

    try {
      await createSavedSearch({
        name: query || `Search: ${searchType}`,
        query: query,
        filters: { ...filters, search_type: searchType } as SearchRequest['filters'],
        is_shared: false,
      });
      toast.success('Search saved');
      loadSavedSearches();
    } catch (error: unknown) {
      logError('Failed to save search', error);
      toast.error('Failed to save search');
    }
  };

  const handleTagClick = (tag: string) => {
    const tagFilters: SearchFilters = {
      ...filters,
      tags: [tag],
    };
    setFilters(tagFilters);
    setQuery(tag);
    // Search with the clicked values; state updates only land next render.
    handleSearch(true, undefined, { query: tag, filters: tagFilters }, true);
  };

  const handleSuggestionClick = (suggestion: string) => {
    setQuery(suggestion);
    lastTypedQueryRef.current = suggestion;
    setSuggestions([]);
    searchInputRef.current?.focus();
    // Tapping a suggestion is a request to search for it, not just to fill the field.
    handleSearch(true, undefined, { query: suggestion }, true);
  };

  const applyStoredSearch = (queryText: string, storedFilters: Record<string, unknown>) => {
    const { search_type: storedType, ...otherFilters } = storedFilters ?? {};
    const nextType: SearchType =
      storedType === 'documents' ||
      storedType === 'correspondence' ||
      storedType === 'cases' ||
      storedType === 'all'
        ? storedType
        : searchType;

    const nextFilters = otherFilters as SearchFilters;
    setQuery(queryText);
    setFilters(nextFilters);
    setSearchType(nextType);
    handleSearch(true, undefined, {
      query: queryText,
      filters: nextFilters,
      searchType: nextType,
    }, true);
  };

  const applyFilters = () => {
    setFiltersOpen(false);
    if (!query.trim() && !hasFilters) return;
    handleSearch(true, undefined, {}, true);
  };

  const resetFilters = () => {
    const nextFilters: SearchFilters = {};
    setFilters(nextFilters);
    setSearchMode('keyword');
    if (query.trim()) {
      handleSearch(true, undefined, { filters: nextFilters });
      return;
    }
    // Nothing left to search for: return to the quiet pre-search state instead
    // of leaving results that no longer match the panel.
    setResults(null);
  };

  return (
    <div className="space-y-4">
      {/* One field, one Filters control. Everything else stays out of the way. */}
      <div className="rounded-2xl border border-border bg-background p-1.5 shadow-[0_1px_2px_hsl(218_25%_15%/0.04)]">
        <div className="flex flex-col gap-1.5 sm:flex-row sm:items-center">
          <div className="relative min-w-0 flex-1">
            <Search
              aria-hidden="true"
              className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground"
            />
            <Input
              ref={searchInputRef}
              placeholder="Search documents, correspondence, and cases"
              value={query}
              onChange={(e) => {
                lastTypedQueryRef.current = e.target.value;
                setQuery(e.target.value);
              }}
              onKeyDown={(e) => {
                if (e.key === 'Enter') {
                  handleSearch(true, undefined, {}, true);
                }
                if (e.key === 'Escape') {
                  setSuggestions([]);
                }
              }}
              className="h-11 border-0 bg-transparent pl-10 pr-10 text-[15px] shadow-none md:text-sm"
              aria-label="Search input"
              aria-describedby="search-description"
              autoComplete="off"
            />
            <span id="search-description" className="sr-only">
              Search across documents, correspondence, and cases. Press Enter to search.
            </span>
            {query && (
              <button
                type="button"
                onClick={() => {
                  setQuery('');
                  lastTypedQueryRef.current = '';
                  lastSubmittedQueryRef.current = '';
                  dismissedSuggestionsForRef.current = '';
                  setSuggestions([]);
                  setResults(null);
                  searchInputRef.current?.focus();
                }}
                className="absolute right-1 top-1/2 flex h-9 w-9 -translate-y-1/2 items-center justify-center rounded-lg text-muted-foreground transition-colors hover:bg-accent hover:text-foreground"
                aria-label="Clear search"
              >
                <X className="h-4 w-4" />
              </button>
            )}
            {suggestions.length > 0 && (
              <div className="absolute z-20 mt-2 w-full overflow-hidden rounded-xl border border-border bg-popover p-1 shadow-lg">
                {suggestions.map((suggestion, idx) => (
                  <button
                    type="button"
                    key={idx}
                    className="block min-h-9 w-full truncate rounded-lg px-2.5 py-2 text-left text-[13px] transition-colors hover:bg-accent focus-visible:bg-accent"
                    onClick={() => handleSuggestionClick(suggestion)}
                  >
                    {suggestion}
                  </button>
                ))}
              </div>
            )}
          </div>

          <div className="flex shrink-0 items-center gap-2">
            <Button
              type="button"
              onClick={() => handleSearch(true, undefined, {}, true)}
              disabled={loading}
              className="h-11 flex-1 rounded-[10px] px-5 sm:flex-none"
            >
              {loading ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
              Search
            </Button>

            <Popover open={filtersOpen} onOpenChange={setFiltersOpen}>
              <PopoverTrigger asChild>
                <Button
                  type="button"
                  variant="outline"
                  className="h-11 gap-2 rounded-[10px] px-3.5"
                  aria-label={hasFilters ? `Filters, ${activeFilterCount} active` : 'Filters'}
                >
                  <SlidersHorizontal className="h-4 w-4" />
                  Filters
                  {hasFilters && (
                    <span className="flex h-5 min-w-5 items-center justify-center rounded-full bg-primary px-1 text-[10px] font-semibold tabular-nums text-primary-foreground">
                      {activeFilterCount}
                    </span>
                  )}
                </Button>
              </PopoverTrigger>
              <PopoverContent
                align="end"
                className="flex max-h-[var(--radix-popover-content-available-height)] w-[calc(100vw-2rem)] max-w-md flex-col rounded-xl p-0 shadow-lg"
              >
                <div className="flex items-center justify-between border-b border-border/60 px-3 py-2">
                  <p className="text-[13px] font-semibold">Filters</p>
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    onClick={resetFilters}
                    disabled={!hasFilters && searchMode === 'keyword'}
                    className="h-8 gap-1.5 rounded-lg px-2.5 text-xs text-muted-foreground"
                  >
                    <RotateCcw className="h-3 w-3" />
                    Reset
                  </Button>
                </div>

                <div className="min-h-0 flex-1 space-y-3 overflow-y-auto p-3">
                  <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                    {showDocumentFilters && (
                      <FilterField label="Document type">
                        <Select
                          value={filters.document_type || 'all'}
                          onValueChange={(value) =>
                            setFilters({ ...filters, document_type: value === 'all' ? undefined : value })
                          }
                        >
                          <SelectTrigger className="h-9 w-full text-xs" aria-label="Filter by document type">
                            <SelectValue placeholder="All types" />
                          </SelectTrigger>
                          <SelectContent>
                            <SelectItem value="all">All types</SelectItem>
                            {DOCUMENT_TYPE_OPTIONS.map((option) => (
                              <SelectItem key={option.value} value={option.value}>
                                {option.label}
                              </SelectItem>
                            ))}
                          </SelectContent>
                        </Select>
                      </FilterField>
                    )}

                    <FilterField label="Status">
                      <Select
                        value={filters.status || 'all'}
                        onValueChange={(value) =>
                          setFilters({ ...filters, status: value === 'all' ? undefined : value })
                        }
                      >
                        <SelectTrigger className="h-9 w-full text-xs" aria-label="Filter by status">
                          <SelectValue placeholder="All statuses" />
                        </SelectTrigger>
                        <SelectContent>
                          <SelectItem value="all">All statuses</SelectItem>
                          {STATUS_OPTIONS.map((option) => (
                            <SelectItem key={option.value} value={option.value}>
                              {option.label}
                            </SelectItem>
                          ))}
                        </SelectContent>
                      </Select>
                    </FilterField>

                    <FilterField label="Classification">
                      <Select
                        value={filters.sensitivity || 'all'}
                        onValueChange={(value) =>
                          setFilters({ ...filters, sensitivity: value === 'all' ? undefined : value })
                        }
                      >
                        <SelectTrigger className="h-9 w-full text-xs" aria-label="Filter by classification">
                          <SelectValue placeholder="All levels" />
                        </SelectTrigger>
                        <SelectContent>
                          <SelectItem value="all">All levels</SelectItem>
                          {SENSITIVITY_OPTIONS.map((option) => (
                            <SelectItem key={option.value} value={option.value}>
                              {option.label}
                            </SelectItem>
                          ))}
                        </SelectContent>
                      </Select>
                    </FilterField>

                    <FilterField label="Date">
                      <Select
                        value={dateRangePreset}
                        onValueChange={(value) => {
                          if (value === 'custom') return;
                          const preset = value === 'any' ? null : DATE_PRESETS[value];
                          setFilters({
                            ...filters,
                            date_from: preset?.from,
                            date_to: preset?.to,
                          });
                        }}
                      >
                        <SelectTrigger className="h-9 w-full text-xs" aria-label="Filter by date range">
                          <SelectValue placeholder="Any time" />
                        </SelectTrigger>
                        <SelectContent>
                          <SelectItem value="any">Any time</SelectItem>
                          {dateRangePreset === 'custom' ? (
                            <SelectItem value="custom">Custom range</SelectItem>
                          ) : null}
                          <SelectItem value="today">Today</SelectItem>
                          <SelectItem value="this_week">This week</SelectItem>
                          <SelectItem value="this_month">This month</SelectItem>
                          <SelectItem value="last_month">Last month</SelectItem>
                          <SelectItem value="this_year">This year</SelectItem>
                          <SelectItem value="last_year">Last year</SelectItem>
                        </SelectContent>
                      </Select>
                    </FilterField>

                    <FilterField label="Author">
                      <Select
                        value={selectedAuthorId || 'all'}
                        onOpenChange={(open) => setAuthorFilterOpen(open)}
                        onValueChange={(value) =>
                          setFilters({ ...filters, author_id: value === 'all' ? undefined : value })
                        }
                      >
                        <SelectTrigger className="h-9 w-full text-xs" aria-label="Filter by author">
                          <SelectValue placeholder="All authors" />
                        </SelectTrigger>
                        <SelectContent className="max-h-[360px]">
                          <div className="sticky top-0 z-10 border-b border-border bg-popover p-2">
                            <div className="relative">
                              <Search className="absolute left-2 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted-foreground" />
                              <Input
                                placeholder="Search authors..."
                                aria-label="Search authors"
                                value={authorSearchQuery}
                                onChange={(event) => setAuthorSearchQuery(event.target.value)}
                                onClick={(event) => event.stopPropagation()}
                                onKeyDown={(event) => event.stopPropagation()}
                                className="h-7 pl-7 text-xs"
                              />
                            </div>
                          </div>
                          <SelectItem value="all">All authors</SelectItem>
                          {selectedAuthorId && !authorUsers.some((user) => user.id === selectedAuthorId) ? (
                            <SelectItem value={selectedAuthorId}>
                              {selectedAuthorName} (selected)
                            </SelectItem>
                          ) : null}
                          {authorsLoading && authorUsers.length === 0 ? (
                            <div className="flex items-center justify-center gap-2 px-3 py-4 text-xs text-muted-foreground">
                              <Loader2 className="h-3.5 w-3.5 animate-spin" />
                              Searching authors...
                            </div>
                          ) : authorUsers.length === 0 ? (
                            <div className="px-3 py-4 text-center text-xs text-muted-foreground">
                              {authorsError ?? 'No authors found'}
                            </div>
                          ) : authorUsers.map((user) => (
                            <SelectItem key={user.id} value={user.id}>
                              <div className="flex min-w-0 flex-col">
                                <span className="truncate">{user.name}</span>
                                {user.systemRole ? (
                                  <span className="truncate text-[10px] text-muted-foreground">
                                    {user.systemRole}
                                  </span>
                                ) : null}
                              </div>
                            </SelectItem>
                          ))}
                          {hasMoreAuthors ? (
                            <div className="border-t border-border p-2">
                              <Button
                                type="button"
                                variant="outline"
                                size="sm"
                                className="h-7 w-full text-xs"
                                onClick={(event) => {
                                  event.preventDefault();
                                  loadMoreAuthors();
                                }}
                                disabled={authorsLoadingMore}
                              >
                                {authorsLoadingMore ? (
                                  <Loader2 className="mr-2 h-3.5 w-3.5 animate-spin" />
                                ) : null}
                                Load more authors
                              </Button>
                            </div>
                          ) : null}
                        </SelectContent>
                      </Select>
                    </FilterField>

                    <FilterField label="Division">
                      <Select
                        value={filters.division_id || 'all'}
                        onValueChange={(value) => {
                          const divisionId = value === 'all' ? undefined : value;
                          // A department from another division cannot match the new
                          // boundary, so it must not survive the change.
                          const departmentStillValid =
                            !filters.department_id ||
                            !divisionId ||
                            departments.some(
                              (department) =>
                                department.id === filters.department_id &&
                                department.divisionId === divisionId,
                            );
                          setFilters({
                            ...filters,
                            division_id: divisionId,
                            department_id: departmentStillValid ? filters.department_id : undefined,
                          });
                        }}
                      >
                        <SelectTrigger className="h-9 w-full text-xs" aria-label="Filter by division">
                          <SelectValue placeholder="All divisions" />
                        </SelectTrigger>
                        <SelectContent>
                          <SelectItem value="all">All divisions</SelectItem>
                          {divisions.filter(d => d.isActive).map((division) => (
                            <SelectItem key={division.id} value={division.id}>
                              {division.name}
                            </SelectItem>
                          ))}
                        </SelectContent>
                      </Select>
                    </FilterField>

                    <FilterField label="Department">
                      <Select
                        value={filters.department_id || 'all'}
                        onValueChange={(value) =>
                          setFilters({ ...filters, department_id: value === 'all' ? undefined : value })
                        }
                      >
                        <SelectTrigger className="h-9 w-full text-xs" aria-label="Filter by department">
                          <SelectValue placeholder="All departments" />
                        </SelectTrigger>
                        <SelectContent>
                          <SelectItem value="all">All departments</SelectItem>
                          {departments
                            .filter(d => d.isActive && (!filters.division_id || d.divisionId === filters.division_id))
                            .map((department) => (
                              <SelectItem key={department.id} value={department.id}>
                                {department.name}
                              </SelectItem>
                            ))}
                        </SelectContent>
                      </Select>
                    </FilterField>

                    {showCorrespondenceFilters && (
                      <>
                        <FilterField label="Source">
                          <Select
                            value={filters.source || 'all'}
                            onValueChange={(value) =>
                              setFilters({ ...filters, source: value === 'all' ? undefined : value })
                            }
                          >
                            <SelectTrigger className="h-9 w-full text-xs" aria-label="Filter by source">
                              <SelectValue placeholder="All sources" />
                            </SelectTrigger>
                            <SelectContent>
                              <SelectItem value="all">All sources</SelectItem>
                              <SelectItem value="internal">Internal</SelectItem>
                              <SelectItem value="external">External</SelectItem>
                            </SelectContent>
                          </Select>
                        </FilterField>

                        <FilterField label="Direction">
                          <Select
                            value={filters.direction || 'all'}
                            onValueChange={(value) =>
                              setFilters({ ...filters, direction: value === 'all' ? undefined : value })
                            }
                          >
                            <SelectTrigger className="h-9 w-full text-xs" aria-label="Filter by direction">
                              <SelectValue placeholder="All directions" />
                            </SelectTrigger>
                            <SelectContent>
                              <SelectItem value="all">All directions</SelectItem>
                              <SelectItem value="upward">Upward</SelectItem>
                              <SelectItem value="downward">Downward</SelectItem>
                            </SelectContent>
                          </Select>
                        </FilterField>
                      </>
                    )}

                    <div className="sm:col-span-2">
                      <FilterField label="Tags">
                        <Input
                          placeholder="e.g. budget, urgent"
                          value={filters.tags?.join(', ') ?? ''}
                          onChange={(e) => {
                            const raw = e.target.value;
                            if (!raw.trim()) {
                              const { tags: _omit, ...rest } = filters;
                              setFilters(rest);
                            } else {
                              setFilters({
                                ...filters,
                                tags: raw.split(',').map((v) => v.trim()).filter(Boolean),
                              });
                            }
                          }}
                          onKeyDown={(e) => {
                            if (e.key === 'Enter') applyFilters();
                          }}
                          className="h-9 text-xs"
                          aria-label="Filter by tags"
                        />
                      </FilterField>
                    </div>

                    {showDocumentFilters && (
                      <div className="flex items-center justify-between gap-3 rounded-lg bg-muted/40 px-3 py-2 sm:col-span-2">
                        <div className="min-w-0">
                          <Label htmlFor="semantic-search" className="text-xs font-medium">
                            Semantic re-rank
                          </Label>
                          <p className="text-[11px] text-muted-foreground">
                            Ranks documents by meaning instead of exact words.
                          </p>
                        </div>
                        <Switch
                          id="semantic-search"
                          checked={searchMode === 'semantic'}
                          onCheckedChange={(checked) => setSearchMode(checked ? 'semantic' : 'keyword')}
                          aria-label="Enable semantic search for documents"
                        />
                      </div>
                    )}
                  </div>
                </div>

                <div className="flex items-center justify-between gap-2 border-t border-border/60 p-2">
                  <p className="px-1 text-[11px] text-muted-foreground">
                    {hasFilters ? `${activeFilterCount} active` : 'No filters applied'}
                  </p>
                  <Button type="button" size="sm" onClick={applyFilters} className="h-9 rounded-[10px] px-3.5 text-xs">
                    Apply filters
                  </Button>
                </div>
              </PopoverContent>
            </Popover>

            <Button
              type="button"
              variant="ghost"
              size="icon"
              onClick={handleSaveSearch}
              disabled={!query && !hasFilters}
              className="h-11 w-11 shrink-0 rounded-[10px] text-muted-foreground"
              aria-label="Save this search"
              title="Save search"
            >
              <BookmarkPlus className="h-4 w-4" />
            </Button>
          </div>
        </div>
      </div>

      {/* Recent and saved searches stay as quiet chips until a search runs. */}
      {!results && (searchHistory.length > 0 || savedSearches.length > 0) && (
        <div className="space-y-2">
          {searchHistory.length > 0 && (
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="mr-1 text-[11px] font-medium text-muted-foreground">Recent</span>
              {searchHistory.slice(0, 5).map((item) => (
                <button
                  type="button"
                  key={item.id}
                  className="inline-flex min-h-8 max-w-[16rem] items-center truncate rounded-full border border-border px-3 py-1 text-xs text-foreground/80 transition-colors hover:bg-accent"
                  onClick={() => applyStoredSearch(item.query, item.filters)}
                  title={item.query}
                >
                  {item.query}
                </button>
              ))}
            </div>
          )}

          {savedSearches.length > 0 && (
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="mr-1 text-[11px] font-medium text-muted-foreground">Saved</span>
              {savedSearches.slice(0, 4).map((item) => (
                <button
                  type="button"
                  key={item.id}
                  className="inline-flex min-h-8 max-w-[16rem] items-center truncate rounded-full border border-border px-3 py-1 text-xs text-foreground/80 transition-colors hover:bg-accent"
                  onClick={() => applyStoredSearch(item.query, item.filters)}
                  title={item.name}
                >
                  {item.name}
                </button>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Results — one surface, plain rows, no card per hit. While autocomplete is
          open on an empty result set, it is the answer; the panel stays out of the way. */}
      {results && !(results.results.length === 0 && suggestions.length > 0) && (
        <section
          aria-labelledby="search-results-heading"
          className="overflow-hidden rounded-2xl border border-border bg-background"
        >
          <div className="flex items-baseline justify-between gap-3 border-b border-border/60 px-4 py-2.5">
            <h2 id="search-results-heading" className="text-[13px] font-semibold">
              Results
            </h2>
            <p className="text-[11px] tabular-nums text-muted-foreground">
              {loading
                ? 'Searching…'
                : `${results.total_count} ${results.total_count === 1 ? 'result' : 'results'}`}
            </p>
          </div>

          <div role="status" aria-live="polite" aria-atomic="true" className="sr-only">
            {loading
              ? 'Searching…'
              : results.results.length === 0
                ? 'No results found.'
                : `${results.total_count} search result${results.total_count === 1 ? '' : 's'} found.`}
          </div>

          {loading && results.results.length === 0 ? (
            <div className="divide-y divide-border/60" aria-hidden="true">
              {[0, 1, 2, 3].map((row) => (
                <div key={row} className="flex animate-pulse items-start gap-3 px-4 py-3">
                  <div className="mt-0.5 h-4 w-4 rounded bg-muted" />
                  <div className="min-w-0 flex-1 space-y-2">
                    <div className="h-3.5 w-1/2 rounded bg-muted" />
                    <div className="h-3 w-1/3 rounded bg-muted/70" />
                  </div>
                </div>
              ))}
            </div>
          ) : results.results.length === 0 ? (
            <div className="px-4 py-10 text-center">
              <Search className="mx-auto h-5 w-5 text-muted-foreground" aria-hidden="true" />
              <p className="mt-2 text-sm font-medium">
                {query ? `No results for “${query}”` : 'No results match these filters'}
              </p>
              <p className="mt-0.5 text-xs text-muted-foreground">
                Try a shorter phrase or fewer filters.
              </p>
              {(query || hasFilters) && (
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  className="mt-3 h-8 text-xs"
                  onClick={() => {
                    setQuery('');
                    lastTypedQueryRef.current = '';
                    lastSubmittedQueryRef.current = '';
                    dismissedSuggestionsForRef.current = '';
                    setFilters({});
                    setSuggestions([]);
                    setResults(null);
                  }}
                >
                  Clear search and filters
                </Button>
              )}
            </div>
          ) : (
            <ul className="divide-y divide-border/60">
              {results.results.map((raw, idx) => {
                if (!isRecord(raw)) return null;
                const result = raw;
                const resultType = String(
                  result._type || (result.document_type ? 'document' : result.case_type ? 'case' : 'correspondence'),
                );
                const isCase = resultType === 'case';
                const isCorrespondence = resultType === 'correspondence';
                const title = String(result.title ?? result.subject ?? result.case_number ?? 'Untitled');
                const refText = referenceText(result, isCase);
                const author = authorText(result);
                const date = dateText(result.created_at ?? result.received_date);
                const snippet = String(result._search_snippet ?? result.search_snippet ?? result.description ?? result.body ?? '');
                const tags = Array.isArray(result.tags) ? (result.tags as string[]).slice(0, 3) : [];
                const resultId =
                  typeof result.id === 'string' || typeof result.id === 'number' ? String(result.id) : String(idx);

                const openResult = () => {
                  const id =
                    typeof result.id === 'string' || typeof result.id === 'number' ? String(result.id) : '';
                  if (!id) return;
                  if (onResultSelect) {
                    onResultSelect(result, query);
                    return;
                  }
                  const matchField = String(result._match_field ?? result.match_field ?? '');
                  const qs = buildSearchHighlightParams(query, matchField);
                  window.location.href = isCase ? `/cases/${id}${qs}` : `/dms/${id}${qs}`;
                };

                return (
                  <li
                    key={resultId}
                    onClick={openResult}
                    className="group flex cursor-pointer items-start gap-3 px-4 py-3 transition-colors hover:bg-accent"
                  >
                    {isCase ? (
                      <FolderTree className="mt-0.5 h-4 w-4 shrink-0 text-muted-foreground" aria-hidden="true" />
                    ) : isCorrespondence ? (
                      <Mail className="mt-0.5 h-4 w-4 shrink-0 text-muted-foreground" aria-hidden="true" />
                    ) : (
                      <FileText className="mt-0.5 h-4 w-4 shrink-0 text-muted-foreground" aria-hidden="true" />
                    )}

                    <div className="min-w-0 flex-1">
                      <button
                        type="button"
                        onClick={(event) => {
                          event.stopPropagation();
                          openResult();
                        }}
                        className="block w-full max-w-full rounded-md py-0.5 text-left"
                        aria-label={`${typeLabel(resultType, result.document_type)}: ${title}`}
                      >
                        <span className="block truncate text-[13px] font-medium leading-snug">
                          {highlightText(title, query)}
                        </span>
                      </button>

                      <div className="mt-0.5 flex flex-wrap items-center gap-x-2 gap-y-0.5 text-[11px] text-muted-foreground">
                        <span>{typeLabel(resultType, result.document_type)}</span>
                        {refText && <span className="font-medium text-foreground/70">{refText}</span>}
                        {typeof result.status === 'string' && <span>{result.status}</span>}
                        {author && <span className="max-w-[14rem] truncate">{author}</span>}
                        {date && <span className="tabular-nums">{date}</span>}
                        {tags.map((tag) => (
                          <button
                            key={tag}
                            type="button"
                            onClick={(event) => {
                              event.stopPropagation();
                              handleTagClick(tag);
                            }}
                            className="-mx-1 -my-1 rounded px-1 py-1 text-muted-foreground underline-offset-2 transition-colors hover:text-foreground hover:underline"
                          >
                            #{tag}
                          </button>
                        ))}
                      </div>

                      {snippet && (
                        <p className="mt-1 line-clamp-2 text-[12px] leading-snug text-muted-foreground">
                          {highlightText(snippet, query)}
                        </p>
                      )}
                    </div>
                  </li>
                );
              })}
            </ul>
          )}

          {results.has_more && results.results.length > 0 && (
            <div className="border-t border-border/60 px-4 py-2.5">
              <Button
                type="button"
                variant="ghost"
                size="sm"
                onClick={() => handleSearch(false, page + 1)}
                disabled={loading}
                className="h-9 rounded-lg px-3 text-xs text-muted-foreground"
              >
                {loading ? (
                  <>
                    <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" />
                    Loading…
                  </>
                ) : (
                  'Load more'
                )}
              </Button>
            </div>
          )}
        </section>
      )}
    </div>
  );
};
