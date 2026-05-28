# Spotlight Demo Video — Script & Prompt Library

A repeatable script for recording a Spotlight (Cmd-K) demo video against a freshly-seeded demo workspace. Every prompt below is calibrated to the data produced by [demo_seeder.py](../backend_django/origin/services/demo_seeder.py), so you can record it once, sign out, sign back in with a new demo user, and re-record verbatim.

> **TL;DR for the videographer:** sign in via *Try with Demo User* → press **Cmd-K** → run the prompts in order. Each section is one "act" of the video.

---

## 0. Setup (off-camera)

1. Sign out of any existing session.
2. On the sign-in page, click **Try with Demo User**.
3. Wait ~12 seconds for the backend's incremental OpenSearch reindex to land (the demo signin endpoint kicks it off automatically, but Spotlight returns no AI hits until it completes). You can verify by typing any seeded keyword (e.g. *Plausible*) into Cmd-K — when results appear, the index is warm.
4. Position the window centred on screen, dark mode optional but looks great with Spotlight's translucent purple.

---

## 1. What's in the workspace (1-slide primer for the video)

The seeded team contains **2 projects, 2 milestones, ~18 tasks (incl. subtasks), 3 DM conversations + 1 self-DM, 1 group channel, 2 project channels, threaded discussions on each, 6 notes, and 3 days of todos (15 items across 3 tags + 2 subitems)**. Cast:

- **You** (the demo user)
- **Alice Chen** — Product Lead
- **Bob Martinez** — Engineer
- **Carol Park** — Designer
- **Dan O'Connor** — QA

Projects:

- **Website Redesign · demo-<short>** — pre-launch build of the marketing site. Milestone *v1.0 Public Launch*.
- **Q2 Roadmap · demo-<short>** — discovery cycle ending in a Q3 bets proposal. Milestone *Q2 Discovery Sprint*.

---

## 2. Demo flow (~8–10 min core, ~11–13 min with all optional acts)

> Acts I–VI run end-to-end on a freshly-seeded demo workspace. Acts VII–X are optional and have prerequisites (Tavily key, GitHub OAuth, Google Calendar OAuth). Skip the ones whose setup isn't in place — the script flows fine without them.

### Act I — Pure search (typeahead, no AI) · ~45s

> **Voice-over angle:** "Spotlight is also just a fast cross-workspace finder. Type any keyword and chats, tasks, and notes show up live."

**Press Cmd-K** to open the overlay.

| Type | Expected result | Why it's interesting |
|---|---|---|
| `framer-motion` | Bob's DM appears at the top + the Spike task | One keyword, two surfaces (chat + task) — shows hybrid relevance |
| `Plausible` | Setup task + GM thread message about events | Demonstrates per-row entity icons (task vs chat) |
| `synthesis` | Customer-interview task + the methodology note + Alice's DM | Three entity types from one query — chat / task / note |
| `Cmd-K` | The "How to get the most out of Spotlight" personal note | Meta moment: Spotlight finds itself |

Press **↑ / ↓** to highlight a row, press **Enter** to navigate to it (deep-links straight to the chat bubble / task / note view). Press **Esc** to return.

---

### Act II — AI ask, single-tool (one query → instant answer) · ~75s

> **Voice-over angle:** "Press Enter on any query and Spotlight switches to a chat with an AI agent. It picks the right tool from a registry of ~20, ranging from semantic search to project analytics, then writes a cited answer."

For each prompt: clear the input, type the prompt, **press Enter** (or click *Ask*). Wait for the streaming answer to land. Read out the cited title chips below the answer.

**Prompt 1 — `What's the perf budget for the marketing site?`**
- Tool fired: `search_knowledge_base`
- Answer pulls from Bob's DM thread + the spike task. Cites *DM with Bob* and the *framer-motion vs CSS animations* spike.
- Why it shines: the answer surfaces a specific number ("Lighthouse mobile ≥ 95, bundle JS ≤ 120KB gzip") that's buried in a thread reply.

