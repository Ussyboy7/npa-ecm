"use client";

import { useMemo, useState } from "react";
import { ClientErrorBoundary } from "@/components/ClientErrorBoundary";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { ScrollArea, ScrollBar } from "@/components/ui/scroll-area";
import { Checkbox } from "@/components/ui/checkbox";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { cn } from "@/lib/utils";
import { useOrganization } from "@/contexts/OrganizationContext";
import { useCurrentUser } from "@/hooks/use-current-user";
import { usePermissionCatalog } from "@/hooks/use-permission-catalog";
import { getPermissionsByCategory } from "@/lib/role-permissions";
import { getPermissionProfile } from "@/lib/permissions";
import { PermissionDeniedCard } from "@/components/shared/PermissionDeniedCard";
import { toast } from "@/components/ui/sonner";
import { Check, Loader2, Search } from "lucide-react";

export const MATRIX_CATEGORIES = [
  "correspondence",
  "documents",
  "workflow",
  "administration",
  "analytics",
] as const;

const HIGH_RISK_PERMISSIONS = [
  "can_manage_users",
  "can_manage_roles",
  "can_access_system_health",
] as const;

export function PermissionMatrixTab() {
  const { roles, updateRolePermission, updateRolePermissions, refreshOrganizationData } = useOrganization();
  const { currentUser } = useCurrentUser();
  const { permissions, loading: catalogLoading } = usePermissionCatalog();
  const [searchQuery, setSearchQuery] = useState("");
  const [roleFilter, setRoleFilter] = useState("all");
  const [savingCell, setSavingCell] = useState<string | null>(null);
  const [bulkSavingRole, setBulkSavingRole] = useState<string | null>(null);

  const profile = getPermissionProfile(currentUser ?? undefined);
  const canEdit = profile.canManageRoles || currentUser?.isSuperuser;

  const matrixPermissions = useMemo(() => {
    const byCategory = getPermissionsByCategory(
      permissions.filter((p) => MATRIX_CATEGORIES.includes(p.category as (typeof MATRIX_CATEGORIES)[number])),
    );
    const flat = MATRIX_CATEGORIES.flatMap((category) => byCategory[category] ?? []);
    if (!searchQuery.trim()) return flat;
    const q = searchQuery.toLowerCase();
    return flat.filter(
      (p) => p.label.toLowerCase().includes(q) || p.id.toLowerCase().includes(q),
    );
  }, [permissions, searchQuery]);

  const sortedRoles = useMemo(
    () => [...roles].sort((a, b) => a.name.localeCompare(b.name)),
    [roles],
  );

  const visibleRoles = useMemo(
    () =>
      roleFilter === "all"
        ? sortedRoles
        : sortedRoles.filter((role) => role.id === roleFilter),
    [sortedRoles, roleFilter],
  );

  const togglePermission = async (roleId: string, permissionId: string, enabled: boolean) => {
    const role = roles.find((r) => r.id === roleId);
    if (!role || !canEdit) return;

    const cellKey = `${roleId}:${permissionId}`;
    if (
      enabled &&
      (HIGH_RISK_PERMISSIONS as readonly string[]).includes(permissionId)
    ) {
      const confirmed = window.confirm(
        `Grant ${permissionId.replace(/_/g, " ")} to ${role.name}? This is a high-risk permission.`,
      );
      if (!confirmed) return;
    }
    setSavingCell(cellKey);
    try {
      await updateRolePermission(roleId, permissionId, enabled);
      await refreshOrganizationData();
      toast.success("Permission updated", {
        description: `${role.name}: ${enabled ? "granted" : "revoked"} ${permissionId.replace(/_/g, " ")}`,
      });
    } catch (error) {
      toast.error("Update failed", {
        description: error instanceof Error ? error.message : "Could not update role permission",
      });
    } finally {
      setSavingCell(null);
    }
  };

  const setAllVisiblePermissions = async (role: (typeof roles)[number], enabled: boolean) => {
    if (!canEdit || matrixPermissions.length === 0) return;
    if (
      enabled &&
      matrixPermissions.some((permission) =>
        (HIGH_RISK_PERMISSIONS as readonly string[]).includes(permission.id),
      )
    ) {
      const confirmed = window.confirm(
        `Grant all visible permissions to ${role.name}? This includes high-risk permissions.`,
      );
      if (!confirmed) return;
    }
    setBulkSavingRole(role.id);
    try {
      const changes = Object.fromEntries(
        matrixPermissions.map((permission) => [permission.id, enabled]),
      );
      await updateRolePermissions(role.id, changes);
      await refreshOrganizationData();
      toast.success(`Permissions ${enabled ? "granted" : "cleared"}`, {
        description: `${role.name}: ${matrixPermissions.length} visible permission(s) updated.`,
      });
    } catch (error) {
      toast.error("Bulk update failed", {
        description: error instanceof Error ? error.message : "Could not update role permissions",
      });
    } finally {
      setBulkSavingRole(null);
    }
  };

  if (!currentUser) {
    return (
      <div className="flex items-center justify-center py-12">
        <Loader2 className="h-8 w-8 animate-spin text-primary-text" />
      </div>
    );
  }

  if (!canEdit && !profile.canManageUsers) {
    return (
      <PermissionDeniedCard
        title="Role Management Required"
        check={null}
        fallbackMessage="The permission matrix is available to users who can manage roles."
      />
    );
  }

  return (
    <ClientErrorBoundary>
      <div className="space-y-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <p className="text-sm text-muted-foreground">
            Cross-role view of the 36 action permissions. The 7 sidebar keys are edited per role in
            the role form. Select a role to grant or clear its visible permissions in bulk.
          </p>
          {!canEdit ? (
            <Badge variant="secondary">Read-only</Badge>
          ) : (
            <Badge variant="outline">Click cells to toggle</Badge>
          )}
        </div>

        <div className="rounded-xl bg-muted/30 p-2">
          <div className="flex flex-wrap items-center gap-2">
            <Select value={roleFilter} onValueChange={setRoleFilter}>
              <SelectTrigger className="h-8 w-full max-w-[220px] text-xs" aria-label="Filter by role">
                <SelectValue placeholder="All roles" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">All roles</SelectItem>
                {sortedRoles.map((role) => (
                  <SelectItem key={role.id} value={role.id}>
                    {role.name}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            <div className="relative max-w-sm flex-1 min-w-[180px]">
              <Search className="absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted-foreground" />
              <Input
                placeholder="Filter permissions..."
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                className="h-8 pl-8 text-xs"
              />
            </div>
          </div>
        </div>

        {catalogLoading ? (
          <div className="flex items-center justify-center py-8 text-sm text-muted-foreground">
            <Loader2 className="mr-2 h-4 w-4 animate-spin" />
            Loading permission catalog…
          </div>
        ) : (
          <ScrollArea className="w-full whitespace-nowrap rounded-xl border border-border/60">
            <div className="min-w-max">
              <table className="w-full text-xs">
                <thead>
                  <tr className="border-b bg-muted/40">
                    <th className="sticky left-0 z-10 bg-muted/95 px-3 py-2 text-left font-medium min-w-[220px]">
                      Permission
                    </th>
                    {visibleRoles.map((role) => (
                      <th
                        key={role.id}
                        className="px-2 py-2 text-center font-medium min-w-[100px] max-w-[120px]"
                        title={role.description ?? role.name}
                      >
                        <span className="line-clamp-2">{role.name}</span>
                        {canEdit && roleFilter === role.id ? (
                          <div className="mt-1 flex items-center justify-center gap-1">
                            <Button
                              type="button"
                              variant="outline"
                              size="sm"
                              className="h-5 px-1.5 text-[10px]"
                              disabled={bulkSavingRole === role.id || matrixPermissions.length === 0}
                              onClick={() => void setAllVisiblePermissions(role, true)}
                            >
                              Grant all
                            </Button>
                            <Button
                              type="button"
                              variant="outline"
                              size="sm"
                              className="h-5 px-1.5 text-[10px]"
                              disabled={bulkSavingRole === role.id || matrixPermissions.length === 0}
                              onClick={() => void setAllVisiblePermissions(role, false)}
                            >
                              Clear
                            </Button>
                          </div>
                        ) : null}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {matrixPermissions.map((permission) => (
                    <tr key={permission.id} className="border-b last:border-0 hover:bg-muted/20">
                      <td className="sticky left-0 z-10 bg-background px-3 py-2 align-top">
                        <div className="font-medium">{permission.label}</div>
                        <div className="text-[10px] text-muted-foreground capitalize">
                          {permission.category}
                        </div>
                      </td>
                      {visibleRoles.map((role) => {
                        const enabled = Boolean(role.permissions?.[permission.id]);
                        const cellKey = `${role.id}:${permission.id}`;
                        const busy = savingCell === cellKey;
                        return (
                          <td key={role.id} className="px-2 py-2 text-center">
                            {canEdit ? (
                              <Button
                                type="button"
                                variant="ghost"
                                size="sm"
                                className="h-7 w-7 p-0"
                                disabled={busy}
                                onClick={() => void togglePermission(role.id, permission.id, !enabled)}
                                aria-label={`${enabled ? "Revoke" : "Grant"} ${permission.label} for ${role.name}`}
                              >
                                {busy ? (
                                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                                ) : (
                                  <span
                                    aria-hidden="true"
                                    className={cn(
                                      "flex h-4 w-4 items-center justify-center rounded-sm border border-primary",
                                      enabled
                                        ? "bg-primary text-primary-foreground"
                                        : "bg-transparent",
                                    )}
                                  >
                                    {enabled && <Check className="h-3 w-3" />}
                                  </span>
                                )}
                              </Button>
                            ) : (
                              <Checkbox checked={enabled} disabled className="mx-auto" />
                            )}
                          </td>
                        );
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <ScrollBar orientation="horizontal" />
          </ScrollArea>
        )}
      </div>
    </ClientErrorBoundary>
  );
}
