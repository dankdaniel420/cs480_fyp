# SignIn

The sign-in page: a pebble panel carrying the lockup and the product line, and the form on white.

## Use
- Two halves. Left: `panel`, `space-12` padding, the Lockup at the top, the claim in `display` 40/48 light, a `footnote` at the bottom. Right: the form centred, 340px wide.
- Form: `title-1` "Sign in", Username and Password TextFields, a full-width primary button. Errors appear under the password field, never in a toast.
- Below 960px the left half disappears and the Lockup moves above the form.
- The theme menu sits top-right, as on every page.

## Consumer provides
`onSubmit`, error text, pending state.
