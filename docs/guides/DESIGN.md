# Product UI language (Apple density)

Guidance for agents and humans working on NPA-ECM frontend. Brand colors stay NPA navy/teal/amber — “Apple” here means hierarchy, quiet chrome, and restraint. **Read this before changing any page, modal, or button.** If a change needs to break a rule below, change this file in the same PR and say why.

## Principles

1. **Identity before decoration.** A screen opens with *what this is*: reference + subject on a detail page, title + one-line purpose on a list page. No hero banners, no stat cards competing with the title.
2. **The content is the interface.** The document, the queue, the form is the page. Chrome (headers, strips, rails) is thin and quiet; it never boxes the work in a card inside a card.
3. **One primary action per view.** Everything secondary goes to `outline`/`ghost`/`quiet` or the `⋯` overflow. Two equal-weight buttons means no hierarchy.
4. **State is one line.** Status, priority, dates, owner live in a single horizontal strip under the header that scrolls instead of wrapping.
5. **Progressive disclosure.** Summary in the rail, full thread in a modal, full metadata in Information. Nothing expands in place just because it can.
6. **Quiet by default, loud on purpose.** Motion is short colour/opacity transitions; focus is unmistakable; destructive things are red and confirmed. Everything else stays neutral.
7. **Density with air.** Small type (11–15px), tight rows, and generous gaps *between* groups. Compact is not cramped: gaps do the separating, not borders.
8. **One mechanism per concern.** One type scale, one focus indicator, one confirm dialog, one set of modal widths. If you are about to write a second version of something in this file, fix the shared one instead.

## Source of truth

| Pattern | Use |
|---------|-----|
| Type scale | [`lib/app-type.ts`](../../frontend/lib/app-type.ts) (`appType`; `detailType`/`corrType` are aliases) |
| Status strip shell | [`DetailStatusStrip`](../../frontend/components/shared/DetailStatusStrip.tsx) |
| Queue/list page shell | [`QueuePageShell`](../../frontend/components/shared/QueuePageShell.tsx) |
| Admin shell | [`AdminPageShell`](../../frontend/components/shared/AdminPageShell.tsx) |
| Stats | [`StatStrip`](../../frontend/components/shared/StatStrip.tsx) — not four large icon Cards |
| List rows | [`ListRowCard`](../../frontend/components/shared/ListRowCard.tsx) |
| Status/priority badges | [`lib/status-badge.ts`](../../frontend/lib/status-badge.ts) |
| Buttons | `Button` variants + `size="compact"` (rail CTAs), `size="quiet"` (secondary rows) |
| Modals | [`DialogContent`](../../frontend/components/ui/dialog.tsx) / [`AlertDialogContent`](../../frontend/components/ui/alert-dialog.tsx) `size` + `height` + `density` |
| Confirmations | **[`ConfirmDialog`](../../frontend/components/ui/confirm-dialog.tsx)** — the only way to confirm a destructive/bulk action |

Class tokens (`appType`, badge variants) live in `lib/`. `tailwind.config.ts` must keep `./lib/**/*.{ts,tsx}` in `content`, or Tailwind never generates those utilities and every heading silently falls back a size.
| Rich text | [`RichTextEditor`](../../frontend/components/dms/RichTextEditor.tsx) — custom compose; see [`rich-text-editor.md`](../features/rich-text-editor.md) |

## Page recipes

### List / queue page

`QueuePageShell` + `appType.pageTitleList` H1 + one-line `appType.pageSubtitle`, then:

1. `StatStrip` (only if the numbers help a decision — omit on filtered sub-queues).
2. One filter bar: `rounded-xl bg-muted/30 p-2`, controls `h-8 text-xs`, search on the left, primary action far right.
3. Rows or table. Rows are `ListRowCard`; tables stay tables (admin). Row metadata inherits `appType.meta`.
4. Empty state: one sentence + one action, never an illustration plus prose plus two buttons.

### Detail page — the reference implementation

`/correspondence/[id]` is the pattern; `/dms/[id]` and `/cases/[id]` follow it.

| Band | Classes / content |
|------|-------------------|
| Header | `border-b border-border/60 bg-background px-4 md:px-6 py-3 md:py-4`; back `size="icon"` ghost; H1 `appType.pageTitle truncate`; subject `appType.subject` |
| State strip | `DetailStatusStrip` — `px-4 md:px-6 py-1.5 bg-muted/20 border-b border-border/50`, one scrolling line |
| Workspace | Document/preview panel + rail; resizable on `md+` |
| Mobile | One pill tab bar `rounded-full bg-muted/50 p-1` between the two panels — not two stacked pages |
| Rail | Sections `bg-muted/30 rounded-xl`, title `appType.panelTitle`, rows `appType.itemTitle` + `appType.meta` |
| Actions | Primary CTA + one `⋯`; the rest as `size="quiet"` rows |

