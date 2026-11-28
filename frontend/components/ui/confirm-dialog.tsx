"use client";

import type { ReactNode } from "react";
import { AlertTriangle, Loader2 } from "lucide-react";

import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";

export type ConfirmDialogTone = "default" | "destructive";

export interface ConfirmDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  /** Sentence-case question or statement — no emoji, no "⚠️". */
  title: string;
  /** Consequence in the reader's words. Required: a confirm must explain itself. */
  description: ReactNode;
  /** Structured detail rendered under the description — inputs, lists, definitions. */
  children?: ReactNode;
  confirmLabel?: string;
  cancelLabel?: string;
  /** `destructive` paints the confirm action and shows the warning glyph. */
  tone?: ConfirmDialogTone;
  /** Disables both actions and swaps the confirm label for a spinner. */
  loading?: boolean;
  /** Label while `loading`, e.g. "Deleting…". */
  busyLabel?: string;
  /** Blocks the confirm until required detail in `children` is filled in. */
  confirmDisabled?: boolean;
  /**
   * Keep the dialog open after confirming. Use when the caller closes it on
   * success and leaves it open on failure so the error stays visible.
   */
  preventClose?: boolean;
  onConfirm: () => void;
}

/**
 * The one confirm dialog: destructive question, consequence, cancel first.
 * Built on AlertDialog so focus is trapped and Escape cancels.
 */
export function ConfirmDialog({
  open,
  onOpenChange,
  title,
  description,
  children,
  confirmLabel = "Confirm",
  cancelLabel = "Cancel",
  tone = "default",
  loading = false,
  busyLabel,
  confirmDisabled = false,
  preventClose = false,
  onConfirm,
}: ConfirmDialogProps) {
  const destructive = tone === "destructive";

  return (
    <AlertDialog open={open} onOpenChange={onOpenChange}>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle className="flex items-center gap-2">
            {destructive ? (
              <AlertTriangle
                className="h-4 w-4 shrink-0 text-destructive"
                aria-hidden="true"
              />
            ) : null}
            {title}
          </AlertDialogTitle>
          <AlertDialogDescription>{description}</AlertDialogDescription>
        </AlertDialogHeader>

        {children ? <div className="text-[13px] text-foreground">{children}</div> : null}

        <AlertDialogFooter>
          <AlertDialogCancel disabled={loading}>{cancelLabel}</AlertDialogCancel>
          <AlertDialogAction
            variant={destructive ? "destructive" : "default"}
            disabled={loading || confirmDisabled}
            onClick={(event) => {
              if (preventClose) event.preventDefault();
              onConfirm();
            }}
          >
            {loading ? (
              <>
                <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                {busyLabel ?? confirmLabel}
              </>
            ) : (
              confirmLabel
            )}
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}
