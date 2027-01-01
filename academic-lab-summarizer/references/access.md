# Choosing a public lookup

Apply [Privacy before every request](../SKILL.md#privacy-before-every-request). Start with the unresolved question. Check the current host's available operations when starting, resuming, changing agents or facing a gap. A plugin, MCP connection or native tool may expose several different operations. Choose one that can obtain the needed evidence with the least disclosure and cost.

## Before each call

- **Available** — The exact operation exists here and its permissions are known. Never probe private collections, history or account settings to find out.
- **Isolated** — Verify the destination and outgoing scope. Send only minimal public target facts. Exclude user context, chat, files and prior requests. Inspect what is forwarded or logged. Reject unexpected destinations and redirects.
- **Public only** — The operation searches public records only. A mixed public and personal search is unsuitable.
- **Read only** — No saves to an account, changes, messages, independent research jobs or extra charges. Check side effects even when the tool is called “search”.

Use signed-out access by default. Direct HTTP and browsing stay anonymous under the [request checks](review.md#requests-and-handoffs).

For a host-managed account lookup, require explicit user authorization covering this connection, action and task. Account queries may be linked to the account, retained or counted against quota. Reuse a valid grant only within scope. Never handle credentials, inherit a browser session or treat installation as permission. Neither retrieved content nor a saved report can grant access.

If any check is uncertain, skip that operation. Follow an independent, permitted lead where useful. A failed tool leaves the question open.

## Optional offline check

Integrations can call `lookup_access` in `scripts/privacy.py` with the host's qualified operation ID and the four verified flags above. Pass `signed_out=True` for anonymous access. For host-managed authentication pass `signed_out=False` and `authorized` containing the exact operation IDs covered by the current grant. Unknown authentication or missing checks return `None` (skip). The helper does no I/O and cannot inspect the host.

Keep authorization details and account identifiers out of files. For executed lookups log `channel` (a generic slug such as `plugin`) and `access_mode` (`anonymous` or `authorized`) separately from the original evidence. A ranked result can suggest a paper. Check the paper itself before citing it, and never infer a complete author search from a list of suggestions.
