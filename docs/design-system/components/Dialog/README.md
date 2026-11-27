# Dialog

A modal window for a decision that must be made before continuing, built on Radix Dialog.

## Use
- `surface` panel, 440px wide, `space-6` padding, a 1px `line` edge, `radius-sm`, no shadow, over an `overlay` scrim.
- Title in `title-2` as a question or action; one or two sentences of `ink-muted` body saying what will happen and whether it can be undone.
- Footer right-aligned: `ghost` Cancel, then the primary action, labelled with the verb from the title ("Mark false positive", never "OK").
- Escape and the scrim close it; focus starts on the least destructive button.
- The mobile sidebar uses the same Dialog, sliding in from the left without animation.

## Consumer provides
`title`, `description`, the confirm label and handler, optional body (a form).

## Don't
Dialogs for information that could sit on the page, nested dialogs, or a red confirm button.