**Prompt 2 — `What are my open tasks?`**
- Tool fired: `list_tasks` with `assignee_id=<you>`
- Answer enumerates the tasks assigned to the demo user with status & due date. Citations link straight to each task.
- Why it shines: structured-tool path, no LLM hallucination risk — the agent picks `list_tasks` instead of search.

**Prompt 3 — `How is the Website Redesign project going?`**
- Tool fired: `get_project_summary`
- Answer returns counts by status (Open / WIP / Pending / Closed) and overdue count.
- Why it shines: shows the analytics-tool path. The agent recognises "how is X going" as a status-rollup question.

**Prompt 4 — `Who is on this team?`**
- Tool fired: `get_team_members`
- Answer lists Alice / Bob / Carol / Dan with their roles.
- Why it shines: zero-cost roster lookup; the agent uses `get_team_members` instead of full-text search.

---

### Act III — Multi-step reasoning · ~90s

> **Voice-over angle:** "When a question doesn't fit one tool, the agent chains them. Watch the activity strip on each answer — every step is shown live."

**Prompt 5 — `Why did we rule out framer-motion?`**
- Tools fired (visible in the activity strip): `search_knowledge_base` → maybe `fetch_chat_thread`
- Answer summarises Bob's reasoning (bundle size vs perf budget) with citations to his DM AND the spike task.
- Why it shines: classic "decision archaeology" use case — the answer is synthesised across a DM and a task body.

**Prompt 6 — `What's blocking the homepage rebuild?`**
- Tools fired: `search_knowledge_base` + `fetch_task` (depending on which chunk ranks highest)
- Answer surfaces Carol's hero-illustration handoff dependency and the FeatureGrid container-query breakpoint as the open issues.
- Why it shines: aggregates context from the task body, sub-task comments, and Carol's DM.

**Prompt 7 — `Summarize the customer-interview signal so far.`**
- Tools fired: `search_knowledge_base` (likely fetches multiple chunks)
- Answer pulls Alice's DM, the *Customer interview synthesis methodology* task note, and the kickoff PM thread.
- Why it shines: cross-entity synthesis — chat + note + task all contribute. The agent quotes the "proactive surfacing vs search" theme that Alice raised.

**Prompt 8 — `Which tasks are stale?`**
- Tool fired: `get_stale_tasks`
- Answer lists tasks not updated within the staleness window.
- Why it shines: another analytics path. (May be empty on a fresh demo; that itself is a valid answer to show the agent doesn't fabricate.)

---

### Act IV — Multi-turn conversation (follow-ups) · ~60s

> **Voice-over angle:** "Spotlight remembers the conversation. Follow-up questions resolve references like 'that task' or 'the next step' without re-asking."

After Prompt 5 (the framer-motion decision):

**Prompt 9 — `And what's the in-app animation decision?`**
- The agent uses the prior turn's context, fires `search_knowledge_base`, and explains that the in-app decision was DEFERRED post-launch (per Bob's DM thread).
- Why it shines: the word "in-app" alone wouldn't be enough; the agent uses the prior turn to know we're still talking about animation framework choices.

**Prompt 10 — `Who owns it?`**
- The agent resolves "it" → the in-app animation decision, and answers "Bob is filing the spike for after launch".
- Why it shines: pronoun resolution across two turns.

Click **Back to search** in the conversation header to demonstrate returning to the search-only view.

---

### Act V — Per-thread Q&A (Ask about this thread) · ~90s

> **Voice-over angle:** "Long threads in chats can pile up dozens of replies and become impossible to catch up on. There's a sibling agent that lives in every thread header — click ✨ Ask, the agent generates a summary of the whole thread, then takes follow-up questions scoped strictly to that conversation. Summaries are cached per thread, so the second teammate to click pays nothing."

