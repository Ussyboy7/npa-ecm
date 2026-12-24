"use client";

import { Building2, ArrowDown, ArrowUp, AlertCircle, CheckCircle2 } from 'lucide-react';
import { cn } from '@/lib/utils';
import { OfficeCombobox, type OfficeSelectOption } from '@/components/correspondence/OfficeCombobox';
import { FlowType } from '../register-utils';

interface OfficeSelectionCardProps {
  offices: OfficeSelectOption[];
  selectedOfficeId: string;
  flowType: FlowType;
  error?: string;
  referenceNumber?: string;
  onOfficeSelect: (officeId: string) => void;
  onFlowTypeChange: (flowType: FlowType) => void;
}

/**
 * One compact row of registration context: flow, registering office, and the
 * reference the registration will carry. It replaces the old standalone card so
 * the form itself stays the only surface on the page.
 */
export function OfficeSelectionCard({
  offices,
  selectedOfficeId,
  flowType,
  error,
  referenceNumber,
  onOfficeSelect,
  onFlowTypeChange,
}: OfficeSelectionCardProps) {
  const hasSingleOffice = offices.length === 1;
  const hasNoOffice = offices.length === 0;

  return (
    <div className="space-y-2">
      <div className="flex flex-col gap-2 rounded-xl border border-border bg-background p-1.5 sm:flex-row sm:items-center">
        <div
          role="group"
          aria-label="Correspondence flow"
          className="inline-flex w-full shrink-0 items-center rounded-lg bg-muted p-0.5 sm:w-auto"
        >
          {(['inward', 'outward'] as const).map((type) => {
            const active = flowType === type;
            const Icon = type === 'inward' ? ArrowDown : ArrowUp;
            return (
              <button
                key={type}
                type="button"
                aria-pressed={active}
                aria-label={type === 'inward' ? 'Inward correspondence' : 'Outward correspondence'}
                onClick={() => onFlowTypeChange(type)}
                className={cn(
                  'inline-flex h-9 flex-1 items-center justify-center gap-1.5 rounded-md px-2.5 text-xs font-medium transition-colors sm:flex-none sm:justify-start',
                  active
                    ? 'bg-background text-foreground shadow-sm'
                    : 'text-muted-foreground hover:text-foreground',
                )}
              >
                <Icon className="h-3.5 w-3.5" aria-hidden="true" />
                {type === 'inward' ? 'Inward' : 'Outward'}
              </button>
            );
          })}
        </div>

        {hasNoOffice ? (
          <p className="flex min-w-0 flex-1 items-center gap-1.5 px-2 text-xs text-destructive" role="alert">
            <AlertCircle className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
            No office membership — contact an administrator to be assigned to an office.
          </p>
        ) : hasSingleOffice ? (
          <div className="flex h-10 min-w-0 flex-1 items-center gap-2 rounded-lg border border-border/60 bg-muted/30 px-2.5 text-xs">
            <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-primary-text" aria-hidden="true" />
            <Building2 className="h-3.5 w-3.5 shrink-0 text-muted-foreground" aria-hidden="true" />
            <span className="truncate font-medium text-foreground">{offices[0].name}</span>
            <span className="ml-auto shrink-0 text-[10px] text-muted-foreground">Auto-selected</span>
          </div>
        ) : (
          <OfficeCombobox
            offices={offices}
            value={selectedOfficeId}
            onSelect={onOfficeSelect}
            placeholder="Select registering office..."
            ariaLabel="Registering office"
            ariaInvalid={Boolean(error)}
            emptyMessage="No offices found"
            className="min-w-0 flex-1"
          />
        )}

        {referenceNumber ? (
          <span className="hidden shrink-0 items-center gap-1.5 px-2 text-[11px] text-muted-foreground md:inline-flex">
            Ref
            <span className="font-mono text-foreground/80">{referenceNumber}</span>
          </span>
        ) : null}
      </div>

      {error ? (
        <p className="flex items-center gap-1 px-1 text-xs text-destructive" role="alert">
          <AlertCircle className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
          {error}
        </p>
      ) : null}

    </div>
  );
}
