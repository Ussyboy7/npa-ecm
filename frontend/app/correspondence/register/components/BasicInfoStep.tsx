"use client";

import { memo, useEffect, useState } from 'react';
import Link from 'next/link';
import { ArrowRight, Clock, HelpCircle } from 'lucide-react';
import { Label } from '@/components/ui/label';
import { Input } from '@/components/ui/input';
import { Button } from '@/components/ui/button';
import { Checkbox } from '@/components/ui/checkbox';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select';
import { Badge } from '@/components/ui/badge';
import { cn } from '@/lib/utils';
import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from '@/components/ui/popover';
import { FormData, FlowType } from '../register-utils';
import { PRIORITY_OPTIONS, DOCUMENT_TYPE_OPTIONS } from '../register-constants';
import { fetchSLATargets, DEFAULT_SLA_TARGETS, type SLATargets } from '@/lib/sla-client';

const DOCUMENT_TYPE_HELP: Record<string, string> = {
  letter: 'Formal correspondence to or from external parties. Typically on letterhead with reference numbers.',
  request: 'Request for action, approval, or decision. Often tracked as a case for follow-up.',
  complaint: 'Grievance or complaint requiring formal handling. Usually linked to a case file.',
  inquiry: 'Question or request for information. May or may not require a case.',
  report: 'Status update, investigation, or compliance report. Submitted for record.',
  directive: 'Instruction or policy from higher authority. Used for formal communication of decisions.',
};

interface BasicInfoStepProps {
  formData: FormData;
  referenceClassifications: Array<{ code: string; label: string }>;
  referenceWarning?: string | null;
  flowType: FlowType;
  errors: Record<string, string>;
  onFormDataChange: (updates: Partial<FormData>) => void;
  onErrorClear: (field: string) => void;
  onNext: () => void;
}

