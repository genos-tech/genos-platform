# URL-Link Modal — Implementation, Limitations & Future Work

A chat-app-wide affordance that intercepts clicks on internal workspace links rendered inside BlockNote message bodies and previews the target page in a MUI Joy modal instead of full-reloading the browser.

Shipped in three phases against the plan at [`.claude/plans/i-have-a-huge-glimmering-hejlsberg.md`](../.claude/plans/i-have-a-huge-glimmering-hejlsberg.md):

- **Phase 1** — chat URLs (`/workspace/chat/{dm,gm,pm,mdm}/N[/thread/M]`)
- **Phase 2** — task URLs (`/workspace/tasks/project/N/task/M`)
- **Phase 3** — note URLs (`/workspace/notes/{my,shared,task,chat}/...`)
- **Phase 4** — parser bug fixes + interceptor broadened to every BlockNote-using editor (not just the chat-message viewer)

Plus a side-quest flex-layout refactor of the chat panes (Phase 1.5) to fix an editor-disappears-on-resize bug exposed by the modal.

---

## 1. What was built

### 1.1 The click-interception path

Before this feature, BlockNote rendered internal links as plain `<a href="/workspace/...">`. Clicking one triggered the browser's default — a **full page reload**, which lost scroll position, in-flight composer drafts, and felt broken.

The new path:

```
BnChatPreview.handleEditorClick(e)
  ├─ Anchor detected? Modifier-click? → bail to browser default (new tab)
  ├─ parseInternalUrl(href)
  │   ├─ external origin   → window.open(href, "_blank")
  │   ├─ unsupported route → react-router navigate()
  │   └─ supported target  → setTarget()  ← opens modal
  └─ UrlLinkModal switches on target.kind, mounts the right inner view
```

After Phase 4, every BlockNote-based editor and viewer in the app intercepts anchor clicks via the shared [`interceptAnchorClick`](../frontend/weikiy/src/utils/interceptAnchorClick.ts) helper. That covers:

- **[`bnChatPreview.tsx`](../frontend/weikiy/src/components/editors/bnChatPreview.tsx)** — read-only viewer for MessageBubble, ThreadMessageBubble, TaskCommentBubble, InboxBubble (so chat messages, thread replies, task comments, and inbox bubbles all work via the single viewer).
- **Note body editors** — [`bnMyNoteEditor.tsx`](../frontend/weikiy/src/components/editors/bnMyNoteEditor.tsx), [`bnChatNoteEditor.tsx`](../frontend/weikiy/src/components/editors/bnChatNoteEditor.tsx), [`bnTaskNoteEditor.tsx`](../frontend/weikiy/src/components/editors/bnTaskNoteEditor.tsx).
- **Task body editor** — [`bnTaskPreview.tsx`](../frontend/weikiy/src/components/editors/bnTaskPreview.tsx).
- **Composers** — [`bnChatEditor.tsx`](../frontend/weikiy/src/components/editors/bnChatEditor.tsx), [`bnThreadEditor.tsx`](../frontend/weikiy/src/components/editors/bnThreadEditor.tsx), [`bnTaskCommentEditor.tsx`](../frontend/weikiy/src/components/editors/bnTaskCommentEditor.tsx).
- **Edit-mode editors** — [`bnUpdateEditor.tsx`](../frontend/weikiy/src/components/editors/bnUpdateEditor.tsx), [`bnUpdateThreadEditor.tsx`](../frontend/weikiy/src/components/editors/bnUpdateThreadEditor.tsx), [`bnUpdateTaskCommentEditor.tsx`](../frontend/weikiy/src/components/editors/bnUpdateTaskCommentEditor.tsx).

### 1.2 The "spread + override" pattern

Every target component (MainChatPane, ThreadChatPane, TaskPreview, MyNoteMain, TaskNoteMain, ChatNoteMain) reads from a shared management hook (`useCM`, `useTM`, `useNM`). The naive approach — calling the global setter (`useCM.setCurrentMainChat(targetChat)`) — would mutate the host page's state, leaving the underlying view changed when the modal closed.

