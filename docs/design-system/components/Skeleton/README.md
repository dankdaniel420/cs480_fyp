# Skeleton

Grey placeholder shapes in the layout of the content that is loading, for pages whose layout is known (dashboard, tables). It is step 2 of PageLoading, which says when it appears and what stays visible around it.

## Use
- `panel` blocks the size of the real text and numbers: 12px lines for text, 40px blocks for stat values. Stat-block bars turn `panel` while loading.
- Static, no shimmer or pulse. Set `aria-busy` on the region and give it a label.
- Show it only after 300 ms, and only for the first load; refreshes keep the old data visible.
- Unknown layouts use the loading State instead.

## Consumer provides
Which layout to mimic (stat row, table rows and how many).
