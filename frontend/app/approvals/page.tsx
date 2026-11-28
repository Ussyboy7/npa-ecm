"use client";

import { useEffect, useState, useMemo, useCallback, useRef, Suspense } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu';
import { usePagination } from '@/hooks/use-pagination';
import { PaginationControls } from '@/components/shared/PaginationControls';
import { EmptyState } from "@/components/shared/EmptyState";
import { ErrorState } from '@/components/shared/ErrorState';
import { QueuePageShell } from '@/components/shared/QueuePageShell';
import { StatStrip } from '@/components/shared/StatStrip';
import { registryQueueEmptyIconClass } from '@/components/shared/registry-queue-styles';
import { getCorrespondenceStatusBadge } from '@/lib/status-badge';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import { Skeleton } from '@/components/ui/skeleton';
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from '@/components/ui/tooltip';
import { cn } from '@/lib/utils';
import { Shield, Search, FileText, QrCode, ExternalLink, RefreshCw, Download, MoreVertical, Printer, Loader2 } from "lucide-react";

import { apiFetch } from "@/lib/api-client";
import { logError } from "@/lib/client-logger";
import { formatDateShort, formatDateTime } from "@/lib/correspondence-helpers";
import { fetchAllPaginatedResults } from '@/lib/pagination-utils';
import { exportToCSV } from "@/lib/admin-export";
import { downloadPdfBlob, printPdfBlob } from "@/lib/canonical-document";
import { toast } from "@/components/ui/sonner";
import { DateRangePicker } from '@/components/shared/DateRangePicker';
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
  DialogDescription,
} from "@/components/ui/dialog";
import { SecurePdfCanvasPreview } from "@/components/dms/SecurePdfCanvasPreview";
import { HubTabList, type HubTabLink } from "@/components/admin/HubTabList";
import { useSidebarVisibility } from "@/hooks/use-sidebar-visibility";
import { PermissionDeniedCard } from "@/components/shared/PermissionDeniedCard";

type SealStatus = 'valid' | 'invalid' | 'none';

const RECORD_STATUS_OPTIONS = [
  { value: 'pending', label: 'Pending' },
  { value: 'in-progress', label: 'In progress' },
  { value: 'completed', label: 'Completed' },
  { value: 'dispatched', label: 'Dispatched' },
  { value: 'acknowledged', label: 'Acknowledged' },
  { value: 'archived', label: 'Archived' },
  { value: 'withdrawn', label: 'Withdrawn' },
] as const;

interface ExecutiveApproval {
  id: string;
  correspondenceId: string;
  correspondenceSubject: string;
  correspondenceReference: string;
  sealedBy: string;
  sealedByRole: string;
  officeName: string;
  officeTitle: string;
  sealedAt: string;
  serialNumber: string;
  verificationUrl: string;
  sealStatus: SealStatus;
  approvalRole: 'approval' | 'endorsement' | '';
  recordStatus: string;
  sealData?: {
    id: string;
    serialNumber: string;
    verificationUrl: string;
    sealedBy: string;
    officeName: string;
    officeTitle: string;
    sealedAt: string;
    isValid: boolean;
    sealImageUrl?: string;
    signatureImageUrl?: string;
  };
}