Instead, each modal view holds the target entity in modal-local React state and spreads it onto the shared hook before passing it down:

```ts
const useCMOverride = { ...useCM, currentMainChat: modalLocalChat };
return <MessagesPane useCM={useCMOverride} ... />;
```

- **Reads come from the override** (so the modal renders the target entity).
- **Writes pass through to the real hook** by default — every setter we *don't* override is inherited from the spread, so reactions, edits, replies, read-status, and comment posts all hit the global state and the backend.
- Targeted setters that would otherwise corrupt the host page's state are *also* overridden to point at the modal-local slot or to no-op gracefully.

This pattern emerged from a design dialog with the reviewer: a save-then-restore approach would have lost the URL-driven routing hooks (`useChatRouting`, `useTaskRouting`, `useNoteRouting`) fight over `currentMainChat` etc. every render. Spread+override sidesteps that entirely — the URL never changes, the routing hooks stay quiet, and the modal renders its target against a slot they don't watch.

### 1.3 Files

#### New
| Path | Role |
|---|---|
| [`src/utils/parseInternalUrl.ts`](../frontend/weikiy/src/utils/parseInternalUrl.ts) | Pure URL classifier. `new URL(href, window.location.href)` → discriminated `ModalTarget \| { kind: "route" } \| { kind: "external" }`. Parsing logic mirrors `useChatRouting` / `useTaskRouting` / `useNoteRouting` so URL shape changes only need to be re-applied in one place. **Phase 4:** note-URL branches switched to positional indexing (the `parts.indexOf("task")` collision was returning the wrong segment for task-note URLs); chat-note threadId now accepts `0` via a `toIntAllowZero` helper because non-threaded chat notes use `/thread/0/` as a sentinel. |
| [`src/hooks/common/useAnchorClickIntercept.ts`](../frontend/weikiy/src/hooks/common/useAnchorClickIntercept.ts) | **Phase 4 (revised).** A hook that attaches a **native** capture-phase click listener (`addEventListener("click", handler, { capture: true })`) on the editor's wrapper element via `useLayoutEffect`. Calls `preventDefault()` + `stopPropagation()` + `stopImmediatePropagation()` on anchor clicks so neither the browser default nor BlockNote's plugin gets a chance to run. **Replaces** the earlier `interceptAnchorClick` helper + React `onClickCapture` pattern, which didn't reliably stop BlockNote's TipTap/ProseMirror `handleClick` plugin — see §2.13 below for why. |
| [`src/hooks/common/useUrlLinkModalState.ts`](../frontend/weikiy/src/hooks/common/useUrlLinkModalState.ts) | Owns `{ target, openModalByHref, closeModal }`. `openModalByHref` calls `parseInternalUrl` and dispatches: `external → window.open`, `route → navigate`, supported kinds → `setTarget`. Single-modal — a second `openModalByHref` replaces the active target. |
| [`src/hooks/common/UrlLinkModalContext.tsx`](../frontend/weikiy/src/hooks/common/UrlLinkModalContext.tsx) | Thin React context that exposes only `openModalByHref` to deep consumers (BnChatPreview). Returns `null` outside the provider so signin / signup pages no-op gracefully. |
| [`src/components/modals/UrlLinkModal.tsx`](../frontend/weikiy/src/components/modals/UrlLinkModal.tsx) | Joy `<Modal>` + `<ModalDialog>` shell. Switches on `target.kind` to render the right inner view. Backdrop blur + 20px corner radius + soft shadow so the dialog reads as floating over the chat. |
| [`src/components/modals/views/ModalChatView.tsx`](../frontend/weikiy/src/components/modals/views/ModalChatView.tsx) | Phase 1. Loads chat via `popSpecificMessages` + MDM backfill, and (for thread URLs) `loadSpecificThreadMessages`. Renders `MessagesPane` or `ThreadPane` with `useCM` override. ThreadPane is wrapped in a modal-local `<ChatProvider>` because `useChatContext()` throws when unmounted from `ChatHome`'s provider. |
| [`src/components/modals/views/ModalTaskView.tsx`](../frontend/weikiy/src/components/modals/views/ModalTaskView.tsx) | Phase 2. Loads via `loadSpecificTask`. Renders `<TaskPreview>` with `useTM` override: `setCurrentPreviewTask` → modal-local; `setIsTaskPreviewVisible(false)` → `onClose()` so the in-task close button closes the modal. |
| [`src/components/modals/views/ModalNoteView.tsx`](../frontend/weikiy/src/components/modals/views/ModalNoteView.tsx) | Phase 3. Loads via `loadSpecificNote(noteType=1/2/3)`. Shared notes (kind `sharedNote`) alias to `noteType=1` on the backend but force `currentNoteType=4` on the frontend so the breadcrumb shows "Shared Notes". Branches on `target.kind` to render `MyNoteMain` / `TaskNoteMain` / `ChatNoteMain`. Synthesizes a single-entry `tabItems` + `*NoteMeta` array so each component's "no tabs / no meta" early-return guards don't fire for users who've never opened that kind of note. |

