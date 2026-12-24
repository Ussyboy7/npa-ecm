/**
 * Compact form-sheet chrome for modal forms: 36px controls, 13px labels, and
 * 11px captions/errors. Shared by the acting appointment and request sheets.
 */
export const sheetFieldClass = "h-9 rounded-xl text-[13px]";

export const sheetLabelClass = "text-[13px] font-medium";

export const sheetCaptionClass = "text-[11px] leading-snug text-muted-foreground";

export const sheetErrorClass = "text-[11px] leading-snug text-destructive";

/** 36px footer pill with a 44px pointer target that adds no layout height. */
export const sheetFooterButtonClass =
  "relative h-9 after:absolute after:inset-x-0 after:-inset-y-1 after:content-['']";
