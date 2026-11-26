"use client";

import { User } from "lucide-react";
import { ChoiceCombobox } from "@/components/shared/search-combobox";
import type { ActingCandidate } from "@/lib/api/acting-appointments";

interface ActingOfficerComboboxProps {
  candidates: ActingCandidate[];
  value?: string;
  onSelect: (userId: string) => void;
  placeholder?: string;
  ariaLabel?: string;
  ariaInvalid?: boolean;
  className?: string;
  disabled?: boolean;
  onOpenChange?: (open: boolean) => void;
}

/** Searchable picker for eligible colleagues, sharing the office picker chrome. */
export function ActingOfficerCombobox({
  candidates,
  value,
  onSelect,
  placeholder = "Select colleague",
  ariaLabel,
  ariaInvalid = false,
  className,
  disabled = false,
  onOpenChange,
}: ActingOfficerComboboxProps) {
  return (
    <ChoiceCombobox
      options={candidates.map((candidate) => ({
        id: candidate.id,
        name: candidate.name,
        meta: [candidate.gradeLevel, candidate.officeName].filter(Boolean).join(" · ") || undefined,
        keywords: [candidate.name, candidate.username ?? "", candidate.officeName ?? ""],
      }))}
      value={value}
      onSelect={onSelect}
      placeholder={placeholder}
      searchPlaceholder="Search colleagues..."
      emptyMessage="No eligible officers found"
      icon={<User className="h-4 w-4" />}
      ariaLabel={ariaLabel}
      ariaInvalid={ariaInvalid}
      className={className}
      disabled={disabled}
      onOpenChange={onOpenChange}
    />
  );
}