#### Modified (small)
| Path | Change |
|---|---|
| [`src/components/editors/bnChatPreview.tsx`](../frontend/weikiy/src/components/editors/bnChatPreview.tsx) | Phase 1: extended `handleEditorClick` with an anchor branch. Modifier-click (Cmd/Ctrl/Shift/middle) and non-left-button bail to the browser default; otherwise `preventDefault()` + `stopPropagation()` + `urlLinkModal.openModalByHref(anchor.href)`. **Phase 4:** the inline anchor branch is now a single `interceptAnchorClick(e, urlLinkModal)` call against the shared helper. |
| [`src/components/editors/bnMyNoteEditor.tsx`](../frontend/weikiy/src/components/editors/bnMyNoteEditor.tsx), [`bnChatNoteEditor.tsx`](../frontend/weikiy/src/components/editors/bnChatNoteEditor.tsx), [`bnTaskNoteEditor.tsx`](../frontend/weikiy/src/components/editors/bnTaskNoteEditor.tsx) | **Phase 4.** Added `useUrlLinkModal()` + `interceptAnchorClick` to the existing `onClick` on the `bn-editor-with-sidebar` wrapper div. Image-click handling remains as a fallback when the click wasn't an anchor. |
| [`src/components/editors/bnTaskPreview.tsx`](../frontend/weikiy/src/components/editors/bnTaskPreview.tsx) | **Phase 4.** Added `interceptAnchorClick` to the existing `BlockNoteView` onClick. |
| [`src/components/editors/bnChatEditor.tsx`](../frontend/weikiy/src/components/editors/bnChatEditor.tsx), [`bnThreadEditor.tsx`](../frontend/weikiy/src/components/editors/bnThreadEditor.tsx), [`bnTaskCommentEditor.tsx`](../frontend/weikiy/src/components/editors/bnTaskCommentEditor.tsx), [`bnUpdateEditor.tsx`](../frontend/weikiy/src/components/editors/bnUpdateEditor.tsx), [`bnUpdateThreadEditor.tsx`](../frontend/weikiy/src/components/editors/bnUpdateThreadEditor.tsx), [`bnUpdateTaskCommentEditor.tsx`](../frontend/weikiy/src/components/editors/bnUpdateTaskCommentEditor.tsx) | **Phase 4.** None of these editors previously had a click handler on their wrapping Box. Added an `onClick={(e) => interceptAnchorClick(e, urlLinkModal)}` so anchor-clicks inside the composer / update editors also open the modal. Trade-off: in edit mode, plain-clicking an anchor now opens the preview rather than placing the text cursor inside the link — link text can still be edited via BlockNote's hover-edit affordance or via keyboard navigation. |
| [`src/App.tsx`](../frontend/weikiy/src/App.tsx) | Calls `useUrlLinkModalState({ navigate })`. Wraps the authenticated shell in `<UrlLinkModalProvider>` and mounts `<UrlLinkModal />` once. Inside auth gating so `useCM.allChats` is populated when chat lookups run. |

