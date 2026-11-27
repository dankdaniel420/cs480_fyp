# PageLoading

What every page shows between navigation and its data arriving: the real frame first, then placeholders, never a blank screen.

## Use
1. **Instantly (0 ms):** the shell (Sidebar, Topbar, breadcrumb) and the PageHeader with the page's real section and title, both known from the route registry. Directly under the PageHeader (or as its meta line), a `caption` line with a 14px spinner names what's loading: "Loading incidents…". Mark the main region `aria-busy="true"`; the line is a `role="status"` live region.
2. **After 300 ms:** if data still hasn't arrived, the content area shows Skeleton shapes in the page's real layout: StatBlock row, filter bar, table rows under the real column headers. Before 300 ms, show nothing below the header, so fast loads don't flash.
3. **After 10 s:** keep the skeleton and change the line to say who is slow: "Still loading incidents. The judge service is slow to respond."
4. **Data arrives:** replace the skeleton in one step, without fading. Clear `aria-busy`. The meta line becomes the page's normal freshness line ("Updated 2 min ago").
5. **Failure:** an ErrorState replaces the skeleton, naming the service, with Try again. The header stays.

## Refreshes and polling
Never re-skeleton a page that has data. Keep the data visible and change the meta line to "Updating… · last updated 15:24" with the spinner; if the refresh fails, keep the data and show the ErrorState above it.

## Route code loading
Lazy-loaded pages use the same steps: the shell and header render from the route registry while the chunk loads, so code and data loading look identical.

## Consumer provides
The route's section and title, what's loading (for the line), which skeleton layout to show, and the slow service's name.

## Don't
Full-screen spinners after sign-in, progress bars for unknown durations, shimmer or pulse animation, or a blank content area for more than 300 ms.