**Prerequisite:** open a chat thread that already has substantive content. The threads cited during Acts II–IV are perfect — good seeded options:

- **Bob's DM** → click the reply icon on his message about *framer-motion vs CSS animations* to enter the spike's discussion thread.
- **Q2 Roadmap PM channel** → open the kickoff thread on the *customer interview synthesis* message — multi-speaker, a few decisions, a few open questions.
- **Website Redesign PM channel** → open the perf-budget discussion thread (Lighthouse score / JS budget literals).

In the thread header (right-side action bar) you'll see a new ✨ sparkle icon between *Open Note* and *Close*. Click it.

**Behaviour 1 — auto-generated summary.** The modal opens with a "Summarising thread…" spinner for a few seconds, then renders a markdown summary with bulleted sections covering **Participants**, **Key topics**, **Decisions / blockers**, and **Open questions**. A timestamp badge reads "updated just now".

**Prompt 11 — `What did Bob argue against?`** *(for the framer-motion thread — substitute a thread-relevant question if you opened a different thread)*

- Tool fired (shown live in the conversation strip): `fetch_chat_thread` — and ONLY that one. The workspace search, write tools, and web tools are all hidden from the model on this code path; the activity strip proves it.
- The answer quotes specific messages by speaker name and timestamp.
- Why it shines: the agent's tool surface is locked. It cannot drift into "let me also search the wider workspace" — the whole conversation stays inside the thread the user opened.

**Prompt 12 — `What were the suggested alternatives?`**

- Follow-up that resolves "alternatives to what?" from the prior turn's context.
- Why it shines: same multi-turn memory as Act IV, but scoped per-thread instead of per-Spotlight-session.

**Prompt 13 — `Who needs to act next?`**

- Surfaces the action items / next-step decisions baked into the seeded thread (e.g. Bob filing the spike, Carol delivering hero illustrations).

**Behaviour 2 — Save the Q&A as a Chat Note.** Click **💾 Save as Chat Note** in the footer. A new chat note appears in the notes panel for this thread, titled `Thread summary — <chat name> (<today>)`. Open it: the summary and every Q&A turn are rendered as BlockNote blocks the user can edit, share, or re-search like any other note. The note is indexed by the next `opensearch_reindex` cycle, so future Spotlight searches surface it.

**Behaviour 3 — Cache hit on re-open.** Close the modal. Click ✨ Ask again — the summary appears **instantly**, no spinner, no LLM cost. The composite fingerprint (max thread-message id : non-deleted count : max edit timestamp) hasn't drifted, so the cached row is served. Open the network tab in DevTools to show the `/agent/thread-summary/` response with `"generated": false`.

**Behaviour 4 — Stale detection (optional, requires a second tab).** In a second browser session, post one reply in the same thread (or have another seeded user do it). Within 30 seconds, the modal in the first session shows a yellow banner: *"New messages have arrived in this thread."* with a **Refresh summary** button. Click it — the fingerprint diverges, the cache is invalidated, and a fresh summary regenerates.

Why this whole act shines:

- **Locked-down agent.** One read tool only (`fetch_chat_thread`). No writes possible, no workspace drift possible.
- **Shared cache.** Multi-member teams pay the LLM once per thread-state, not once per click.
- **Closes the loop.** Save-as-Note converts an ephemeral Q&A into a permanent, searchable note that Spotlight itself can later find.

---

### Act VI — Daily todos (read + write) · ~90s

> **Voice-over angle:** "Spotlight also talks to your daily todo list. The same agent surface reads what's on for today, surfaces what slipped, and can add or check items off — every write goes through an approval card so nothing fires silently."
>
> **Setup:** the demo seeder writes 3 days of todos for the demo user (today, yesterday, 3 days ago). Today's group has 6 top-level items + 2 subitems across 3 tags (*Website Redesign*, *Q2 Roadmap*, *Personal*); yesterday has one carryover that's still open. The topics intentionally overlap with the rest of the seeded data so cross-entity searches in Acts I–III also light up matching todos.

