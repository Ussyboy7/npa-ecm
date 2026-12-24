import type { Directorate, Division, Department, Office, OfficeMembership, AssistantAssignment, Role } from './organization-types';
import type { User } from './npa-structure';
import { isRecord, asString } from '@/lib/type-utils';

const asStringOptional = (value: unknown): string | undefined => {
  if (value === null || value === undefined) return undefined;
  if (typeof value === 'string') return value;
  return String(value);
};

const asBoolean = (value: unknown, fallback = false): boolean => (typeof value === 'boolean' ? value : fallback);

const normalizeId = (value: unknown): string | undefined => {
  if (value === null || value === undefined) return undefined;
  if (typeof value === 'object') {
    if ('id' in (value as Record<string, unknown>)) {
      return normalizeId((value as Record<string, unknown>).id);
    }
    if ('pk' in (value as Record<string, unknown>)) {
      return normalizeId((value as Record<string, unknown>).pk);
    }
  }
  return String(value);
};

const mapApiUserToUser = (user: Record<string, unknown>): User => {
  const fullName = [user.first_name, user.middle_name, user.last_name]
    .map((part) => asString(part, '').trim())
    .filter(Boolean)
    .join(' ');
  let roleName = asString(user.system_role_name, '');

  const uuidPattern = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

  if ((!roleName || uuidPattern.test(roleName)) && isRecord(user.system_role)) {
    roleName = asString(user.system_role.name, '');
  }

  if (!roleName || uuidPattern.test(roleName)) {
    roleName = '';
  }
  const permissionsRaw = isRecord(user.permissions) ? user.permissions : undefined;
  const rolePermissions =
    permissionsRaw
      ? (Object.fromEntries(
          Object.entries(permissionsRaw).map(([key, value]) => [key, Boolean(value)]),
        ) as Record<string, boolean>)
      : undefined;
  return {
    id: asString(user.id ?? user.username),
    username: asStringOptional(user.username),
    name: fullName.length > 0 ? fullName : asString(user.username, 'User'),
    email: asString(user.email),
    employeeId: asString(user.employee_id),
    personnelNumber: asStringOptional(user.personnel_number),
    honorific: asStringOptional(user.honorific),
    firstName: asStringOptional(user.first_name),
    middleName: asStringOptional(user.middle_name),
    lastName: asStringOptional(user.last_name),
    designation: asStringOptional(user.designation),
    gradeLevel: asString(user.grade_level),
    systemRole: roleName,
    directorate: normalizeId(user.directorate ?? user.directorate_id),
    division: normalizeId(user.division ?? user.division_id),
    department: normalizeId(user.department ?? user.department_id),
    avatar: undefined,
    active: asBoolean(user.is_active, true),
    isSuperuser: asBoolean(user.is_superuser, false),
    rolePermissions,
  };
};

const mapApiDirectorate = (item: Record<string, unknown>): Directorate => ({
  id: asString(item.id),
  name: asString(item.name, 'Directorate'),
  code: asString(item.code, `DIR-${asString(item.id).slice(0, 6).toUpperCase()}`),
  shortName: asStringOptional(item.short_name ?? item.shortName),
  description: asString(item.description),
  executiveDirectorId: normalizeId(item.executive_director ?? item.executive_director_id),
  executiveDirectorName: asStringOptional(item.executive_director_name) ?? null,
  isActive: asBoolean(item.is_active, true),
});

const mapApiDivision = (item: Record<string, unknown>): Division => ({
  id: asString(item.id),
  name: asString(item.name, 'Division'),
  code: asString(item.code, `DIV-${asString(item.id).slice(0, 6).toUpperCase()}`),
  shortName: asStringOptional(item.short_name ?? item.shortName),
  directorateId: normalizeId(item.directorate ?? item.directorate_id) ?? '',
  generalManagerId:
    item.general_manager === null || item.general_manager === undefined
      ? item.general_manager
      : asString(item.general_manager ?? item.general_manager_id ?? ''),
  generalManagerName: asStringOptional(item.general_manager_name) ?? null,
  isActive: asBoolean(item.is_active, true),
});