### Form page (register correspondence)

One column `mx-auto w-full max-w-5xl`, step pills above a single `rounded-2xl border border-border bg-background` surface, `p-4 sm:p-5`, footer actions inside the surface (`sm:-mx-5` to bleed). No card header repeating the page title, no completion percentage, no "save draft" button.

### Admin

Same tokens, buttons and spacing as the rest of the app; keep tables and dense rows (`h-8`–`h-10`). Admin is not a licence for `text-3xl font-bold` headings or bespoke cards.

### Auth and public

`/(auth)/*` and the landing page are deliberately different (brand moment, no app chrome). They still use the same buttons, inputs and focus rules. FOIA public pages keep their public voice but use `appType` for headings.

## Modals

### Choose the primitive

| Need | Primitive |
|------|-----------|
| Confirm a destructive or bulk action | `ConfirmDialog` |
| Short form / picker | `Dialog` + `size="sm"`/`"md"` |
| Long form, compose, upload | `Dialog` + `height="scroll"`/`"fill"` |
| Full-document review | `Dialog` + `height="screen"`, `density="flush"` |
| Side context, filters on wide screens | `Sheet` |

Never `window.confirm` / `window.prompt` / `window.alert`.

### Anatomy

```
Header   DialogTitle (identity) + DialogDescription (one sentence)
Body     the work — scrolls, never the whole dialog
Footer   Cancel (outline) then the primary action
Close    built-in X (top right); do not add a second one
```

- Header is identity only: no tabs, no stats, no second description.
- Body scrolls (`height="scroll"`/`"fill"`); the footer stays reachable.
- Footer order is always Cancel → primary, right-aligned on `sm+`, stacked below.

### Widths (`size`)

`sm`=confirm/short form · `md`=default · `lg`=compose/picker · `xl`=wide picker · `2xl`=rich review · `3xl`=upload · `full`=preview. Never `className="max-w-*"` on `DialogContent` — pick the token.

### Copy

- Title: sentence case, a question for destructive actions — “Delete users?”, “Discard draft?”.
- Description: the consequence in the reader's words, one or two sentences.
- No emoji in titles (no “⚠️ Delete”), no `Are you sure?` on its own, no `<br />` chains for spacing — use `children` for structured detail.
- Confirm label names the verb: “Delete permanently”, not “OK”. Busy label says what is happening: “Deleting…”.

### Loading

Pass `loading` (and `busyLabel` to `ConfirmDialog`): both actions disable, the confirm shows a spinner. Never leave a confirm clickable while the request is in flight.

### ConfirmDialog

```tsx
<ConfirmDialog
  open={open}
  onOpenChange={setOpen}
  title="Delete users?"
  description={`Permanently delete ${count} selected user(s)? This cannot be undone.`}
  confirmLabel="Delete permanently"
  busyLabel="Deleting…"
  tone="destructive"          // red action + warning glyph
  loading={pending}
  onConfirm={handleDelete}
/>
```

| Prop | Purpose |
|------|---------|
| `title`, `description` | Required. A confirm that cannot explain its consequence is a bad confirm. |
| `children` | Structured detail under the description: a definition list, a summary card, or the single field the confirm needs (a reason, a level). Rendered raw — style it with the usual tokens. |
| `confirmLabel`, `cancelLabel`, `busyLabel` | Verb labels; `cancelLabel` defaults to “Cancel”. |
| `tone="destructive"` | Delete/revoke/deactivate: red action plus warning glyph. Archive and reversible moves keep the default tone. |
| `loading` | Both actions disable and the confirm shows a spinner. |
| `confirmDisabled` | Blocks the confirm until `children` is filled in (reason, selection). |
| `preventClose` | Keep the dialog open after confirming, so the caller closes it on success and leaves the error visible on failure. |

Tone `destructive` covers delete/revoke/deactivate; archive and reversible moves use the default tone. If a dialog needs more than one field, it is a `Dialog` with a `DialogFooter`, not a confirm.

### Modal anti-patterns

