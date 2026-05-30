# Chat V3 Migration — Bug Audit

**Branch:** `feature/MIP-256-full-chat-process-refactoring` (vs `main`, 269 files, +26k/−9k)
**Date:** 2026-05-30
**Method:** 11 parallel dimension reviewers (Flask `/v3` WS, Django unified models/migrations/REST/writer, FE channelService/IDB/adapter/hooks/components) → 3-skeptic adversarial verification per finding → cross-flow gaps critic → synthesis. Plus hand-verification of the highest-stakes items.

**Result:** ~28 confirmed issues. **0 release-blockers for a pre-prod app, but 1 auth bug + 2 data-correctness bugs you'll want fixed before any real users.** Counts below are after deduping by root cause and dropping verified false positives. `✓ hand-verified` = I read the code and confirmed it myself; `finder` = surfaced + verifier-confirmed but I didn't personally re-read; `⚠ unconfirmed` = cited code not found at the stated location.

---

## Critical / High

### 1. `/v3` connect trusts client-supplied `userId` / `teamId` — cross-user data leak (IDOR)  ✓ hand-verified
**Location:** [backend/socketio_events_v3/connect_handlers.py:49-70](backend/socketio_events_v3/connect_handlers.py#L49-L70)
**Layer:** authz (WS)
The connect handler does `user_id = request.args.get("userId")` then `join_room(room_for_user(user_id))` with **no check that the access token belongs to that user**. All user-scoped pushes — `read.advanced`, `pin.added/removed`, `flag.added/removed`, `channel.created`, `channel.member_removed` — go to `user:{user_id}`. Any authenticated client can connect with `?userId=<victim>` and silently receive another user's cross-tab events. Same flaw for `teamId` → `team:{team_id}` (presence leak across teams). The docstring claims "rooms are joined based on Django membership" — true for *channel* rooms (joined from the caller's own token), **false** for the user/team rooms.
**Fix:** Derive identity from the validated token server-side; ignore client `userId`/`teamId` for room joins, or reject when token-subject ≠ claimed id.
*(Verifier panel rated this High; I'd call it the #1 issue mechanically since it's an auth bypass. For an unreleased app the business risk is lower, hence not a hard blocker.)*