#### Side-effect refactor (Phase 1.5)
Layout work to fix an editor-disappears-on-resize bug:

- [`src/features/chat/MainChatPane.tsx`](../frontend/weikiy/src/features/chat/MainChatPane.tsx), [`SubChatPane.tsx`](../frontend/weikiy/src/features/chat/SubChatPane.tsx), [`ThreadChatPane.tsx`](../frontend/weikiy/src/features/chat/ThreadChatPane.tsx): wrapping `<div>` + `<Sheet>` + `<Box>` are now `display: flex; flex-direction: column; min-height: 0`. `<MessageListRenderer>` uses the existing `fillContainer` prop (flex: 1, minHeight: 0); `<ChatEditorSection>` sits at the bottom by layout, not pixel math.
- [`App.css`](../frontend/weikiy/src/App.css): `height: var(--chat-editor-height, …)` replaced with `min-height: 200px; max-height: 500px; overflow: auto;`. The `with-subchat` modifier class tightens the cap to 290px when the split sub-chat is open. Mobile / tablet / desktop media queries follow the same min/max pattern.
- [`bnChatEditor.tsx`](../frontend/weikiy/src/components/editors/bnChatEditor.tsx), [`bnThreadEditor.tsx`](../frontend/weikiy/src/components/editors/bnThreadEditor.tsx), [`bnTaskCommentEditor.tsx`](../frontend/weikiy/src/components/editors/bnTaskCommentEditor.tsx), and their three `bnUpdate*` siblings: the `useEffect` + `editorRef` block that set `--chat-editor-height` / `--task-comment-editor-height` is gone. Editors now auto-size between CSS bounds and scroll internally when content overflows.

[`src/features/chat/services/calculateVirtuosoHight.ts`](../frontend/weikiy/src/features/chat/services/calculateVirtuosoHight.ts) is now dead code; left in place to keep the diff small but safe to delete.

---

## 2. Known limitations

### 2.1 Snapshot semantics — modal doesn't reflect real-time changes

**What happens today.** When the modal opens, each view fetches the target entity once and stores it in modal-local React state. The view renders against that snapshot. WebSocket messages, task updates, and Yjs/Hocuspocus note edits that arrive *while the modal is open* update the host page's global state but **do not** refresh the modal's snapshot.

**Why it's like this.** The "spread + override" pattern means the modal reads from `modalLocalChat` / `modalLocalTask` / `modalLocalNote`, not from the global state slot. When global state changes, the modal-local snapshot is unchanged.

**User-visible symptoms.**
- Someone replies to a chat you're previewing — you don't see the reply in the modal. Close + reopen to refresh.
- A task you're previewing gets its status changed by a teammate — the modal still shows the old status.
- A note you're previewing gets an edit from a collaborator over Yjs — modal stays stale.

**Why we accepted it for now.** The user explicitly OK'd snapshot semantics during planning ("Even if an action from user by clicking component in the modal will trigger page moving, no need to change the modal content"). It also simplifies the override surface — we don't have to plumb a subscription path from the WebSocket router back to each modal view's local state.

**How to fix it later.** Each view would need to subscribe to the matching domain events:
- Chat view: a `chat_message` socket listener that mutates `modalLocalChat.messages` when `event.chatId === target.chatId`.
- Task view: react to `useTM.isTaskUpdatedBySomeone` flipping and refetch via `loadSpecificTask` with `forceRefresh: true`.
- Note view: hook into the existing `chatPanelApi` precedent (already does this for chat-page-mounted ChatNoteMain) — a modal-scoped subscription.

