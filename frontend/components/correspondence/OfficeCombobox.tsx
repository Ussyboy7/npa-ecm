"use client";

import { useMemo } from "react";
import { Building2 } from "lucide-react";
import { CommandGroup } from "@/components/ui/command";
import { SearchCombobox, SearchComboboxItem } from "@/components/shared/search-combobox";

export interface OfficeSelectOption {
  id: string;
  name: string;
  officeType?: string;
  directorateId?: string | null;
  divisionId?: string | null;
}

interface OfficeComboboxProps {
  offices: OfficeSelectOption[];
  value?: string;
  onSelect: (officeId: string) => void;
  placeholder?: string;
  ariaLabel?: string;
  emptyMessage?: string;
  excludeOfficeIds?: string[];
  ariaInvalid?: boolean;
  className?: string;
}

const OFFICE_TYPE_LABELS: Record<string, string> = {
  md: "Managing Director",
  ed: "Executive Director",
  gm: "General Manager",
  agm: "Assistant General Manager",
  directorate: "Directorate Offices",
  division: "Division Offices",
  department: "Department Offices",
  unit: "Units / Sections",
  registry: "Registry / Secretariat",
  project: "Programme / Project Offices",
  custom: "Other Offices",
};

/** Human-readable office type for compact summaries ("md" → "Managing Director"). */
export const officeTypeLabel = (officeType?: string | null): string | undefined =>
  officeType ? OFFICE_TYPE_LABELS[officeType] ?? officeType : undefined;

const OFFICE_TYPE_ORDER = [
  "md",
  "ed",
  "gm",
  "agm",
  "directorate",
  "division",
  "department",
  "unit",
  "registry",
  "project",
  "custom",
];

export function OfficeCombobox({
  offices,
  value,
  onSelect,
  placeholder = "Select office...",
  ariaLabel,
  emptyMessage = "No offices found",
  excludeOfficeIds = [],
  ariaInvalid = false,
  className,
}: OfficeComboboxProps) {
  const selectedOffice = offices.find((office) => office.id === value);
  const excluded = useMemo(() => new Set(excludeOfficeIds), [excludeOfficeIds]);

  const groupedOffices = useMemo(() => {
    const groups = new Map<string, OfficeSelectOption[]>();
    for (const type of OFFICE_TYPE_ORDER) {
      groups.set(type, []);
    }
    for (const office of offices) {
      if (excluded.has(office.id)) continue;
      const type = OFFICE_TYPE_ORDER.includes(office.officeType ?? "")
        ? (office.officeType as string)
        : "custom";
      groups.get(type)!.push(office);
    }
    for (const group of groups.values()) {
      group.sort((a, b) => a.name.localeCompare(b.name));
    }
    return groups;
  }, [offices, excluded]);

  const availableCount = useMemo(
    () => Array.from(groupedOffices.values()).reduce((count, group) => count + group.length, 0),
    [groupedOffices],
  );

  return (
    <SearchCombobox
      selectedLabel={selectedOffice?.name}
      selectedIcon={<Building2 className="h-4 w-4 shrink-0" />}
      placeholder={placeholder}
      searchPlaceholder="Search offices..."
      emptyMessage={availableCount === 0 ? "All offices already selected" : emptyMessage}
      ariaLabel={ariaLabel}
      ariaInvalid={ariaInvalid}
      className={className}
    >
      {OFFICE_TYPE_ORDER.map((type) => {
        const group = groupedOffices.get(type);
        if (!group || group.length === 0) return null;
        return (
          <CommandGroup key={type} heading={OFFICE_TYPE_LABELS[type] ?? type}>
            {group.map((office) => (
              <SearchComboboxItem
                key={office.id}
                value={office.id}
                label={office.name}
                icon={<Building2 className="h-4 w-4" />}
                keywords={[office.name, office.officeType ?? ""]}
                selected={value === office.id}
                onSelect={() => onSelect(office.id)}
              />
            ))}
          </CommandGroup>
        );
      })}
    </SearchCombobox>
  );
}