export const BasicInfoStep = memo(function BasicInfoStep({
  formData,
  referenceClassifications,
  referenceWarning,
  flowType,
  errors,
  onFormDataChange,
  onErrorClear,
  onNext,
}: BasicInfoStepProps) {
  const [slaTargets, setSlaTargets] = useState<SLATargets | null>(null);

  useEffect(() => {
    // Fetch SLA targets on mount
    fetchSLATargets()
      .then(setSlaTargets)
      .catch(() => {
        // Use defaults if fetch fails
        setSlaTargets(DEFAULT_SLA_TARGETS);
      });
  }, []);

  const usingIncomingReference =
    flowType === 'inward' && formData.senderReference.trim().length > 0;

  const getSLADays = (priority: string): number | null => {
    if (!slaTargets) return null;
    switch (priority) {
      case 'urgent': return slaTargets.urgent;
      case 'high': return slaTargets.high;
      case 'medium': return slaTargets.medium;
      case 'low': return slaTargets.low;
      default: return null;
    }
  };

  return (
    <div className="space-y-4">
      <div className="grid gap-x-4 gap-y-4 sm:grid-cols-2">
        <div className="space-y-1.5 sm:col-span-2">
          <Label htmlFor="subject">
            Subject <span className="text-destructive">*</span>
          </Label>
          <Input
            id="subject"
            placeholder="e.g. Request for ICT infrastructure upgrade"
            value={formData.subject}
            onChange={(e) => {
              onFormDataChange({ subject: e.target.value });
              if (errors.subject) onErrorClear('subject');
            }}
            className={errors.subject ? 'border-destructive' : ''}
            aria-invalid={!!errors.subject}
            aria-describedby={errors.subject ? 'subject-error' : undefined}
          />
          {errors.subject && (
            <p id="subject-error" className="text-xs text-destructive" role="alert">
              {errors.subject}
            </p>
          )}
        </div>

        <div className="space-y-1.5">
          <div className="flex items-center gap-1.5">
            <Label htmlFor="priority">Priority</Label>
            <Popover>
              <PopoverTrigger asChild>
                <Button
                  type="button"
                  variant="ghost"
                  size="icon"
                  className="h-5 w-5 text-muted-foreground hover:text-foreground"
                  aria-label="Priority help"
                >
                  <HelpCircle className="h-3.5 w-3.5" />
                </Button>
              </PopoverTrigger>
              <PopoverContent className="w-72 text-sm" align="start" side="bottom">
                <h4 className="font-medium text-foreground mb-2">Priority & SLA</h4>
                <p className="text-xs text-muted-foreground mb-3">
                  Response time target for this correspondence. Higher priority means faster SLA.
                </p>
                <ul className="space-y-1.5 text-xs text-muted-foreground">
                  {PRIORITY_OPTIONS.map((opt) => {
                    const hours = getSLADays(opt.value);
                    const dotClass =
                      opt.color === 'destructive'
                        ? 'bg-destructive'
                        : opt.color === 'default'
                          ? 'bg-primary'
                          : opt.color === 'secondary'
                            ? 'bg-yellow-500'
                            : 'bg-muted-foreground';
                    return (
                      <li key={opt.value} className="flex items-center gap-2">
                        <span className={`h-2 w-2 shrink-0 rounded-full ${dotClass}`} aria-hidden />
                        <span>
                          <strong className="text-foreground">{opt.label}</strong>
                          {hours !== null ? `: ${hours} hour${hours !== 1 ? 's' : ''} to respond` : ''}
                        </span>
                      </li>
                    );
                  })}
                </ul>
              </PopoverContent>
            </Popover>
          </div>
          <Select
            value={formData.priority}
            onValueChange={(value) => onFormDataChange({ priority: value as FormData['priority'] })}
          >
            <SelectTrigger>
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {PRIORITY_OPTIONS.map((option) => {
                const slaDays = getSLADays(option.value);
                return (
                  <SelectItem key={option.value} value={option.value}>
                    <div className="flex items-center gap-2 w-full">
                      <Badge
                        variant={option.color as 'default' | 'secondary' | 'destructive' | 'outline'}
                        className="h-2 w-2 p-0 rounded-full flex-shrink-0"
                      />
                      <span className="flex-1">{option.label}</span>
                      {slaDays !== null && (
                        <div className="flex items-center gap-1 text-xs text-muted-foreground">
                          <Clock className="h-3 w-3" />
                          <span>{slaDays} hour{slaDays !== 1 ? 's' : ''}</span>
                        </div>
                      )}
                    </div>
                  </SelectItem>
                );
              })}
            </SelectContent>
          </Select>
        </div>

        <div className="space-y-1.5">
          <div className="flex items-center gap-1.5">
            <Label htmlFor="documentType">Document Type</Label>
            <Popover>
              <PopoverTrigger asChild>
                <Button
                  type="button"
                  variant="ghost"
                  size="icon"
                  className="h-5 w-5 text-muted-foreground hover:text-foreground"
                  aria-label="Document type help"
                >
                  <HelpCircle className="h-3.5 w-3.5" />
                </Button>
              </PopoverTrigger>
              <PopoverContent className="w-80 text-sm" align="start" side="bottom">
                <h4 className="font-medium text-foreground mb-2">Document Types</h4>
                <p className="text-xs text-muted-foreground mb-3">
                  Classify the correspondence to route and track it correctly. Requests and complaints are often tracked as cases.
                </p>
                <ul className="space-y-2 text-xs text-muted-foreground">
                  {DOCUMENT_TYPE_OPTIONS.map((type) => (
                    <li key={type}>
                      <strong className="text-foreground">{type.charAt(0).toUpperCase() + type.slice(1)}:</strong>{' '}
                      {DOCUMENT_TYPE_HELP[type] ?? type}
                    </li>
                  ))}
                </ul>
                <Link
                  href="/cases"
                  className="mt-3 inline-flex items-center text-xs font-medium text-primary-text hover:underline"
                >
                  View Cases →
                </Link>
              </PopoverContent>
            </Popover>
          </div>
          <Select
            value={formData.documentType}
            onValueChange={(value) => onFormDataChange({ documentType: value })}
          >
            <SelectTrigger>
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {DOCUMENT_TYPE_OPTIONS.map((type) => (
                <SelectItem key={type} value={type}>
                  {type.charAt(0).toUpperCase() + type.slice(1)}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>

        {flowType === 'inward' ? (
          <>
            <div
              className={cn(
                'space-y-1.5',
                referenceClassifications.length > 0 && !usingIncomingReference
                  ? ''
                  : 'sm:col-span-2',
              )}
            >
              <Label htmlFor="senderReference">Reference on the document</Label>
              <Input
                id="senderReference"
                maxLength={100}
                placeholder="As printed, e.g. FME/HQ/AD/014"
                value={formData.senderReference}
                onChange={(e) => onFormDataChange({ senderReference: e.target.value })}
              />
              <p className="text-[11px] text-muted-foreground">
                {usingIncomingReference
                  ? 'Used as this record’s reference.'
                  : 'Optional. Left blank, this office allocates its next reference.'}
              </p>
            </div>

            {referenceClassifications.length > 0 && !usingIncomingReference ? (
              <div className="space-y-1.5">
                <Label htmlFor="referenceClassification">Reference classification</Label>
                <Select
                  value={formData.referenceClassificationCode || ""}
                  onValueChange={(value) =>
                    onFormDataChange({ referenceClassificationCode: value })
                  }
                >
                  <SelectTrigger id="referenceClassification">
                    <SelectValue placeholder="Select classification" />
                  </SelectTrigger>
                  <SelectContent>
                    {referenceClassifications.map((item) => (
                      <SelectItem key={item.code} value={item.code}>
                        {item.code} — {item.label}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
            ) : null}

            <div className="space-y-1.5">
              <Label htmlFor="letterDate">Date of Letter</Label>
              <Input
                id="letterDate"
                type="date"
                value={formData.letterDate}
                onChange={(e) => onFormDataChange({ letterDate: e.target.value })}
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="receivedDate">
                Date Received <span className="text-destructive">*</span>
              </Label>
              <Input
                id="receivedDate"
                type="date"
                value={formData.receivedDate}
                onChange={(e) => {
                  onFormDataChange({ receivedDate: e.target.value });
                  if (errors.receivedDate) onErrorClear('receivedDate');
                }}
                className={errors.receivedDate ? 'border-destructive' : ''}
                aria-invalid={!!errors.receivedDate}
                aria-describedby={errors.receivedDate ? 'receivedDate-error' : undefined}
              />
              {errors.receivedDate && (
                <p id="receivedDate-error" className="text-xs text-destructive" role="alert">
                  {errors.receivedDate}
                </p>
              )}
            </div>
          </>
        ) : (
          <>
            <div className="space-y-1.5">
              <Label htmlFor="letterDate">
                Date of Letter <span className="text-destructive">*</span>
              </Label>
              <Input
                id="letterDate"
                type="date"
                value={formData.letterDate}
                onChange={(e) => {
                  onFormDataChange({ letterDate: e.target.value });
                  if (errors.letterDate) onErrorClear('letterDate');
                }}
                className={errors.letterDate ? 'border-destructive' : ''}
                aria-invalid={!!errors.letterDate}
                aria-describedby={errors.letterDate ? 'letterDate-error' : undefined}
              />
              {errors.letterDate && (
                <p id="letterDate-error" className="text-xs text-destructive" role="alert">
                  {errors.letterDate}
                </p>
              )}
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="dispatchDate">
                Date of Dispatch <span className="text-destructive">*</span>
              </Label>
              <Input
                id="dispatchDate"
                type="date"
                value={formData.dispatchDate}
                onChange={(e) => {
                  onFormDataChange({ dispatchDate: e.target.value });
                  if (errors.dispatchDate) onErrorClear('dispatchDate');
                }}
                className={errors.dispatchDate ? 'border-destructive' : ''}
                aria-invalid={!!errors.dispatchDate}
                aria-describedby={errors.dispatchDate ? 'dispatchDate-error' : undefined}
              />
              {errors.dispatchDate && (
                <p id="dispatchDate-error" className="text-xs text-destructive" role="alert">
                  {errors.dispatchDate}
                </p>
              )}
            </div>
          </>
        )}

        <div className="sm:col-span-2">
          <label
            htmlFor="hasPhysicalCopy"
            className="flex cursor-pointer items-start gap-2.5 rounded-xl border border-border/60 px-3 py-2.5 transition-colors hover:bg-muted/30"
          >
            <Checkbox
              id="hasPhysicalCopy"
              checked={formData.hasPhysicalCopy}
              onCheckedChange={(checked) => onFormDataChange({ hasPhysicalCopy: checked === true })}
              className="mt-0.5"
            />
            <span className="space-y-0.5">
              <span className="block text-sm font-medium text-foreground">Paper original exists</span>
              <span className="block text-[11px] text-muted-foreground">
                The paper copy stays with the registering office.
              </span>
            </span>
          </label>
        </div>
      </div>

      {referenceWarning && (
        <p className="text-xs text-destructive" role="alert">
          {referenceWarning}
        </p>
      )}

      <div className="-mx-4 -mb-4 mt-4 flex justify-end border-t border-border/60 px-4 py-2.5 sm:-mx-5 sm:-mb-5 sm:px-5">
        <Button type="button" size="compact" onClick={onNext}>
          Continue
          <ArrowRight className="h-4 w-4 ml-2" />
        </Button>
      </div>
    </div>
  );
});