### 2. Reconnect resync is structurally broken — missed messages never applied  ✓ hand-verified
**Location:** [backend/socketio_events_v3/connect_handlers.py:145-151](backend/socketio_events_v3/connect_handlers.py#L145-L151) + [frontend/weikiy/src/services/channel/channelService.ts:1818-1828](frontend/weikiy/src/services/channel/channelService.ts#L1818-L1828)
**Layer:** contract-mismatch (BE↔FE)
On reconnect with `?since=`, the connect handler emits `resync.batch` **per channel** as `{channel_id, envelope}`. But `applyResyncBatch` (line 1821) does `for (const entry of batch.channels)` — expecting the **batched** `{channels:[...]}` shape. For the per-channel push `batch.channels` is `undefined` → throws `TypeError: undefined is not iterable` → swallowed by the `void` in [socketRouter.ts:93-100](frontend/weikiy/src/services/channel/socketRouter.ts#L93-L100). Net: the connect-time auto-replay applies **zero** missed messages; the gap is silently never filled. (The explicit `resync` *event* ack at [resync_handlers.py:192-195](backend/socketio_events_v3/resync_handlers.py#L192-L195) uses the correct `{channels:[...]}` shape — only the connect-time push is broken. Note: the current FE bootstrap doesn't send `?since` on connect, so this path is **latent today** but breaks the moment connect-replay is used as documented.) ✓ hand-verified the loop at channelService.ts:1821.
**Fix:** Make the two agree — emit `{channels:[...]}` from connect, or normalize at the top of `applyResyncBatch` (`if (!batch.channels && batch.channel_id) batch = {channels:[batch]}`). Add a regression test: reconnect with one missed message ends up in the store.

### 3. Lost/slow ack re-sends the same message → duplicate server message  finder (+ design-acknowledged in code)
**Location:** [frontend/weikiy/src/services/channel/channelService.ts](frontend/weikiy/src/services/channel/channelService.ts) (`send` / `flushPendingQueue`)
**Layer:** race-condition
`PendingMessage` is keyed by `correlationId`, and the code's own comment states *"the server does NOT de-dup by correlation_id."* If the socket drops after the server persisted+broadcast but before the ack arrives, `flushPendingQueue` on reconnect re-emits `message.send` with the same content → the server allocates a new `seq` and creates a **second Message row**. The message is duplicated for everyone.
**Fix:** Make `message.send` idempotent server-side on `correlation_id` (short-lived `(channel, correlation_id)` guard / upsert), or have the client treat a received `message.created` with matching `correlation_id` as authoritative success and not re-emit. Reconcile flush against the already-broadcast set.

### 4. `message.send` 500s when the body mentions a deleted user  finder
**Location:** [backend_django/origin/views/chat/message_views.py:175-184](backend_django/origin/views/chat/message_views.py#L175-L184)
**Layer:** logic
Mentions are persisted with `bulk_create(..., ignore_conflicts=True)`. `ignore_conflicts` suppresses UNIQUE violations but **not FK violations**. A body that @-mentions a non-existent `user_id` (deleted account, stale client cache) raises `IntegrityError`, aborting the atomic block → the whole send fails with a 500 and the message rolls back. One stale mention id makes a channel unsendable until cleared.
**Fix:** Intersect mentioned ids with real in-channel users (`ChannelMember`) before `bulk_create`; drop non-members rather than failing.

### 5. PM channels created by signal without `legacy_chat_id` → legacy-id resolution breaks  ✓ hand-verified
**Location:** [backend_django/origin/signals/pm_channel_signals.py:42-50](backend_django/origin/signals/pm_channel_signals.py#L42-L50)
**Layer:** signal / id-bridge
The signal creates PM channels keyed on `project=` but **deliberately omits** `legacy_chat_id` (`# NOTE: legacy_chat_id intentionally omitted here.`). But `unified_writer._resolve_channel` ([unified_writer.py:113](backend_django/origin/services/unified_writer.py#L113)) and the FE `resolveV3ChannelId` both resolve PM by `legacy_chat_id == project_id`. So for any PM channel created by the live signal (not the backfill, which *does* set it), legacy entry points still carrying `project_id` (activity / flagged / search via `/api/v2`) resolve to `null` and can't open the channel. *(The dual-write angle is moot while `UNIFIED_MESSAGING_DUAL_WRITE` is off; the FE legacy-id resolution is the live impact.)*
**Fix:** Set `legacy_chat_id=project.project_id` in the signal defaults (mirror the backfill); backfill any PM channels already created without it.

### 6. Combined unread badge: `||` chain instead of sum (operator-precedence bug)  ✓ hand-verified
**Location:** [frontend/weikiy/src/hooks/chats/useChatManagement.ts:505-508](frontend/weikiy/src/hooks/chats/useChatManagement.ts#L505-L508)
**Layer:** logic
The combined chat+activity badge intends to sum the DM(1)/GM(2)/PM(3) unread counts, but `+` binds tighter than `||`, so `(unReadChatCounts[1] || 0 + unReadChatCounts[2] || 0 + unReadChatCounts[3] || 0)` parses as `unReadChatCounts[1] || (0+unReadChatCounts[2]) || (0+unReadChatCounts[3]) || 0` — an **OR-chain that returns the first truthy term, never the sum**. DM=2, GM=5, PM=1 shows `2 + activity` instead of `8 + activity`; if DM=0 it falls through to GM, etc. The badge is essentially never the real total.
**Fix:** Parenthesize each term: `((unReadChatCounts[1]||0) + (unReadChatCounts[2]||0) + (unReadChatCounts[3]||0)) + unReadActivityMessageCounts`.
*(I initially mis-cleared this because I grepped for the word "unread" and the variable is `unReadChatCounts`. The finder was right; confirmed at line 506.)*

---

## Medium

7. **Reaction broadcast room from client-asserted `channel_id`/`channel_kind`** — [reaction_handlers.py:36-78](backend/socketio_events_v3/reaction_handlers.py#L36-L78). Django authorizes the reaction, but the Flask broadcast room is built from the client payload, never validated against the message's real channel → a client can inject a `reaction.added` into another channel's room (phantom reaction) or misroute a legit one. *Fix: derive channel from the message server-side.* (authz)

8. **Task-comment seq allocation: no lock on empty channel + missing retry** — [unified_writer.py:657-685](backend_django/origin/services/unified_writer.py#L657-L685). `select_for_update().filter(channel=...)` locks nothing when the channel has no rows yet; the docstring promises "wrap in retry once" but **there is no retry**. Concurrent first-replies collide on `(channel, seq)` and the mirror silently drops. *Fix: lock the `Channel` row (as [message_views.py:117-125](backend_django/origin/views/chat/message_views.py#L117-L125) correctly does), or add the retry.* (race) — *note: only active under dual-write, off by default.*

9. **Reaction removal never delivered via REST delta sync** — [message_views.py:245-262](backend_django/origin/views/chat/message_views.py#L245-L262). The delta augments messages whose reactions changed via `MessageReaction.ts_updated_at > since`, but a **removal deletes the row**, so an offline client never catches up the removal — stale chip until full reload. *Fix: bump `Message.ts_updated_at` on reaction add/remove.* (logic)

10. **IDB upgrade has no `blocked`/`blocking` handler** — [db/config/schema.ts:258-308](frontend/weikiy/src/db/config/schema.ts#L258-L308). The v10 upgrade (drops legacy chat stores) hangs forever if another tab holds the old connection; every IDB read/write in the new tab stalls with no error/timeout. *Fix: pass `blocked()`/`blocking()` to `openDB`; close the DB in the old tab.* (data-loss/hang)

11. **Duplicate-pair DMs: only the first `dm_id` is bridged** — [backfill_v3_channels.py:153-180](backend_django/origin/management/commands/backfill_v3_channels.py#L153-L180). If two legacy `DMMaster` rows share a user pair, the second `dm_id` never gets `legacy_chat_id`, so FE legacy-id resolution for it returns null. *Fix: alias both legacy ids to the one channel.* (backfill)

12. **`lastReadMessageId` hardcoded `""` → unread always lit / "show only unread" is a no-op** — [ChatList.tsx](frontend/weikiy/src/features/chat/components/sidebar/ChatList.tsx). The v3 `ReadCursor` (`cursorsByChannel`) isn't wired into the sidebar, so every non-empty channel reads as unread and the unread filter shows everything. *Fix: source `lastReadMessageId` from the v3 cursor; compare by `seq`.* (logic) — **this is the real unread bug behind #6.**

13. **`useHistoryTracker` splits a v3 UUID as legacy `"chatId-messageId"`** — [useHistoryTracker.ts](frontend/weikiy/src/hooks/common/useHistoryTracker.ts). A UUID has multiple `-`, so `split("-")` + `parseInt` yields garbage → back/forward to a specific message misfires. *Fix: detect `isV3Uuid` and treat as a single id.* (id-collision)

14. **ChatSearch resolves GM by title-only and no-ops on snapshot miss** — [ChatSearch.tsx](frontend/weikiy/src/features/chat/components/sidebar/ChatSearch.tsx). GM results match `ch.title === result.name` (two same-named GMs → wrong channel), and a click on a not-yet-synced channel silently does nothing. *Fix: resolve by `legacyChatId`; fetch on miss.* (id-collision)

15. **Adapter drops separately-uploaded attachments** — [v3ToLegacy.ts](frontend/weikiy/src/features/chat/adapters/v3ToLegacy.ts). `message.attachments[]` (from `POST /messages/{id}/attachments/`) isn't mapped into the legacy bubble shape → messages render text-only, files silently missing. *Fix: map `attachments[]` → legacy attachment fields.* (adapter)

16. **Flagged-messages sidebar silently omits flags whose message isn't in the snapshot** — [v3ToLegacy.ts](frontend/weikiy/src/features/chat/adapters/v3ToLegacy.ts). Flags on unopened/evicted channels find no message and are skipped, no loading state. *Fix: fetch missing messages by id, or show a placeholder.* (adapter)

17. **Thread replies pollute chat-list `latestMessage` / inflate unread** — [channelService.ts](frontend/weikiy/src/services/channel/channelService.ts). FE doesn't consistently exclude `isThreadReply` when patching `latestMessage`/unread from live `message.created`, diverging from the server's top-level-only rule until the next refresh. *Fix: filter `isThreadReply` on the FE.* (logic)

18. **DM can split into a new channel after a member-remove** — [channel_views.py](backend_django/origin/views/chat/channel_views.py). If a later DM-create doesn't find an *active* channel for the pair, a new UUID can be created → history splits. *Fix: resolve via `ChannelDirectPair` regardless of `is_deleted` and reactivate.* (logic — depends on exact create path; worth confirming)

---

## Low (13)

19. Reaction `reaction.removed` broadcasts client-asserted `userId` (connect query arg), not the token user → chip desync. [reaction_handlers.py:119-131](backend/socketio_events_v3/reaction_handlers.py#L119-L131)
20. `ChannelListView.unreadCount` is a seq-difference upper-bound; over-counts on channels with thread replies or deletions. [channel_views.py](backend_django/origin/views/chat/channel_views.py)
21. `thread_root on_delete=CASCADE`: an out-of-band **hard** delete of a thread root wipes the whole thread + its flags/mentions/reactions/cursors. App deletes are soft, so latent — but document for any purge/GDPR tooling. [migrations/0124](backend_django/origin/migrations/0124_message_thread_root_cascade.py)
22. `ChannelListView` builds an unbounded per-channel OR for latest-message → perf cliff on users with many channels (hot boot path). *Fix: window function / lateral join.* [channel_views.py](backend_django/origin/views/chat/channel_views.py)
23. Optimistic send: `ack(ok)` clears the pending bubble but relies on the broadcast to render the real row; if ack precedes broadcast the message briefly flickers out. *Fix: upsert on ack, dedup by id.* [channelService.ts](frontend/weikiy/src/services/channel/channelService.ts)
24. Connect emits `resync.error` but the FE registers no listener → a per-channel resync failure leaves that channel silently stale. [connect_handlers.py:158-162](backend/socketio_events_v3/connect_handlers.py#L158-L162)
25. `MessagesPaneV3` auto-marks the latest message read on arrival even when the pane isn't visible/scrolled to it. *Fix: gate on visibility + scrolled-to-bottom.* [MessagesPaneV3.tsx](frontend/weikiy/src/features/channel/components/MessagesPaneV3.tsx)
26. Sidebar sort `new Date(tsLastMessage)` → `NaN` comparator for channels with no messages → unstable order. *Fix: coalesce to 0.* [ChatList.tsx](frontend/weikiy/src/features/chat/components/sidebar/ChatList.tsx)
27. PM signal hardcodes `is_deleted=False` → latent channel resurrection if `ProjectMaster` ever gets soft-delete. [pm_channel_signals.py](backend_django/origin/signals/pm_channel_signals.py)
28. Adapter hardcodes `latestMessage.chatId: 0` (latent — no current consumer). [v3ToLegacy.ts](frontend/weikiy/src/features/chat/adapters/v3ToLegacy.ts)
29. Reconnect double-resync: BE connect auto-replay + FE `triggerResync()` (one is likely inert since bootstrap doesn't send `?since`; idempotent but wasteful / confusing). [useChannelServiceBootstrap.ts:110-138](frontend/weikiy/src/services/channel/useChannelServiceBootstrap.ts#L110-L138)
30. Thread-reply parent refetch broadcasts the full parent via `message.updated`, which can overwrite a concurrent local optimistic edit with the stale server copy. *Fix: broadcast only the reply-count delta.* [message_handlers.py:106-124](backend/socketio_events_v3/message_handlers.py#L106-L124)
31. *(transparency)* One finder self-retracted **5 fabricated findings** against `useChannel.ts` (hallucinated code). Excluded — noted so the count is honest.

---

## False positives (reviewed & cleared)

- **Flag `uniq_pin` constraint collision** — *not a bug.* [unified_models.py:503](backend_django/origin/models/chat/unified_models.py#L503) `Flag` uses `name="uniq_flag"`; [Pin:478](backend_django/origin/models/chat/unified_models.py#L478) uses `uniq_pin`. No collision.
- **`seq` allocation race in the live send path** — *not a bug.* [message_views.py:117-125](backend_django/origin/views/chat/message_views.py#L117-L125) correctly `select_for_update()`s the channel row before `Max(seq)+1`. (The *dual-write* task-comment path #8 is the one missing the lock.)
- **WS broadcast room key mismatch** — *not a bug.* [MessageSerializer](backend_django/origin/serializers/chat/unified_serializers.py#L133-L198) emits `channelId`/`channelKind` (camelCase), which the Flask broadcast reads correctly.
- 14 other lower-value candidates rejected by the verifier panel.

---

## Coverage notes

- **Deeply covered:** Flask `/v3` handlers, Django unified models + migrations + REST views + writer + serializers, FE channelService / socketRouter / IDB schema / v3ToLegacy adapter / channel hooks.
- **Lighter coverage:** the legacy chat UI components that still render via the adapter (only spot-checked); the `check_unified_drift` command; attachment upload end-to-end.
- **Highest residual risk:** (1) the connect-handler identity trust (#1) — verify there's no token↔userId check I missed in a connect middleware; (2) the unread/read-cursor wiring (#6/#12) spans several files and deserves one focused pass; (3) #18 (DM re-create) depends on the exact create path and should be confirmed against `channel_views.py`.