The cleanest end-state is probably a small `useModalEntitySync(target, modalLocalEntity, setModalLocalEntity)` hook that wraps the socket subscription per kind. ~50–100 lines per kind, ~3 kinds.

### 2.2 Modal opened during boot race shows "not available"

**What happens today.** If a modal is opened before `useCM.allChats` is hydrated (the very first seconds of session), `ModalChatView` can't find the chat in `useCM.allChats.find(...)` and renders "This chat isn't available."

**Why.** The view runs its lookup in a `useEffect` keyed on `target.chatId / target.chatType / accessToken / myself`. It doesn't re-run when `useCM.allChats` populates later.

**How to fix.** Add `useCM.allChats.length` to the dep array, OR re-architect to wait for hydration (gate the entire modal behind `useUISM.isLoading === false` — partially done in `App.tsx` but the race window is still open between auth and chat-list hydration).

Low-impact in practice because users rarely click a link in the first ~1 second of session.

### 2.3 Tab strip placeholder for note views

**What happens today.** `MyNoteMain` and `ChatNoteMain` bail out with their `EmptyState` / `return null` paths when the user has no notes of that kind open. To unblock that, `ModalNoteView` synthesizes a single-entry `tabItems` array (and matching `*NoteMeta` array) so the early-return guards don't fire.

**User-visible symptom.** The modal shows a tab strip with a single placeholder tab — *real* user tabs aren't shown there even if the user has notes open globally. Clicking the placeholder safely no-ops because the strip's click handlers do `useNM.tabsApi.tabs.find(...)` against the *real* tabs list and miss.

**Why this is awkward.** The strip exists for switching between multiple notes the user has open. In a single-note preview modal it's vestigial. We didn't hide it because doing so cleanly would require either:
1. Adding a `hideTabStrip` prop to both `MyNoteMain` and `ChatNoteMain` — invasive on shared components.
2. Bypassing the `*NoteMain` shells entirely and rendering `<NoteEditor>` / `<ChatNoteEditor>` directly — duplicates header / auto-save / delete-modal wiring.

**How to fix.** Option 1 is the right call. Add `hideTabStrip?: boolean` to both components; skip the early-return guards AND skip rendering `<NoteTabList>` / `<ChatNoteTabList>` when it's true. The change is ~10 lines in each `*NoteMain`. After that, drop the `tabItems` / `*NoteMeta` synthetic overrides in `ModalNoteView`.

### 2.4 Edits inside the modal can leak global state for some setters

The "writes pass through" principle is desirable for backend writes (you *want* a reply sent from the modal to land in the underlying chat) but accidentally fires for some UI-only setters too.

**Currently leaking through to the host page:**

| Setter | Triggered by | Visible effect |
|---|---|---|
| `useCM.setIsThreadVisible`, `setIsMainChatVisible` | Reactions / replies inside the modal | Host page might toggle a panel open/closed |
| `useTM.setIsTaskUpdated`, `setTaskComments`, `setTaskCommentLines` | Editing the task in the modal | Host page's task preview (if open) reflects the edit |
| `useNM.tabsApi.updateTabTitle`, `setMyNoteMeta`, `setTaskNoteMeta`, `setChatNoteMeta` | Renaming a note in the modal | Host page's tab strip / sidebar shows the new title |

For comments and renames this is desirable. For panel-visibility toggles it's a minor wart — opening the modal then closing it can leave `useCM.isThreadVisible` true on the host page, surfacing a thread pane the user didn't ask for.

**How to fix.** Audit each setter's call sites inside the rendered tree. Override the visibility-only setters in each modal view's spread to no-op or close the modal. The complete list is in [`MainChatPane.tsx`](../frontend/weikiy/src/features/chat/MainChatPane.tsx), [`TaskPreview.tsx`](../frontend/weikiy/src/features/tasks/components/contents/TaskPreview.tsx), and the three `*NoteMain` files.

