# NotificationPanel

The bell's popover: recent events for the signed-in operator, newest first.

## Use
- 360px `surface` popover with a `rule` edge, no shadow. Header: "Notifications" in 600 and a "Mark all read" text button.
- Each row: the event in one line, then `caption` metadata (why you got it · relative time). Unread rows: an 8px `ink` square and 600 text; read rows: `ink-muted`, no square. Rows separated by `rule`; hover `panel`; click opens the incident.
- Show at most 10; the rest live in a full page. Empty: "You're up to date." in `ink-muted`.

## Consumer provides
Notifications (`{id, title, meta, unread, href}`), `onMarkAllRead`.