**Prompt 11 — `What's on my todo list today?`**

- Tool fired: `list_today_todos` (read, no approval)
- Answer enumerates today's items grouped by tag, with completion state. Source chips appear below — each one is a deep-link to that todo via the `todo:YYYY-MM-DD:item:<id>` entity id.
- Why it shines: zero-cost structured tool — no semantic search, no LLM hallucination. The agent recognises "what's on for today?" as a list-lookup question.

**Prompt 12 — `What's still open from earlier this week?`**

- Tool fired: `list_uncompleted_todos` with a 14-day window
- Answer surfaces yesterday's *"File spike ticket for in-app animation framework"* carryover (the one item that didn't get done). Today's open items follow.
- Why it shines: closes the loop on todos that slipped — the kind of question that's annoying to answer by scrolling.

**Prompt 13 — `Add a todo: review the Plausible dashboard before standup`**

- Tool fired: `create_todo_item` (write, **REQUIRES APPROVAL**)
- The stream PAUSES on an Approval card showing the proposed `title` and `target_date` (defaults to today). Approve → the item lands in today's *General* lane; the new item id is returned and a source chip rendered.
- Why it shines: same approval pattern as `create_task` / `add_comment` — even small writes go through the gate.

**Prompt 14 — `Mark the framer-motion review todo as done.`**

- Tools fired (live in the activity strip): `list_today_todos` (so the agent resolves "framer-motion review" to the right item id) + `update_todo_item` (write, **REQUIRES APPROVAL**)
- Approval card shows the proposed `item_id` + `is_completed: true`. Approve → the row checks off; the ratio chip on the group header increments.
- Why it shines: pronoun-style resolution against the live list, then a gated write. The agent never blindly checks an item by title alone.

**Prompt 15 — `Anything left for Website Redesign today?`** *(optional, ~15s)*

- Tools fired: `list_today_todos`
- Answer narrows to the *Website Redesign* tag and reports just the remaining open items (e.g. the hero handoff and its subitems).
- Why it shines: the agent slices its own list response by tag without needing a new tool call.

**Cross-entity payoff.** Switch back to pure-search mode (Esc → click *Search*) and type **`framer-motion`** again. The results now include the todo *"Review framer-motion vs CSS animations spike notes"* alongside Bob's DM and the spike task. Same icon system, same router — proves the todo entity is a first-class citizen of the search index.

---

### Act VII — Hybrid internal + web (optional, ~30s)

> Only run if `TAVILY_API_KEY` is configured and `web_search` feature access is granted to the demo user (off by default).

**Prompt 16 — `How can I unblock the framer-motion spike using web best practices?`**
- Tools fired: `search_knowledge_base` (pulls the spike task internally) + `search_web` (Tavily) for external CSS-animation guidance.
- Why it shines: the answer cites internal sources AND a real web URL in the same paragraph.

---

### Act VIII — Write tools with approval (optional, ~45s)

> Demonstrates that write actions never fire silently — every one shows an Approval card with the proposed arguments.

**Prompt 17 — `Add a comment to the responsive nav task: "Let's add a 320px Storybook story before merging."`**
- Tool fired: `add_comment` (write, gated)
- The agent's stream PAUSES on an `Approval required: add_comment` card showing the proposed `task_id` + `body_text`.
- Click **Approve** → the comment lands on the task. Open the task to verify.
- Click **Reject** → the agent acknowledges and moves on without writing.

**Prompt 18 — `Create a task in Q2 Roadmap: "Send draft proposal to leadership"`**
- Tool fired: `create_task` (write, gated)
- Approval card shows `title`, `project_id`, etc. Approve → task appears in the project's task list.

---

### Act IX — GitHub PR archaeology (optional, ~60s)