function ApprovalsForm() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const visibility = useSidebarVisibility();
  const requestedLevel = searchParams.get('level');
  const canViewExecutive = visibility.showExecutiveApprovals;
  const canViewDepartmental = visibility.showDepartmentalApprovals;
  const level = (
    requestedLevel === 'departmental'
      ? (canViewDepartmental ? 'departmental' : 'executive')
      : requestedLevel === 'executive'
        ? (canViewExecutive ? 'executive' : 'departmental')
        : (canViewExecutive ? 'executive' : 'departmental')
  ) as 'executive' | 'departmental';
  const isDepartmental = level === 'departmental';
  const approvalTabs: HubTabLink[] = [
    ...(visibility.showExecutiveApprovals ? [{ href: "/approvals", label: "Executive", isActive: (_path: string, _tab: string | null) => level === "executive" }] : []),
    ...(visibility.showDepartmentalApprovals ? [{ href: "/approvals?level=departmental", label: "Departmental", isActive: (_path: string, _tab: string | null) => level === "departmental" }] : []),
  ];

  const [approvals, setApprovals] = useState<ExecutiveApproval[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [searchQuery, setSearchQuery] = useState('');
  const [debouncedSearch, setDebouncedSearch] = useState('');
  const [filterRole, setFilterRole] = useState<string>('all');
  const [filterStatus, setFilterStatus] = useState<string>('all');
  // Each register has its own role vocabulary; a value carried over from the
  // other tab falls back to "All Roles" instead of filtering nothing.
  // Only the MD records an executive approval; ED actions on that track are
  // departmental endorsements, so ED is not an executive-register role.
  const effectiveRoleFilter = isDepartmental
    ? (['approval', 'endorsement'].includes(filterRole) ? filterRole : 'all')
    : (filterRole === 'md' ? filterRole : 'all');
  const [dateFrom, setDateFrom] = useState<string>('');
  const [dateTo, setDateTo] = useState<string>('');
  const [sortBy, setSortBy] = useState<string>('sealedAt');
  const [sortOrder, setSortOrder] = useState<'asc' | 'desc'>('desc');
  const [pdfPreview, setPdfPreview] = useState<{
    title: string;
    fileName: string;
    bytes: ArrayBuffer;
    correspondenceId: string;
  } | null>(null);
  const [pdfLoadingId, setPdfLoadingId] = useState<string | null>(null);
  const [pdfActionBusy, setPdfActionBusy] = useState(false);
  const [filtersRestored, setFiltersRestored] = useState(false);
  const approvalsRequestRef = useRef(0);

  // Restore filters from localStorage after mount
  useEffect(() => {
    const restore = (key: string, setter: (v: string) => void, _defaultValue: string): string | undefined => {
      const urlParam = searchParams.get(key);
      if (urlParam) { setter(urlParam); return urlParam; }
      const saved = localStorage.getItem(`approvals_filter_${key}`);
      if (saved) {
        const value = JSON.parse(saved);
        setter(value);
        return value;
      }
      return undefined;
    };
    const restoredSearch = restore('search', setSearchQuery, '');
    setDebouncedSearch((restoredSearch ?? '').trim());
    restore('role', v => setFilterRole(v), 'all');
    // Older links/saved filters used seal validity here; those values no longer
    // map to a record status, so fall back to "All Statuses".
    restore(
      'status',
      v => setFilterStatus(
        v === 'all' || RECORD_STATUS_OPTIONS.some((option) => option.value === v) ? v : 'all',
      ),
      'all',
    );
    restore('dateFrom', v => setDateFrom(v), '');
    restore('dateTo', v => setDateTo(v), '');
    restore('sortBy', v => setSortBy(v), 'sealedAt');
    restore('sortOrder', v => setSortOrder(v as 'asc' | 'desc'), 'desc');
    setFiltersRestored(true);
  }, [searchParams, setSearchQuery, setFilterRole, setFilterStatus, setDateFrom, setDateTo, setSortBy, setSortOrder]);
  const [count, setCount] = useState(0);

  // Debounced search
  useEffect(() => {
    const timer = setTimeout(() => setDebouncedSearch(searchQuery.trim()), 350);
    return () => clearTimeout(timer);
  }, [searchQuery]);

  // Persist filters to localStorage
  useEffect(() => {
    if (typeof window === 'undefined') return;
    localStorage.setItem('approvals_filter_search', JSON.stringify(searchQuery));
    localStorage.setItem('approvals_filter_role', JSON.stringify(filterRole));
    localStorage.setItem('approvals_filter_status', JSON.stringify(filterStatus));
    localStorage.setItem('approvals_filter_dateFrom', JSON.stringify(dateFrom));
    localStorage.setItem('approvals_filter_dateTo', JSON.stringify(dateTo));
    localStorage.setItem('approvals_filter_sortBy', JSON.stringify(sortBy));
    localStorage.setItem('approvals_filter_sortOrder', JSON.stringify(sortOrder));
  }, [searchQuery, filterRole, filterStatus, dateFrom, dateTo, sortBy, sortOrder]);

  // Sync filters with URL
  useEffect(() => {
    const params = new URLSearchParams();
    if (level === 'departmental') params.set('level', 'departmental');
    if (searchQuery) params.set('search', searchQuery);
    if (effectiveRoleFilter !== 'all') params.set('role', effectiveRoleFilter);
    if (filterStatus !== 'all') params.set('status', filterStatus);
    if (dateFrom) params.set('dateFrom', dateFrom);
    if (dateTo) params.set('dateTo', dateTo);
    if (sortBy !== 'sealedAt') params.set('sortBy', sortBy);
    if (sortOrder !== 'desc') params.set('sortOrder', sortOrder);

    const newUrl = params.toString() ? `${window.location.pathname}?${params.toString()}` : window.location.pathname;
    window.history.replaceState({}, '', newUrl);
  }, [level, searchQuery, effectiveRoleFilter, filterStatus, dateFrom, dateTo, sortBy, sortOrder]);

  // Reset page when filters change - will be added after pagination is defined

  const getFilterParams = useCallback(() => {
    const orderingMap: Record<string, string> = {
      'sealedAt-desc': '-timestamp',
      'sealedAt-asc': 'timestamp',
      'reference-asc': 'correspondence_details__reference_number',
      'reference-desc': '-correspondence_details__reference_number',
    };
    const orderingKey = `${sortBy}-${sortOrder}`;
    const ordering = orderingMap[orderingKey] || '-timestamp';

    const params = new URLSearchParams({
      action_type: 'approve',
      approval_level: level,
      ordering,
    });
    if (debouncedSearch) {
      params.append('search', debouncedSearch);
    }
    // Seal validity is a register column, never a filter. The role control maps
    // to the signer's grade on the executive track and to the decision on the
    // departmental track.
    if (!isDepartmental && effectiveRoleFilter === 'md') {
      params.append('signer_grade', 'md');
    }
    if (isDepartmental && effectiveRoleFilter !== 'all') {
      params.append('approval_role', effectiveRoleFilter);
    }
    if (filterStatus !== 'all') {
      params.append('correspondence_status', filterStatus);
    }
    if (dateFrom) {
      params.append('date_from', dateFrom);
    }
    if (dateTo) {
      params.append('date_to', dateTo);
    }
    return params;
  }, [level, isDepartmental, debouncedSearch, filterStatus, effectiveRoleFilter, dateFrom, dateTo, sortBy, sortOrder]);

  const loadApprovals = useCallback(async (page: number = 1, pageSize: number = 25, soft = false) => {
    const requestId = ++approvalsRequestRef.current;
    try {
      if (!soft) {
        setLoading(true);
      }
      setError(null);
      // Use backend filtering for executive approvals with seals
      const params = getFilterParams();
      params.append('page', String(page));
      params.append('page_size', String(pageSize));
      
      const response = await apiFetch<Record<string, unknown> | Record<string, unknown>[] | { results: Record<string, unknown>[] }>(`/correspondence/minutes/?${params.toString()}`);
      if (requestId !== approvalsRequestRef.current) return;
      const minutes: Record<string, unknown>[] = Array.isArray(response) ? response : (response && typeof response === 'object' && 'results' in response && Array.isArray(response.results)) ? response.results : [];
      
      // Map minutes to executive approvals (all should have seal_data since we filtered)
      const executiveApprovals = minutes
        .map((m: Record<string, unknown>): ExecutiveApproval => {
          const correspondenceDetails = (m.correspondence_details as Record<string, unknown>) || {};
          const user = (m.user as Record<string, unknown>) || {};
          const sealData = (m.seal_data as Record<string, unknown>) || {};
          const hasSeal = Object.keys(sealData).length > 0;
          const sealStatus: SealStatus = !hasSeal
            ? 'none'
            : sealData.is_valid === false
              ? 'invalid'
              : 'valid';
          return {
            id: String(m.id || ""),
            correspondenceId: String(m.correspondence || ""),
            correspondenceSubject: (correspondenceDetails.subject as string) || "N/A",
            correspondenceReference: (correspondenceDetails.reference_number as string) || "N/A",
            sealedBy: (user.first_name && user.last_name) 
              ? `${user.first_name as string} ${user.last_name as string}` 
              : (user.username as string) || "Unknown",
            sealedByRole: (user.system_role_name as string) || (m.grade_level as string) || "Executive",
            officeName: (sealData.office_name as string) || "N/A",
            officeTitle: (sealData.office_title as string) || "N/A",
            sealedAt: (sealData.sealed_at as string) || (m.timestamp as string),
            serialNumber: (sealData.serial_number as string) || "N/A",
            verificationUrl: (sealData.verification_url as string) || "",
            sealStatus,
            approvalRole: (m.approval_role as 'approval' | 'endorsement' | undefined) ?? '',
            recordStatus: (correspondenceDetails.status as string) || '',
            sealData: hasSeal ? {
              id: String(sealData.id),
              serialNumber: (sealData.serial_number as string) ?? '',
              verificationUrl: (sealData.verification_url as string) ?? '',
              sealedBy: (sealData.sealed_by as string) ?? '',
              officeName: (sealData.office_name as string) ?? '',
              officeTitle: (sealData.office_title as string) ?? '',
              sealedAt: (sealData.sealed_at as string) ?? '',
              isValid: sealStatus !== 'invalid',
              sealImageUrl: (sealData.seal_image_url as string | undefined) ?? undefined,
              signatureImageUrl: (sealData.signature_image_url as string | undefined) ?? undefined,
            } : undefined,
          };
        });
      
      setApprovals(executiveApprovals);
      // Use backend count for accurate pagination
      const count = (response && typeof response === 'object' && 'count' in response && typeof response.count === 'number') 
        ? response.count as number 
        : executiveApprovals.length;
      setCount(count);
    } catch (err: unknown) {
      if (requestId !== approvalsRequestRef.current) return;
      const errorMessage = err instanceof Error ? err.message : 'Failed to load executive approvals';
      setError(errorMessage);
      logError("Failed to load approvals", err);
      setApprovals([]);
      setCount(0);
    } finally {
      if (requestId === approvalsRequestRef.current) {
        if (!soft) {
          setLoading(false);
        }
        setRefreshing(false);
      }
    }
  }, [getFilterParams]);

  const handleRefresh = () => {
    setRefreshing(true);
    void loadApprovals(pagination.page, pagination.pageSize, true);
  };

  const handleRetry = () => {
    void loadApprovals(pagination.page, pagination.pageSize, false);
  };

  const handleExport = async () => {
    setExporting(true);
    try {
      // Fetch all approvals for export using backend filter with server-side filtering
      const baseParams = getFilterParams();
      const minutes = await fetchAllPaginatedResults<Record<string, unknown>>(
        async (page, pageSize) => {
          const params = new URLSearchParams(baseParams.toString());
          params.set('page', String(page));
          params.set('page_size', String(pageSize));
          const response = await apiFetch<Record<string, unknown>>(
            `/correspondence/minutes/?${params.toString()}`,
          );
          const results = Array.isArray(response.results)
            ? response.results
            : Array.isArray(response)
              ? response
              : [];
          return {
            results,
            count: typeof response.count === 'number' ? response.count : results.length,
            next: typeof response.next === 'string' ? response.next : null,
          };
        },
      );
      
      const exportData = minutes
        .map((m: Record<string, unknown>) => {
          const correspondenceDetails = (m.correspondence_details as Record<string, unknown>) || {};
          const user = (m.user as Record<string, unknown>) || {};
          const sealData = (m.seal_data as Record<string, unknown>) || {};
          return {
            'Reference Number': (correspondenceDetails.reference_number as string) || 'N/A',
            'Subject': (correspondenceDetails.subject as string) || 'N/A',
            'Executive': (user.first_name && user.last_name) 
              ? `${user.first_name as string} ${user.last_name as string}` 
              : (user.username as string) || 'Unknown',
            'Role': (user.system_role_name as string) || (m.grade_level as string) || 'Executive',
            'Office': (sealData.office_name as string) || 'N/A',
            'Office Title': (sealData.office_title as string) || 'N/A',
            'Serial Number': (sealData.serial_number as string) || 'N/A',
            'Sealed At': formatDateTime((sealData.sealed_at as string) || (m.timestamp as string) || ''),
            'Seal status': Object.keys(sealData).length === 0
              ? 'Not sealed'
              : sealData.is_valid === false ? 'Invalid' : 'Valid',
            'Record status': (correspondenceDetails.status as string) || '',
            'Verification URL': (sealData.verification_url as string) || '',
          };
        });

      exportToCSV(exportData, [
        { key: 'Reference Number', label: 'Reference Number' },
        { key: 'Subject', label: 'Subject' },
        { key: 'Executive', label: 'Executive' },
        { key: 'Role', label: 'Role' },
        { key: 'Office', label: 'Office' },
        { key: 'Office Title', label: 'Office Title' },
        { key: 'Serial Number', label: 'Serial Number' },
        { key: 'Sealed At', label: 'Sealed At' },
        { key: 'Seal status', label: 'Seal status' },
        { key: 'Record status', label: 'Record status' },
        { key: 'Verification URL', label: 'Verification URL' },
      ], {
        filename: `executive-approvals-${new Date().toISOString().split('T')[0]}.csv`,
      });

      toast.success(`Exported ${exportData.length} approvals successfully`);
    } catch (err: unknown) {
      toast.error('Failed to export approvals. Please try again.');
      logError('Export error:', err);
    } finally {
      setExporting(false);
    }
  };

  // Server-side filtering is now used, so we just use approvals directly
  // Sorting is handled by backend via the ordering parameter
  const filteredApprovals = approvals;

  // Use pagination hook with backend count
  const pagination = usePagination({
    totalCount: count,
  });

  const filterKey = [level, debouncedSearch, filterRole, filterStatus, dateFrom, dateTo, sortBy, sortOrder].join('\u0000');
  const previousFilterKeyRef = useRef(filterKey);

  // Load data when pagination or filters change. Reset to page one before fetching
  // so a filter change never requests the previous page and then page one.
  useEffect(() => {
    // Wait for saved filters so the register does not load twice on mount.
    if (!filtersRestored) return;
    const filtersChanged = previousFilterKeyRef.current !== filterKey;
    previousFilterKeyRef.current = filterKey;
    if (filtersChanged && pagination.page !== 1) {
      pagination.goToFirstPage();
      return;
    }
    void loadApprovals(pagination.page, pagination.pageSize);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [filtersRestored, filterKey, pagination.page, pagination.pageSize, loadApprovals]);

  // Sync pagination with URL
  useEffect(() => {
    const params = new URLSearchParams();
    if (level === 'departmental') params.set('level', 'departmental');
    if (searchQuery) params.set('search', searchQuery);
    if (effectiveRoleFilter !== 'all') params.set('role', effectiveRoleFilter);
    if (filterStatus !== 'all') params.set('status', filterStatus);
    if (dateFrom) params.set('dateFrom', dateFrom);
    if (dateTo) params.set('dateTo', dateTo);
    if (sortBy !== 'sealedAt') params.set('sortBy', sortBy);
    if (sortOrder !== 'desc') params.set('sortOrder', sortOrder);
    if (pagination.page > 1) params.set('page', String(pagination.page));
    if (pagination.pageSize !== 25) params.set('pageSize', String(pagination.pageSize));

    const newUrl = params.toString() ? `${window.location.pathname}?${params.toString()}` : window.location.pathname;
    window.history.replaceState({}, '', newUrl);
  }, [level, searchQuery, effectiveRoleFilter, filterStatus, dateFrom, dateTo, sortBy, sortOrder, pagination.page, pagination.pageSize]);

  const hasActiveFilters = useMemo(() => {
    return !!(debouncedSearch || effectiveRoleFilter !== "all" || filterStatus !== "all" || dateFrom || dateTo);
  }, [debouncedSearch, effectiveRoleFilter, filterStatus, dateFrom, dateTo]);

  const clearFilters = () => {
    setSearchQuery("");
    setFilterRole("all");
    setFilterStatus("all");
    setDateFrom("");
    setDateTo("");
  };

  // With server-side pagination, filteredApprovals already contains the current page
  // Client-side filtering is applied to the current page's data only
  // Summary: total from API count; other figures are for the current page only (quick scan).
  const statistics = useMemo(() => {
    const filtered = filteredApprovals;
    return {
      total: count,
      valid: filtered.filter((a) => a.sealStatus === 'valid').length,
      invalid: filtered.filter((a) => a.sealStatus === 'invalid').length,
      endorsements: filtered.filter((a) => a.approvalRole === 'endorsement').length,
      approvals: filtered.filter((a) => a.approvalRole === 'approval').length,
      thisMonth: filtered.filter((a) => {
        const date = new Date(a.sealedAt);
        const now = new Date();
        return date.getMonth() === now.getMonth() && date.getFullYear() === now.getFullYear();
      }).length,
    };
  }, [filteredApprovals, count]);

  const ApprovalRow = ({ approval }: { approval: ExecutiveApproval }) => {
    const officeDisplay =
      approval.officeTitle && approval.officeTitle !== approval.officeName
        ? `${approval.officeName} - ${approval.officeTitle}`
        : approval.officeName || approval.officeTitle;

    const openApprovalPdf = async () => {
      try {
        setPdfLoadingId(approval.id);
        const pdfBlob = await apiFetch<Blob>(`/correspondence/minutes/${approval.id}/approval-pdf/`, {
          responseType: 'blob',
        });
        const fileName = `approval-${approval.correspondenceReference || approval.correspondenceId}-${approval.id}.pdf`;
        setPdfPreview({
          title: approval.correspondenceSubject || 'Approval PDF',
          fileName,
          bytes: await pdfBlob.arrayBuffer(),
          correspondenceId: approval.correspondenceId,
        });
      } catch (error: unknown) {
        logError('Failed to load PDF:', error);
        toast.error(`Failed to load PDF: ${error instanceof Error ? error.message : String(error)}`);
        router.push(`/correspondence/${approval.correspondenceId}`);
      } finally {
        setPdfLoadingId(null);
      }
    };

    const verifyUrl =
      typeof window !== 'undefined'
        ? `${window.location.origin}/verify/${approval.serialNumber}`
        : approval.verificationUrl;

    const sealLabel =
      approval.sealStatus === 'valid'
        ? 'Valid'
        : approval.sealStatus === 'invalid'
          ? 'Invalid'
          : 'Not sealed';
    const decisionLabel =
      approval.approvalRole === 'endorsement'
        ? 'Endorsement'
        : approval.approvalRole === 'approval'
          ? 'Approval'
          : '—';
    const statusBadge = approval.recordStatus
      ? getCorrespondenceStatusBadge(approval.recordStatus)
      : null;

    return (
      <TableRow className="align-top">
        <TableCell className="px-3 py-2">
          <Link
            href={`/correspondence/${approval.correspondenceId}`}
            className="block min-w-0"
            title={approval.correspondenceSubject}
          >
            <span className="line-clamp-2 text-[13px] font-medium leading-snug text-foreground hover:text-primary-text">
              {approval.correspondenceSubject}
            </span>
          </Link>
          <span className="mt-0.5 block truncate font-mono text-[11px] text-muted-foreground">
            {approval.correspondenceReference}
          </span>
        </TableCell>
        <TableCell className="px-3 py-2">
          <span className="block truncate text-[13px] font-medium text-foreground">
            {approval.sealedBy}
          </span>
          <span className="mt-0.5 block truncate text-[11px] text-muted-foreground">
            {approval.sealedByRole}
          </span>
        </TableCell>
        <TableCell className="px-3 py-2">
          <span className="block truncate text-xs text-muted-foreground" title={officeDisplay}>
            {officeDisplay}
          </span>
        </TableCell>
        <TableCell className="px-3 py-2 whitespace-nowrap text-xs tabular-nums text-muted-foreground">
          <span title={formatDateTime(approval.sealedAt)}>{formatDateShort(approval.sealedAt)}</span>
        </TableCell>
        <TableCell className="px-3 py-2">
          {statusBadge ? (
            <Badge
              variant={statusBadge.variant}
              className={cn('h-5 whitespace-nowrap px-1.5 text-[10px]', statusBadge.className)}
            >
              {statusBadge.label}
            </Badge>
          ) : (
            <span className="text-xs text-muted-foreground">—</span>
          )}
        </TableCell>
        <TableCell className="px-3 py-2">
          {isDepartmental ? (
            <Badge variant="outline" className="h-5 px-1.5 text-[10px]">
              {decisionLabel}
            </Badge>
          ) : (
            <div className="flex min-w-0 flex-col items-start gap-1">
              <Badge
                variant={approval.sealStatus === 'invalid' ? 'destructive' : 'outline'}
                className={cn(
                  'h-5 px-1.5 text-[10px]',
                  approval.sealStatus === 'valid' &&
                    'border-emerald-500/40 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300',
                  approval.sealStatus === 'none' && 'text-muted-foreground',
                )}
              >
                {sealLabel}
              </Badge>
              {approval.sealStatus !== 'none' && approval.serialNumber !== 'N/A' ? (
                <span className="truncate font-mono text-[10px] text-muted-foreground" title={approval.serialNumber}>
                  {approval.serialNumber}
                </span>
              ) : null}
            </div>
          )}
        </TableCell>
        <TableCell className="px-3 py-2 text-right">
          <div className="flex items-center justify-end gap-0.5">
            <Tooltip>
              <TooltipTrigger asChild>
                <Button
                  type="button"
                  variant="ghost"
                  size="icon"
                  className="h-7 w-7 text-muted-foreground hover:text-foreground"
                  aria-label="Open approval PDF"
                  disabled={pdfLoadingId === approval.id}
                  onClick={() => void openApprovalPdf()}
                >
                  {pdfLoadingId === approval.id ? (
                    <Loader2 className="h-4 w-4 animate-spin" />
                  ) : (
                    <FileText className="h-4 w-4" />
                  )}
                </Button>
              </TooltipTrigger>
              <TooltipContent side="left">Open approval PDF</TooltipContent>
            </Tooltip>
            <Tooltip>
              <TooltipTrigger asChild>
                <Button
                  type="button"
                  variant="ghost"
                  size="icon"
                  className="h-7 w-7 text-muted-foreground hover:text-foreground"
                  aria-label="View correspondence"
                  onClick={() => router.push(`/correspondence/${approval.correspondenceId}`)}
                >
                  <ExternalLink className="h-4 w-4" />
                </Button>
              </TooltipTrigger>
              <TooltipContent side="left">View correspondence</TooltipContent>
            </Tooltip>
            <Tooltip>
              <TooltipTrigger asChild>
                <Button
                  type="button"
                  variant="ghost"
                  size="icon"
                  className="h-7 w-7 text-muted-foreground hover:text-foreground"
                  aria-label="Verify seal"
                  disabled={approval.sealStatus === 'none'}
                  onClick={() => window.open(verifyUrl, '_blank')}
                >
                  <QrCode className="h-4 w-4" />
                </Button>
              </TooltipTrigger>
              <TooltipContent side="left">Verify seal</TooltipContent>
            </Tooltip>
          </div>
        </TableCell>
      </TableRow>
    );
  };

  return (
    <>
      <QueuePageShell
        title={isDepartmental ? "Departmental Approvals" : "Executive Approvals"}
        subtitle={isDepartmental ? "Departmental and endorsement history — scope-filtered by your office" : "Executive Register — MD approvals with seal status (seal shown as column, not filter)"}
        actions={(
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <Button variant="outline" size="compact">
                <MoreVertical className="h-4 w-4" />
                More
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end">
              <DropdownMenuItem onClick={handleRefresh} disabled={loading || refreshing}>
                <RefreshCw className={`h-4 w-4 mr-2 ${refreshing ? 'animate-spin' : ''}`} />
                Refresh
              </DropdownMenuItem>
              <DropdownMenuItem onClick={handleExport} disabled={exporting || loading || count === 0}>
                <Download className={`h-4 w-4 mr-2 ${exporting ? 'animate-spin' : ''}`} />
                {exporting ? 'Exporting…' : 'Export CSV'}
              </DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>
        )}
        stats={(
          <StatStrip
            items={isDepartmental ? [
              { key: 'total', label: 'Total approvals', value: statistics.total },
              { key: 'endorsements', label: 'Endorsements (page)', value: statistics.endorsements },
              { key: 'approvals', label: 'Final approvals (page)', value: statistics.approvals },
              { key: 'thisMonth', label: 'This month (page)', value: statistics.thisMonth },
            ] : [
              { key: 'total', label: 'Total approvals', value: statistics.total },
              { key: 'valid', label: 'Valid (page)', value: statistics.valid },
              { key: 'invalid', label: 'Invalid (page)', value: statistics.invalid },
              { key: 'thisMonth', label: 'This month (page)', value: statistics.thisMonth },
            ]}
          />
        )}
      >
        {/* Level tabs */}
        <HubTabList tabs={approvalTabs} />
        {/* Inline filter bar */}
        <div className="rounded-xl bg-muted/30 p-2">
          <div className="flex flex-wrap items-center gap-2">
            <div className="relative min-w-[200px] flex-1 max-w-sm">
              <Search className="absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted-foreground" />
              <Input placeholder="Search approvals..." value={searchQuery} onChange={(e) => setSearchQuery(e.target.value)} className="h-8 pl-8 text-xs" />
            </div>
            {isDepartmental ? (
              <Select value={effectiveRoleFilter} onValueChange={setFilterRole}>
                <SelectTrigger className="h-8 w-[140px] text-xs" aria-label="Filter by role"><SelectValue placeholder="All Roles" /></SelectTrigger>
                <SelectContent>
                  <SelectItem value="all">All Roles</SelectItem>
                  <SelectItem value="approval">Final Approval</SelectItem>
                  <SelectItem value="endorsement">Endorsement</SelectItem>
                </SelectContent>
              </Select>
            ) : (
              <Select value={effectiveRoleFilter} onValueChange={setFilterRole}>
                <SelectTrigger className="h-8 w-[130px] text-xs" aria-label="Filter by role"><SelectValue placeholder="All Roles" /></SelectTrigger>
                <SelectContent>
                  <SelectItem value="all">All Roles</SelectItem>
                  <SelectItem value="md">MD</SelectItem>
                </SelectContent>
              </Select>
            )}
            <Select value={filterStatus} onValueChange={setFilterStatus}>
              <SelectTrigger className="h-8 w-[130px] text-xs" aria-label="Filter by record status"><SelectValue placeholder="All Statuses" /></SelectTrigger>
              <SelectContent>
                <SelectItem value="all">All Statuses</SelectItem>
                {RECORD_STATUS_OPTIONS.map((option) => (
                  <SelectItem key={option.value} value={option.value}>{option.label}</SelectItem>
                ))}
              </SelectContent>
            </Select>
            <DateRangePicker dateFrom={dateFrom} dateTo={dateTo} onDateFromChange={setDateFrom} onDateToChange={setDateTo} />
            <Select value={`${sortBy}-${sortOrder}`} onValueChange={(value) => { const [by, order] = value.split('-'); setSortBy(by); setSortOrder(order as 'asc' | 'desc'); }}>
              <SelectTrigger className="h-8 w-[150px] text-xs"><SelectValue /></SelectTrigger>
              <SelectContent>
                <SelectItem value="sealedAt-desc">Newest first</SelectItem>
                <SelectItem value="sealedAt-asc">Oldest first</SelectItem>
                <SelectItem value="reference-asc">Reference A–Z</SelectItem>
                <SelectItem value="reference-desc">Reference Z–A</SelectItem>
              </SelectContent>
            </Select>
            {hasActiveFilters && <Button variant="ghost" size="sm" onClick={clearFilters} className="h-8 text-xs">Clear</Button>}
          </div>
      </div>

        {loading && !refreshing ? (
          <div className="overflow-hidden rounded-xl border border-border/60" aria-busy="true" aria-live="polite">
            {Array.from({ length: 5 }).map((_, index) => (
              <div
                key={index}
                className="flex h-12 items-center gap-4 border-b border-border/60 px-3 last:border-0"
              >
                <Skeleton className="h-3.5 w-1/3" />
                <Skeleton className="h-3 w-24" />
                <Skeleton className="h-3 w-28" />
                <Skeleton className="h-5 w-16 rounded-full" />
              </div>
            ))}
            <span className="sr-only">Loading…</span>
          </div>
        ) : error ? (
          <ErrorState
            title={isDepartmental ? "Error loading departmental approvals" : "Error loading executive approvals"}
            message={error}
            onRetry={handleRetry}
            retryLabel="Retry"
            variant="inline"
          />
        ) : filteredApprovals.length === 0 ? (
          <EmptyState
            icon={<Shield className={registryQueueEmptyIconClass} />}
            title={hasActiveFilters ? 'No approvals match your filters' : isDepartmental ? 'No departmental approvals found' : 'No executive approvals found'}
            message={
              hasActiveFilters
                ? 'Try adjusting your search or filters to see more results.'
                : isDepartmental
                  ? 'Departmental endorsements for your office will appear here (includes historical departmental approvals).'
                  : 'Executive approvals (MD, Executive+Approval) will appear here once they are created. Seal status is shown as a column.'
            }
            actionLabel={hasActiveFilters ? 'Clear Filters' : undefined}
            onAction={hasActiveFilters ? clearFilters : undefined}
          />
        ) : (
          <>
            <p className="text-[11px] text-muted-foreground sm:hidden">
              Swipe the table sideways to see all columns.
            </p>
            <div className="overflow-hidden rounded-xl border border-border/60">
              <Table
                aria-label={isDepartmental ? 'Departmental approvals register' : 'Executive approvals register'}
                className="min-w-[1050px]"
              >
                <TableHeader>
                  <TableRow className="h-8 hover:bg-transparent">
                    <TableHead className="h-8 min-w-[240px] px-3 text-xs">Document</TableHead>
                    <TableHead className="h-8 w-[160px] px-3 text-xs">Executive</TableHead>
                    <TableHead className="h-8 w-[190px] px-3 text-xs">Office</TableHead>
                    <TableHead className="h-8 w-[100px] px-3 text-xs">Sealed</TableHead>
                    <TableHead className="h-8 w-[110px] px-3 text-xs">Status</TableHead>
                    <TableHead className="h-8 w-[150px] px-3 text-xs">
                      {isDepartmental ? 'Decision' : 'Seal'}
                    </TableHead>
                    <TableHead className="h-8 w-[110px] px-3 text-right text-xs">
                      <span className="sr-only">Actions</span>
                    </TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {filteredApprovals.map((approval) => (
                    <ApprovalRow key={approval.id} approval={approval} />
                  ))}
                </TableBody>
              </Table>
            </div>
          </>
        )}

        {count > 0 && (
          <PaginationControls
            pagination={pagination}
            showPageSizeSelector={true}
            showGoToPage={true}
            className="border-t border-border/60 pt-4"
          />
        )}
      </QueuePageShell>

      <Dialog open={Boolean(pdfPreview)} onOpenChange={(open) => !open && setPdfPreview(null)}>
        <DialogContent size="2xl" height="fill">
          <DialogHeader>
            <DialogTitle className="truncate pr-8">{pdfPreview?.title || 'Approval PDF'}</DialogTitle>
            <DialogDescription className="sr-only">Preview of the approval PDF.</DialogDescription>
          </DialogHeader>
          <div className="flex-1 overflow-auto border border-border rounded-lg bg-muted/20">
            {pdfPreview ? (
              <SecurePdfCanvasPreview data={pdfPreview.bytes} minHeightClassName="min-h-[560px]" />
            ) : null}
          </div>
          <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t">
            <p className="text-xs text-muted-foreground">
              Canvas preview — use Download / Print (no browser PDF toolbar).
            </p>
            <div className="flex gap-2">
              <Button variant="outline" onClick={() => setPdfPreview(null)}>
                Close
              </Button>
              <Button
                variant="outline"
                disabled={!pdfPreview || pdfActionBusy}
                onClick={() => {
                  if (!pdfPreview) return;
                  downloadPdfBlob(
                    new Blob([pdfPreview.bytes], { type: 'application/pdf' }),
                    pdfPreview.fileName,
                  );
                }}
              >
                <Download className="h-4 w-4 mr-2" />
                Download
              </Button>
              <Button
                disabled={!pdfPreview || pdfActionBusy}
                onClick={() => {
                  if (!pdfPreview) return;
                  setPdfActionBusy(true);
                  void printPdfBlob(new Blob([pdfPreview.bytes], { type: 'application/pdf' }))
                    .catch((err) => {
                      logError('Approval PDF print failed', err);
                      toast.error(err instanceof Error ? err.message : 'Print failed');
                    })
                    .finally(() => setPdfActionBusy(false));
                }}
              >
                <Printer className="h-4 w-4 mr-2" />
                Print
              </Button>
            </div>
          </div>
        </DialogContent>
      </Dialog>
    </>
  );
}

export default function ApprovalsPage() {
  const visibility = useSidebarVisibility();

  if (!visibility.isVisibilityReady) return null;

  if (!visibility.showExecutiveApprovals && !visibility.showDepartmentalApprovals) {
    return (
      <QueuePageShell
        title="Approvals"
        subtitle="Executive and departmental approval registers"
      >
        <PermissionDeniedCard
          title="Approvals access required"
          check={null}
          fallbackMessage="Your role does not include approval or endorsement register access."
        />
      </QueuePageShell>
    );
  }

  return (
    <Suspense fallback={null}>
      <ApprovalsForm />
    </Suspense>
  );
}