### 2.5 Chat view editor doesn't reflect new messages typed inside the modal

**Specific to Phase 1.** When the user types a new message in the modal's chat editor and hits send:

1. The socket emits the message.
2. The backend broadcasts it.
3. The WebSocket handler updates `useCM.currentMainChat.messages` on the host page (the real chat the user has open elsewhere — *not* this one).
4. The modal's `modalLocalChat.messages` is unchanged, so the user doesn't see their just-sent message in the modal.

This is **a special case of 2.1** (snapshot semantics). Mentioned separately because it's the most visible — sending feels broken even though the message was actually posted.

**Workaround.** After send completes, manually push the new message into `modalLocalChat.messages` (the message is available locally from the editor; we just need a `setModalLocalChat(prev => ({ ...prev, messages: [...prev.messages, newMsg] }))` after the socket ack). Fix is ~10 lines in `ModalChatView` — straightforward but not done in Phase 1.

### 2.6 Cmd-K spotlight inside modal doesn't know about it

The global Cmd-K spotlight overlay is mounted at App level, sibling to the modal. If the user opens spotlight while a modal is open, both render — the spotlight z-index is presumably higher (or lower) depending on which mounts last. Not deeply tested.

### 2.7 SubChatPane links

`parseInternalUrl` currently doesn't have a target shape for sub-chat. There's no URL pattern in the app's routing that maps to sub-chat specifically — the sub-chat is a host-page-level split pane, not a separately-addressable resource. If a future URL pattern surfaces for it, both the parser and a new view would need to be added.

### 2.13 BlockNote's native link-click handler (Phase 4, three iterations)

In edit mode, BlockNote registers a TipTap/ProseMirror plugin (`handleClickLink` in [`@blocknote/core`](../frontend/weikiy/node_modules/@blocknote/core/dist/src-DQfz4zLM.js) ≈ line 906) that calls `window.open(href, "_blank")` for links. This is a **separate JavaScript action** from the browser's default `<a>` navigation — `preventDefault()` doesn't stop it, only stopping the event from reaching ProseMirror's listener does.

**Symptom:** clicking a link inside any editable BlockNote editor opened **both** the modal and a new browser tab, and the new tab stole focus.

**Iteration 1 — React's `onClickCapture` + `stopImmediatePropagation()`.** Didn't work. There's a seam between React 17+'s event delegation and ProseMirror's `EditorView` subscription where `stopPropagation()` on the synthetic event didn't actually stop the underlying native event from continuing to ProseMirror.

**Iteration 2 — native `click`-phase capture listener via `useLayoutEffect`.** Also didn't work, and this is the interesting one. Reading `prosemirror-view/dist/index.js` around line 3260+ revealed the real flow:

1. User **mousedown** on `<a>` → ProseMirror's `mousedown` handler fires (attached to `view.dom`).
2. That handler instantiates a `MouseDown` class which **registers its own `mouseup` listener on `view.root` (the document)**.
3. User **mouseup** → `MouseDown.up()` fires, calls `handleSingleClick()`, which calls the `handleClick` plugin chain — including BlockNote's `handleClickLink`, which calls `window.open(href, target)`.
4. New tab opens **and steals focus**.
5. Native `click` event fires (after `mouseup`).
6. Our `click`-capture listener finally runs — but it's already lost. The tab is open.

So a `click`-phase interceptor is structurally too late.

**Iteration 3 — what actually works.** [`useAnchorClickIntercept`](../frontend/weikiy/src/hooks/common/useAnchorClickIntercept.ts) now attaches **two** native capture-phase listeners on the editor's wrapper element:

- `mousedown` — this is the heavy lifter. It runs before ProseMirror's `mousedown` handler on `view.dom` (descendant of our wrapper), and `stopImmediatePropagation()` prevents ProseMirror from ever creating the `MouseDown` instance. No `MouseDown` instance means no `mouseup` listener at `view.root`, which means no `handleClick` dispatch, which means no `window.open()`.
- `click` — this is where we actually open the modal. Both `preventDefault()` (for the browser default) and `stopImmediatePropagation()` (for any fallback paths) run here too.

Modifier-click (Cmd/Ctrl/Shift) and non-left-button clicks bail in both handlers, so "open in new tab via Cmd-click" still works as the user expects.

**Maintenance note:** if you add a new BlockNote-based editor in the future:

1. Add a `useRef<HTMLDivElement>(null)` for the wrapper element.
2. Call `useAnchorClickIntercept(ref, urlLinkModal)`.
3. Attach the ref to the editor's wrapping `<Box>`.

Do **not** rely on React's `onClickCapture` or a `click`-only interceptor for this — both will resurface the new-tab bug, because ProseMirror's link-click logic runs on `mouseup`, before `click` is dispatched.

**Editing UX side note:** the `mousedown` intercept on anchors also prevents BlockNote's "place cursor inside the link" affordance from working when the user clicks directly on a link. To edit link text, hover the link and use BlockNote's edit affordance, or use keyboard navigation from adjacent text. This is the price of "everywhere in the app, clicking a link opens the preview." Worth it.

### 2.12 Edit-mode anchor click is now an "open preview" gesture (Phase 4)

After Phase 4 the interceptor runs in every BlockNote editor — including the composers (`bnChatEditor`, `bnThreadEditor`, etc.) and the in-place edit editors (`bnUpdateEditor`, etc.). The trade-off is that plain-clicking on a link in **edit mode** no longer places the text cursor inside the link — it opens the preview modal instead.

Users editing a long document with multiple links may find this surprising. Workarounds:
- BlockNote's hover-edit affordance (hovering a link shows a pencil icon) still lets you change the URL or anchor text.
- Keyboard navigation (arrow keys from adjacent text) lets you position the cursor inside the link.
- Modifier-click (Cmd / Ctrl / Shift) on a link opens a new browser tab as a normal HTML link (the interceptor explicitly bails for modifier-clicks).

If this becomes annoying, the right fix is probably to gate the interceptor on `editable === false` in those editors (only intercept in view-only mode). Phase 4 took the broader stance because the user explicitly requested "everywhere" — keep this in mind if you revisit.

### 2.8 The synthesized `tabItems` placeholder for note views can show "Untitled"

When a note is loaded but its `title` field is empty (or pending hydration), the synthetic tab in the strip shows blank / "Untitled". Cosmetic only.

### 2.9 No deep-link to modal state

The modal explicitly does **not** change the URL when it opens. This was a deliberate planning decision: changing the URL would race the routing hooks, and the host page's state would shift behind the modal.

Trade-off: a user can't share "the link that opened this modal." If they paste a `/workspace/tasks/project/5/task/42` URL, the recipient sees the task page directly (not the modal). To "share what I'm previewing in a modal," they'd need a different mechanism.

### 2.10 Pre-existing lint noise

The codebase has chronic `simple-import-sort` ↔ `prettier` circular-fix conflicts plus heavy `sort-keys` / `react/jsx-sort-props` debt that the modal feature inherits. Specifically, the modal files retain one unfixable `simple-import-sort/imports` error each (same kind that exists in `chatHome.tsx` and dozens of other files). Not introduced by this feature; not in scope to fix here.

### 2.11 Container bind-mount diverges from working copy

Unrelated to the feature itself but worth noting for future contributors: the local `react` dev container is bind-mounted to `/Users/kamikenpro/git/chat-app-prototype/...` while the working copy of this feature was developed at `/Users/kamikenpro/git/tmp/chat-app-prototype/...`. Browser smoke-test required either rsyncing or restarting the container against the `tmp/` path. Likely a dev-environment-only quirk.