> Requires the recording account to have GitHub connected via *Settings → Integrations* AND access to at least one PR you can show on camera. **The seeded demo user has no GitHub connection** — record this act on a real account.
>
> Pick a PR with at least one comment, one review, and 3+ changed files (a single-commit "fix typo" PR makes for a flat demo). Have the URL on the clipboard before recording.
>
> **Voice-over angle:** "Ask about any pull request by URL — the agent reads it directly from GitHub via your OAuth token, no leaving the app."

**Prompt 19 — `Summarize PR https://github.com/<owner>/<repo>/pull/<number>`**
- Tool fired: `fetch_pr`
- Answer returns title, branches (head → base), state (open/draft/merged/closed), diff stats (+/-/changed-files), author, and a wrapped body excerpt. Citations link to the PR.
- Why it shines: GitHub becomes another searchable surface; the agent treats it like any other content store.

**Prompt 20 — `What's the review discussion on that PR?`**
- Tools fired (chained): `list_pr_comments` + `list_pr_reviews`
- Answer summarizes reviewer feedback, citing each comment by author. Issue-level comments and inline review threads live on different GitHub endpoints — the agent stitches them together transparently.
- Why it shines: the activity strip shows two distinct tool calls — proof the agent picked the right combo without being told.

**Prompt 21 — `Which files changed and what's the rough scope?`**
- Tool fired: `list_pr_files`
- Answer enumerates changed files with `+N/-M` stats and often groups them by directory to suggest scope ("most changes in `src/auth/...`").
- Why it shines: structured tool path, no diff scraping required.

**Prompt 22 — `When was each commit pushed, and by whom?`** *(skip on single-commit PRs)*
- Tool fired: `list_pr_commits`
- Answer lists commits with author + timestamp + truncated message. Useful for "when did this PR go off the rails?" reviews.

---

### Act X — Google Calendar operations (optional, ~90s)

> Requires the recording account to have **Google Calendar connected with the calendar.events scope** (*Settings → Tasks → Grant Calendar access*, or the matching button under *Integrations*). **The seeded demo user has no Calendar connection** — record this act on a real account, ideally one with a test calendar so on-camera events aren't sensitive.
>
> **Voice-over angle:** "The same agent surface manages your calendar. Read upcoming events, create them, even attach Meet — and every write is approval-gated."

**Prompt 23 — `What's on my calendar this week?`**
- Tool fired: `list_calendar_events` (with `from`/`to` derived from the current week)
- Answer enumerates events with start/end times and attendee counts. The agent surfaces hangout links and event URLs as citations.
- Why it shines: no alt-tab to Google Calendar; the same conversation surface handles it.

**Prompt 24 — `Schedule a 30-minute sync with alice@example.com tomorrow at 3 PM, add a Meet link.`** *(replace email with a real one — your own throwaway is fine)*
- Tool fired: `create_calendar_event` (write — **REQUIRES APPROVAL**)
- The stream PAUSES on an Approval card showing the proposed `summary`, `start_iso`, `end_iso`, `attendees`, `add_meet`. Approve → event is created; the response includes the Meet link.
- Why it shines: same approval pattern as `create_task` / `add_comment` — write actions never fire silently across ANY tool. Reviewers see the exact event before it lands on Google.

**Prompt 25 — `Move that meeting to 4 PM.`**
- Tools fired (chained): `list_calendar_events` (if the agent dropped the event id from context) + `update_calendar_event` (**REQUIRES APPROVAL**)
- Approval card shows the new `start_iso` / `end_iso`. Approve → event moves.
- Why it shines: multi-turn context — "that meeting" resolves to the one from the prior turn.

**Prompt 26 — `Actually, cancel it.`**
- Tool fired: `delete_calendar_event` (**REQUIRES APPROVAL**)
- Approval card shows the event id and calendar id. Approve → event is removed; reject → agent acknowledges and the event survives.
- Why it shines: closes the loop on the schedule-and-then-bail flow. Optionally use **Reject** to demonstrate the no-op path.

---