const mapApiDepartment = (item: Record<string, unknown>): Department => ({
  id: asString(item.id),
  name: asString(item.name, 'Department'),
  code: asString(item.code, `DEPT-${asString(item.id).slice(0, 6).toUpperCase()}`),
  shortName: asStringOptional(item.short_name ?? item.shortName),
  divisionId: normalizeId(item.division ?? item.division_id) ?? '',
  assistantGeneralManagerId:
    item.head_of_department === null || item.head_of_department === undefined
      ? item.head_of_department
      : asString(item.head_of_department ?? item.head_of_department_id ?? ''),
  assistantGeneralManagerName: asStringOptional(item.head_of_department_name) ?? null,
  isActive: asBoolean(item.is_active, true),
});

/**
 * API assignment → UI assignment.
 *
 * The kind and its permissions come from their own fields. They used to be
 * inferred from `can_approve`, so every reload rewrote what was saved: a TA
 * came back holding approve, and a PA came back without respond.
 */
const mapApiDelegation = (item: Record<string, unknown>): AssistantAssignment => {
  const permissions: string[] = [];
  if (asBoolean(item.can_view, true)) permissions.push('view');
  if (asBoolean(item.can_forward, true)) permissions.push('forward');
  if (asBoolean(item.can_respond, false)) permissions.push('respond');
  if (asBoolean(item.can_minute, true)) permissions.push('minute');
  if (asBoolean(item.can_approve, false)) permissions.push('approve');

  const principal = isRecord(item.principal) ? item.principal : undefined;
  const assistant = isRecord(item.assistant) ? item.assistant : undefined;

  return {
    id: asString(item.id),
    executiveId: asString(item.principal_id ?? (principal ? principal.id : undefined)),
    assistantId: asString(item.assistant_id ?? (assistant ? assistant.id : undefined)),
    type: item.assistant_type === 'TA' ? 'TA' : 'PA',
    specialization: undefined,
    permissions,
  };
};

/**
 * UI assignment → API payload. The kind travels as its own field; permissions
 * are sent one flag at a time, so a TA never inherits approve from being a TA.
 */
const buildDelegationPayload = (
  assignment: Omit<AssistantAssignment, 'id'> | Partial<AssistantAssignment>,
) => {
  const permissions =
    'permissions' in assignment && Array.isArray(assignment.permissions)
      ? assignment.permissions
      : undefined;
  const type = 'type' in assignment ? assignment.type : undefined;

  return cleanPayload({
    principal_id: 'executiveId' in assignment ? assignment.executiveId : undefined,
    assistant_id: 'assistantId' in assignment ? assignment.assistantId : undefined,
    assistant_type: type,
    can_view: permissions ? permissions.includes('view') : undefined,
    can_forward: permissions ? permissions.includes('forward') : undefined,
    can_respond: permissions ? permissions.includes('respond') : undefined,
    can_minute: permissions ? permissions.includes('minute') : undefined,
    can_approve: permissions ? permissions.includes('approve') : undefined,
    active: permissions ? true : undefined,
  });
};

const mapApiRole = (item: Record<string, unknown>): Role => ({
  id: asString(item.id),
  name: asString(item.name, 'Role'),
  description: asString(item.description),
  isActive: asBoolean(item.is_active, true),
  isSystem: asBoolean(item.is_system, false),
  permissions: (isRecord(item.permissions) ? (item.permissions as Record<string, boolean>) : {}) ?? {},
  userCount: typeof item.user_count === 'number' ? item.user_count : 0,
  activeUserCount: typeof item.active_user_count === 'number' ? item.active_user_count : undefined,
  createdAt: asStringOptional(item.created_at),
  updatedAt: asStringOptional(item.updated_at),
});

const mapApiOffice = (item: Record<string, unknown>): Office => ({
  id: asString(item.id),
  name: asString(item.name, 'Office'),
  code: asString(item.code, `OFF-${asString(item.id).slice(0, 6).toUpperCase()}`),
  officeType: asString(item.office_type, 'custom'),
  directorateId: normalizeId(item.directorate ?? item.directorate_id),
  divisionId: normalizeId(item.division ?? item.division_id),
  departmentId: normalizeId(item.department ?? item.department_id),
  parentId: normalizeId(item.parent ?? item.parent_id),
  description: asString(item.description),
  isActive: asBoolean(item.is_active, true),
  allowExternalIntake: asBoolean(item.allow_external_intake, true),
  allowLateralRouting: asBoolean(item.allow_lateral_routing, true),
  locationId: normalizeId(item.location ?? item.location_id),
  locationName: asString(item.location_name),
  activeMemberCount: typeof item.active_member_count === 'number' ? item.active_member_count : 0,
  activePrincipalName: asStringOptional(item.active_principal_name) ?? null,
});

