"use client";

import { createContext, useContext, useState, type ReactNode } from "react";
import { useCommandState } from "cmdk";
import { Check, ChevronsUpDown, Search } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import {
  Command,
  CommandEmpty,
  CommandGroup,
  CommandInput,
  CommandItem,
  CommandList,
} from "@/components/ui/command";
import { cn } from "@/lib/utils";

interface SearchComboboxProps {
  /** Text of the current choice; the placeholder shows when there is none. */
  selectedLabel?: string;
  selectedIcon?: ReactNode;
  placeholder: string;
  searchPlaceholder: string;
  emptyMessage: string;
  ariaLabel?: string;
  ariaInvalid?: boolean;
  className?: string;
  disabled?: boolean;
  onOpenChange?: (open: boolean) => void;
  children: ReactNode;
}

const CloseContext = createContext<() => void>(() => {});

/** Distinguishes an empty list from a filter that matched nothing. */
function EmptyState({ message }: { message: string }) {
  const search = useCommandState((state) => state.search);
  return (
    <div className="flex flex-col items-center gap-2 py-4 text-muted-foreground">
      <Search className="h-5 w-5" />
      <p className="text-sm text-center">{search ? `No matches for “${search}”` : message}</p>
    </div>
  );
}

/**
 * The one searchable picker used by the acting sheets: a 36px trigger over a
 * cmdk list, so office, seat and officer controls look and behave alike.
 */
export function SearchCombobox({
  selectedLabel,
  selectedIcon,
  placeholder,
  searchPlaceholder,
  emptyMessage,
  ariaLabel,
  ariaInvalid = false,
  className,
  disabled = false,
  onOpenChange,
  children,
}: SearchComboboxProps) {
  const [open, setOpen] = useState(false);
  const setOpenWithCallback = (next: boolean) => {
    setOpen(next);
    onOpenChange?.(next);
  };

  return (
    // Modal keeps the popover inside the dialog's scroll lock, so wheel and
    // trackpad scrolling work over the list.
    <Popover modal open={open} onOpenChange={setOpenWithCallback}>
      <PopoverTrigger asChild>
        <Button
          variant="outline"
          role="combobox"
          aria-label={ariaLabel ?? placeholder}
          aria-expanded={open}
          aria-invalid={ariaInvalid || undefined}
          disabled={disabled}
          className={cn(
            "w-full justify-between font-normal",
            !selectedLabel && "text-muted-foreground",
            ariaInvalid && "border-destructive",
            className,
          )}
        >
          {selectedLabel ? (
            <span className="flex min-w-0 items-center gap-2">
              {selectedIcon}
              <span className="truncate">{selectedLabel}</span>
            </span>
          ) : (
            <span className="truncate">{placeholder}</span>
          )}
          <ChevronsUpDown className="ml-2 h-4 w-4 shrink-0 opacity-50" />
        </Button>
      </PopoverTrigger>
      <PopoverContent
        className="max-h-[min(420px,var(--radix-popover-content-available-height))] w-[var(--radix-popover-trigger-width)] overflow-hidden p-0"
        align="start"
      >
        <Command className="max-h-[inherit]">
          <CommandInput placeholder={searchPlaceholder} />
          <CommandList className="max-h-none flex-1 min-h-0">
            <CommandEmpty>
              <EmptyState message={emptyMessage} />
            </CommandEmpty>
            <CloseContext.Provider value={() => setOpenWithCallback(false)}>
              {children}
            </CloseContext.Provider>
          </CommandList>
        </Command>
      </PopoverContent>
    </Popover>
  );
}

interface SearchComboboxItemProps {
  value: string;
  label: string;
  /** Second line for compact context, e.g. "grade · office". */
  meta?: string;
  icon?: ReactNode;
  keywords?: string[];
  selected?: boolean;
  onSelect: () => void;
}

export function SearchComboboxItem({
  value,
  label,
  meta,
  icon,
  keywords,
  selected = false,
  onSelect,
}: SearchComboboxItemProps) {
  const close = useContext(CloseContext);
  return (
    <CommandItem
      value={value}
      keywords={keywords}
      onSelect={() => {
        onSelect();
        close();
      }}
    >
      <Check className={cn("mr-2 h-4 w-4 shrink-0", selected ? "opacity-100" : "opacity-0")} />
      {icon ? (
        <span className="mr-2 shrink-0 text-muted-foreground" aria-hidden="true">
          {icon}
        </span>
      ) : null}
      <div className="flex min-w-0 flex-col">
        <span className="truncate">{label}</span>
        {meta ? (
          <span className="truncate text-[11px] leading-snug text-muted-foreground">{meta}</span>
        ) : null}
      </div>
    </CommandItem>
  );
}

export interface ChoiceOption {
  id: string;
  name: string;
  meta?: string;
  keywords?: string[];
}

interface ChoiceComboboxProps {
  options: ChoiceOption[];
  value?: string;
  onSelect: (id: string) => void;
  placeholder: string;
  searchPlaceholder: string;
  emptyMessage: string;
  icon?: ReactNode;
  ariaLabel?: string;
  ariaInvalid?: boolean;
  className?: string;
  disabled?: boolean;
  onOpenChange?: (open: boolean) => void;
}

/** Flat variant of the picker for a ready-made list of choices. */
export function ChoiceCombobox({
  options,
  value,
  onSelect,
  placeholder,
  searchPlaceholder,
  emptyMessage,
  icon,
  ariaLabel,
  ariaInvalid,
  className,
  disabled,
  onOpenChange,
}: ChoiceComboboxProps) {
  const selected = options.find((option) => option.id === value);

  return (
    <SearchCombobox
      selectedLabel={selected?.name}
      selectedIcon={icon}
      placeholder={placeholder}
      searchPlaceholder={searchPlaceholder}
      emptyMessage={emptyMessage}
      ariaLabel={ariaLabel}
      ariaInvalid={ariaInvalid}
      className={className}
      disabled={disabled}
      onOpenChange={onOpenChange}
    >
      <CommandGroup>
        {options.map((option) => (
          <SearchComboboxItem
            key={option.id}
            value={option.id}
            label={option.name}
            meta={option.meta}
            icon={icon}
            keywords={option.keywords}
            selected={value === option.id}
            onSelect={() => onSelect(option.id)}
          />
        ))}
      </CommandGroup>
    </SearchCombobox>
  );
}