## 3. Prompt cheat-sheet (printable)

```
Pure search (Cmd-K then type):
  framer-motion             — DM + spike task
  Plausible                 — setup task + GM
  synthesis                 — customer-interview task + note + DM
  Cmd-K                     — the Spotlight tips note

AI ask (Enter):
  What's the perf budget for the marketing site?
  What are my open tasks?
  How is the Website Redesign project going?
  Who is on this team?
  Why did we rule out framer-motion?
  What's blocking the homepage rebuild?
  Summarize the customer interview signal so far.
  Which tasks are stale?

Follow-ups (after framer-motion answer):
  And what's the in-app animation decision?
  Who owns it?

Per-thread Ask (open a thread → click ✨ in header):
  (auto-summary fires on open)
  What did Bob argue against?           — or a thread-relevant equivalent
  What were the suggested alternatives?
  Who needs to act next?
  → Save as Chat Note
  → Reopen for cache-hit demo
  → Post a reply in another tab for stale-banner demo

Daily todos (Act VI, read + approval-gated write):
  What's on my todo list today?
  What's still open from earlier this week?
  Add a todo: review the Plausible dashboard before standup
  Mark the framer-motion review todo as done.
  Anything left for Website Redesign today?

Hybrid web (if Tavily enabled):
  How can I unblock the framer-motion spike using web best practices?

Write (approval-gated):
  Add a comment to the responsive nav task: "..."
  Create a task in Q2 Roadmap: "Send draft proposal to leadership"

GitHub PR introspection (Act IX, requires GitHub connected):
  Summarize PR https://github.com/<owner>/<repo>/pull/<n>
  What's the review discussion on that PR?
  Which files changed and what's the rough scope?
  When was each commit pushed, and by whom?

Google Calendar (Act X, requires Google Calendar connected):
  What's on my calendar this week?
  Schedule a 30-minute sync with <email> tomorrow at 3 PM, add a Meet link.
  Move that meeting to 4 PM.
  Actually, cancel it.
```

---

## 4. What to highlight on-camera

- **The activity strip** under each answer (`✓ search_knowledge_base`, `✓ fetch_task`, etc.) — proves the agent isn't a black box.
- **Source chips below each answer** — every claim has a citation; clicking a chip deep-links to the matching chat bubble / task / note. Same router as the search-result rows.
- **Italicised inline citations** inside the answer — e.g. *Welcome to your demo workspace* — show the agent referencing an entity by its real title rather than a raw `[note:personal:50]`-style token.
- **Streaming feel** — the answer types character-by-character; emphasise that it's not a pre-canned response.
- **Cmd-K shortcut** — visible in the macOS overlay or shown briefly via a hotkey overlay app like KeyCastr.
- **Demo banner** — the sign-in page calls out *"Your demo account is automatically deleted after 24 hours (or when you sign out)"*. Worth a one-second pan to reinforce the "no commitment to try" angle.

---

## 5. Recovery playbook