export const mapApiOfficeMembership = (item: Record<string, unknown>): OfficeMembership => ({
  id: asString(item.id),
  officeId: normalizeId(item.office ?? item.office_id) ?? '',
  officeName: asStringOptional(item.office_name) ?? (isRecord(item.office) ? asStringOptional(item.office.name) : undefined),
  userId: normalizeId(item.user ?? item.user_id) ?? '',
  userName: asStringOptional(item.user_name) ?? (isRecord(item.user) ? asStringOptional(item.user.name) : undefined),
  userUsername: asStringOptional(item.user_username) ?? (isRecord(item.user) ? asStringOptional(item.user.username) : undefined),
  assignmentRole: asString(item.assignment_role, 'staff'),
  isPrimary: asBoolean(item.is_primary, false),
  canRegister: asBoolean(item.can_register, false),
  canRoute: asBoolean(item.can_route, true),
  canApprove: asBoolean(item.can_approve, false),
  startsAt: asStringOptional(item.starts_at),
  endsAt: asStringOptional(item.ends_at),
  isActive: asBoolean(item.is_active, true),
});

const cleanPayload = (payload: Record<string, unknown>) =>
  Object.fromEntries(
    Object.entries(payload).filter(([, value]) => value !== undefined)
  );

const sortByName = <T extends { name: string }>(items: T[]) =>
  [...items].sort((a, b) => a.name.localeCompare(b.name));

const upsertById = <T extends { id: string }>(items: T[], item: T, comparator?: (items: T[]) => T[]): T[] => {
  const next = items.some((existing) => existing.id === item.id as string)
    ? items.map((existing) => (existing.id === item.id as string ? item : existing))
    : [...items, item];

  return comparator ? comparator(next) : next;
};

/** Seed/debug accounts that duplicate real login users (e.g. +seed-user- emails). */
const isSeedLikeUser = (user: Pick<User, "email" | "username" | "name">): boolean => {
  const email = (user.email || "").toLowerCase();
  const username = (user.username || "").trim().toLowerCase();
  const name = (user.name || "").trim().toLowerCase();

  if (name === "debug" || username === "debug") return true;
  if (username.startsWith("user-")) return true;
  if (email.includes("+seed-user-") || email.includes("+seed@") || email.includes("+seed-")) return true;
  if (username.startsWith("seed-") || username.includes("seed-user")) return true;
  return false;
};

const isCanonicalUser = (user: User): boolean => {
  const username = user.username ?? "";
  if (!username) return true;
  if (username === "superadmin") return true;
  // Prefer real login usernames (gmprocurement) over seed shells (user-gm-procurement).
  if (isSeedLikeUser(user)) return false;
  return !username.startsWith("user-");
};

const userDetailScore = (user: User): number => {
  let score = 0;
  if (user.division) score += 2;
  if (user.department) score += 1;
  if (user.systemRole) score += 1;
  return score;
};

const dedupeUsers = (incoming: User[]): User[] => {
  const byEmail = new Map<string, User>();

  for (const user of incoming) {
    const key = (user.email || user.id).toLowerCase();
    const existing = byEmail.get(key);

    if (!existing) {
      byEmail.set(key, user);
      continue;
    }

    const existingCanonical = isCanonicalUser(existing);
    const candidateCanonical = isCanonicalUser(user);

    if (candidateCanonical && !existingCanonical) {
      byEmail.set(key, user);
      continue;
    }

    if (candidateCanonical === existingCanonical) {
      const existingScore = userDetailScore(existing);
      const candidateScore = userDetailScore(user);
      if (candidateScore > existingScore) {
        byEmail.set(key, user);
      }
    }
  }

  return sortByName(Array.from(byEmail.values()));
};

export {
  asStringOptional,
  asBoolean,
  normalizeId,
  mapApiUserToUser,
  mapApiDirectorate,
  mapApiDivision,
  mapApiDepartment,
  mapApiDelegation,
  buildDelegationPayload,
  mapApiRole,
  mapApiOffice,
  cleanPayload,
  sortByName,
  upsertById,
  isCanonicalUser,
  isSeedLikeUser,
  userDetailScore,
  dedupeUsers,
};