- A close button inside the header *and* the built-in X.
- Footer buttons with hand-painted colours (`className="bg-destructive …"`) instead of `variant`.
- A dialog that nests another dialog; open a Sheet or a second step instead.
- Card-inside-dialog-inside-card.
- Modal for content that belongs in the rail or the Information tab.

## Buttons

| Role | Use |
|------|-----|
| Primary | one per view; `default` variant, `size="compact"` in rails/toolbars |
| Secondary | `outline` |
| Tertiary / row action | `ghost`, `size="quiet"` for full-width rail rows |
| Destructive | `variant="destructive"` — never a red className override |
| Icon-only | `size="icon"`, always with `aria-label` and a `title` where space allows |
| Link | `variant="link"`; inline links use `text-primary-text` (not `text-primary`) |

Rules: sentence case labels; verb-first (“Create user”, “Send minute”); no icons without labels on primary actions; disabled + tooltip rather than hiding an action the user needs to understand.

## Space, type, radius, motion

| Token | Value |
|-------|-------|
| Page padding | `px-4 md:px-6`, `py-4 md:py-5` (detail header `py-3 md:py-4`) |
| Section gap | `space-y-3` (form sections) · `space-y-4` (page blocks) · `gap-2` (control rows) |
| Panel radius | `rounded-xl` (rails, strips) · `rounded-2xl` (page surfaces, dialogs) · `rounded-full` (pills) |
| Row height | `h-8` toolbar · `h-10` table · `h-9` compact button |
| Type | `appType` only; body 13px, meta 12px, caption 11px |
| Motion | `transition-colors` / opacity, ≤250ms; always `motion-reduce:transition-none` for transforms |

## Focus and contrast contract

- **One focus indicator:** `:focus-visible { outline: 2px solid hsl(var(--ring)); outline-offset: 2px }` in `globals.css`. Do **not** add `focus-visible:ring-*`, and do not add `outline-none` — Tailwind's `outline-none` paints a transparent outline and silently removes the indicator. Exception: composite menu/list items that signal focus with a background highlight.
- **Two primary tokens:** `--primary` is a fill (white text on it); `--primary-text` is ink on app surfaces. Never use `text-primary` for text or icons that must read; never add opacity to `text-primary-text` (`/70` drops below AA).
- Measured: dark `--primary-text` 6.97 bg / 6.39 card / 5.39 muted; light 12.02; dark `--primary` 4.80 with white; focus ring 3.99–4.51 on dark surfaces.

## New page / PR checklist

- [ ] H1 uses `appType.pageTitleList` (list) or `appType.pageTitle` (detail) — not `text-3xl font-bold`.
- [ ] Header → state strip → body → rail order; state is one scrolling line.
- [ ] One primary action; the rest is secondary/quiet/`⋯`.
- [ ] Reused a shell (`QueuePageShell` / `AdminPageShell`) or followed the detail recipe.
- [ ] Modals use `DialogContent` tokens and the standard anatomy; confirmations use `ConfirmDialog`.
- [ ] No new colours, shadows or focus rings outside the tokens here.
- [ ] Empty, loading and error states each say one thing and offer one action.
- [ ] Keyboard: Tab reaches every action, focus is visible, Escape closes modals.

## Adoption audit (2026-11-27)

Aligned detail routes: `/correspondence/[id]`, `/dms/[id]`, `/cases/[id]`, `/foia/[id]`. Aligned lists: 42 of 84 routes use `appType`, `QueuePageShell` or `AdminPageShell` directly (the rest are redirects, auth, or the landing page).

Pages still on pre-standard chrome — port in this order when touching them:

| Route | Issue | Size |
|-------|-------|------|
| `/audit/forms/[submissionId]` | `text-2xl font-bold` H1 at line ~829; no strip/rail pattern | 1,325 lines |
| `/help` | `text-3xl font-bold` H1 + two `text-2xl` H2s | 437 lines |
| `/foia/public` | two `text-2xl font-bold` headings; public voice but `appType` headings | 390 lines |

All destructive and bulk confirmations use `ConfirmDialog`, including the remaining admin, template, case, settings and reference-scheme actions. The case import file picker uses `Dialog` (it is not a confirmation). `correspondence/ConfirmationDialog.tsx` remains a pre-submit review at `size="2xl"`, not a confirm, and stays a `Dialog`-style alert.

Shared dialogs worth building next (only when a third call site appears, so the API is earned): a `PickerDialog` for the repeated “search + select a user/document” modals (`LinkDocumentDialog`, `LinkCaseDialog`, `DistributionSelector`), and a `PreviewDialog` for the document preview shells.
