# AppLoading

The start-up screen shown once, while Sentinel restores the session before deciding between the sign-in page and the workspace.

## Use
- `canvas` ground, the full Lockup centred, and under it a `caption` line with a 14px spinner: "Restoring your session…". Nothing else: no sidebar, no topbar, no progress bar.
- Show it only while the session restore runs (usually under a second). Never show it on navigation between pages; that's PageLoading.
- After 10 s, change the line to "Still connecting to Sentinel. Check your network or try again." and add a secondary "Try again" button.
- Mark the region `aria-busy="true"` and the line `role="status"`.

## Consumer provides
The restore promise; the screen leaves when it settles.