| Problem | Why it happens | Fix |
|---|---|---|
| Spotlight types a query but no results appear | OpenSearch reindex hasn't finished | Wait ~12 seconds after demo signin, then retry |
| Agent answer is "I don't have access to that information" | Either the OpenSearch reindex is still running, or `OPENAI_API_KEY` / `GEMINI_API_KEY` are unset | Check the backend service env vars; the demo seeder doesn't configure these for you |
| Cited source chip click goes to inbox instead of the right page | An older bug — should be fixed; if it recurs, the source dict is missing `task_id` / `chat_id` / `note_id` from the agent's `_ui_source_for_match` mapping | Check the agent's [controller.py](../backend_django/origin/search_engine/agent/controller.py) `_ui_source_for_match` |
| Demo data is missing some entity (e.g. no DMs) | A seeder step failed silently | Open Django admin and check `CustomUser` count for `is_demo=True` (should be 5); if not, rerun signin |
| Daily-ask limit hit mid-recording | `AGENT_FREE_DAILY_LIMIT=5` default for non-`unlimited_agent` users | Either set `AGENT_FREE_DAILY_LIMIT=0` for the recording session, or grant the demo user `unlimited_agent` via the `feature_access` management command |
| Act IX prompts answer "GitHub is not connected" | Recording account hasn't connected GitHub | Connect via *Settings → Integrations*, or skip Act IX for this take |
| Act X prompts answer "Google is not connected" or "Calendar access hasn't been granted" | Recording account hasn't connected Google (or signed in via Google-Login only — no `calendar.events` scope) | Connect via *Settings → Integrations*, then *Settings → Tasks → Grant Calendar access*. Or skip Act X. The graceful "not connected" answer is itself a nice agent demo if you want to keep it in |
| Act VI todos say "No todos for today yet" / are missing the carryover | The demo seeder didn't run, or the user signed in before the todo seeder shipped | Re-seed the workspace (sign out, sign back in with *Try with Demo User*). The seeder writes 3 groups (today, yesterday, 3 days ago); a fresh signin recreates them |
| `fetch_pr` returns "PR not found or not accessible" | PR is in a private repo the OAuth token can't see | Use a PR in a repo the connected GitHub account has read access to |
| Thread Ask modal stuck on "Summarising thread…" | LLM provider unreachable (same as Spotlight failures) — `OPENAI_API_KEY` / `GEMINI_API_KEY` unset, or the configured model id is not enabled for the project | Check backend env vars and `SEARCH_ENGINE["MODEL_CATALOG"]`; the modal surfaces the underlying error in the red alert below the spinner |
| Thread Ask answers "Not authorized to read this thread" | Recording user isn't a member of the underlying chat (DM/GM/PM/MDM) | Pick a thread in a chat the demo user is part of — Bob's DM, the GM channel, or either project channel all work |
| Stale-summary banner never appears after a new reply | Either the parent message wasn't actually persisted (check Network tab), or you're hitting the cached row in the second tab before the poll fires | Wait at least 30 s between posting the reply and expecting the banner; the poll interval is `FINGERPRINT_POLL_MS` in [useThreadAsk.ts](../frontend/weikiy/src/features/threadAsk/useThreadAsk.ts) |
| Save-as-Chat-Note button shows "Nothing to save yet" | Modal has only a summary so far, no Q&A turns | Ask at least one follow-up question before clicking Save — the saved note layout assumes Summary + Q&A |

---

## 6. Why these specific prompts work

The seeder ([demo_seeder.py](../backend_django/origin/services/demo_seeder.py)) intentionally writes overlapping context across DMs / tasks / notes so each prompt has at least 2 sources the agent can cite. Examples baked in:

- Perf budget (`Lighthouse ≥ 95`, `JS ≤ 120KB`) → mentioned in Bob's DM thread AND in the responsive-nav task's body AND in the *v1.0 Public Launch* milestone description AND in yesterday's *"Approve perf budget thresholds with Bob"* todo.
- "Proactive surfacing vs search" → Alice's DM, the PM thread, the synthesis-methodology task note, and today's *"Reply to Alice about the Q3 bets draft"* todo.
- framer-motion rejection → Bob's DM, the spike task, the GM thread, Carol's DM, and today's *"Review framer-motion vs CSS animations spike notes"* todo.
- Plausible analytics → the *"Set up Plausible events tracker"* setup task AND the matching completed todo from 3 days ago.

If you change the seeder, also walk through this script and update any prompts whose target content no longer exists. Sample prompts that *don't* work and *should* be edited if you change the content:

- *"What's the perf budget for the marketing site?"* — depends on the Lighthouse-95 / 120KB literals.
- *"Summarize the customer interview signal so far."* — depends on the "12 interviews / 8 themes / Dovetail" details.
- *"Why did we rule out framer-motion?"* — depends on the bundle-size phrasing in Bob's DM.