---

## 3. Future improvements

In rough priority order:

1. **Live snapshot sync** (§2.1, §2.5). Highest ROI. Once this lands, the modal feels like a real preview rather than a stale photo.
2. **Hide note tab strip in modal** (§2.3). Small invasive change to two files; removes a visual artifact.
3. **Audit visibility-only setters** (§2.4). Mechanical; tightens the "main page untouched" invariant.
4. **Async chat list hydration guard** (§2.2). Small effect dep change.
5. **Optimistic message append after send** (§2.5 specifically). 10-line fix; high user-perceived value.
6. **Delete dead code** in [`calculateVirtuosoHight.ts`](../frontend/weikiy/src/features/chat/services/calculateVirtuosoHight.ts) (no consumers after Phase 1.5).

---

## 4. Verification

Static checks (run from inside the React dev container, or directly against the working copy):

```bash
docker exec -it react bash -lc "cd /app/weikiy && npx tsc -b --noEmit"
docker exec -it react bash -lc "cd /app/weikiy && npx eslint src/components/modals src/utils/parseInternalUrl.ts src/hooks/common/useUrlLinkModalState.ts src/hooks/common/UrlLinkModalContext.tsx"
```

End-to-end smoke test (browser):

| URL pattern (paste as a markdown link in any chat message and click) | Expected |
|---|---|
| `/workspace/chat/dm/3` | MainChatPane in modal; main page unchanged on close |
| `/workspace/chat/gm/7/thread/22` | ThreadPane in modal (wrapped in modal-local `ChatProvider`) |
| `/workspace/chat/pm/1/thread/5/message/12` | Chat thread modal, scrolled to message 12 |
| `/workspace/tasks/project/1/task/42` | TaskPreview in modal; close → main page's `currentPreviewTask` untouched |
| `/workspace/notes/my/123` | MyNoteMain in modal |
| `/workspace/notes/shared/123` | MyNoteMain in modal with "Shared Notes" header |
| `/workspace/notes/task/project/5/task/42/note/9` | TaskNoteMain in modal (Phase 4 fix: parser used `indexOf("task")` which returned the wrong segment) |
| `/workspace/notes/chat/dm/3/thread/22/note/7` | ChatNoteMain in modal |
| `/workspace/notes/chat/gm/18/thread/0/note/18` | ChatNoteMain in modal (Phase 4 fix: `threadId=0` is the "not in a thread" sentinel — parser now accepts it) |
| Paste a workspace link into a **note body** / **task body** / **chat composer** and click | Modal opens (Phase 4: interceptor now lives on every BlockNote editor, not just the chat-message viewer) |
| `/workspace/inbox` (any unsupported internal URL) | `navigate()` — no modal, no reload |
| `https://example.com` | New tab via `window.open` |
| Cmd-click on any of the above | New browser tab — modifier-click always bypasses the modal |

---

## 5. References

- Original implementation plan: [`.claude/plans/i-have-a-huge-glimmering-hejlsberg.md`](../.claude/plans/i-have-a-huge-glimmering-hejlsberg.md)
- Routing hooks the parser mirrors: [`useChatRouting.ts`](../frontend/weikiy/src/features/chat/hooks/useChatRouting.ts), [`useTaskRouting.ts`](../frontend/weikiy/src/features/tasks/hooks/useTaskRouting.ts), [`useNoteRouting.ts`](../frontend/weikiy/src/features/notes/common/hooks/useNoteRouting.ts)
- Existing context pattern the modal context borrows from: [`AvatarContext.tsx`](../frontend/weikiy/src/components/ui/avatars/AvatarContext.tsx)
- MUI Joy modal example the styling borrows from: [`ModalDeleteTask.tsx`](../frontend/weikiy/src/features/tasks/components/modals/ModalDeleteTask.tsx)
