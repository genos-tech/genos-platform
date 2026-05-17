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

The seeded team contains **2 projects, 2 milestones, ~18 tasks (incl. subtasks), 3 DM conversations + 1 self-DM, 1 group channel, 2 project channels, threaded discussions on each, and 6 notes**. Cast:

- **You** (the demo user)
- **Alice Chen** — Product Lead
- **Bob Martinez** — Engineer
- **Carol Park** — Designer
- **Dan O'Connor** — QA

Projects:

- **Website Redesign · demo-<short>** — pre-launch build of the marketing site. Milestone *v1.0 Public Launch*.
- **Q2 Roadmap · demo-<short>** — discovery cycle ending in a Q3 bets proposal. Milestone *Q2 Discovery Sprint*.

---

## 2. Demo flow (target ~6 minutes total)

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

### Act V — Hybrid internal + web (optional, ~30s)

> Only run if `TAVILY_API_KEY` is configured and `web_search` feature access is granted to the demo user (off by default).

**Prompt 11 — `How can I unblock the framer-motion spike using web best practices?`**
- Tools fired: `search_knowledge_base` (pulls the spike task internally) + `search_web` (Tavily) for external CSS-animation guidance.
- Why it shines: the answer cites internal sources AND a real web URL in the same paragraph.

---

### Act VI — Write tools with approval (optional, ~45s)

> Demonstrates that write actions never fire silently — every one shows an Approval card with the proposed arguments.

**Prompt 12 — `Add a comment to the responsive nav task: "Let's add a 320px Storybook story before merging."`**
- Tool fired: `add_comment` (write, gated)
- The agent's stream PAUSES on an `Approval required: add_comment` card showing the proposed `task_id` + `body_text`.
- Click **Approve** → the comment lands on the task. Open the task to verify.
- Click **Reject** → the agent acknowledges and moves on without writing.

**Prompt 13 — `Create a task in Q2 Roadmap: "Send draft proposal to leadership"`**
- Tool fired: `create_task` (write, gated)
- Approval card shows `title`, `project_id`, etc. Approve → task appears in the project's task list.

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

Hybrid web (if Tavily enabled):
  How can I unblock the framer-motion spike using web best practices?

Write (approval-gated):
  Add a comment to the responsive nav task: "..."
  Create a task in Q2 Roadmap: "Send draft proposal to leadership"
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

---

## 6. Why these specific prompts work

The seeder ([demo_seeder.py](../backend_django/origin/services/demo_seeder.py)) intentionally writes overlapping context across DMs / tasks / notes so each prompt has at least 2 sources the agent can cite. Examples baked in:

- Perf budget (`Lighthouse ≥ 95`, `JS ≤ 120KB`) → mentioned in Bob's DM thread AND in the responsive-nav task's body AND in the *v1.0 Public Launch* milestone description.
- "Proactive surfacing vs search" → Alice's DM, the PM thread, the synthesis-methodology task note.
- framer-motion rejection → Bob's DM, the spike task, the GM thread, Carol's DM.

If you change the seeder, also walk through this script and update any prompts whose target content no longer exists. Sample prompts that *don't* work and *should* be edited if you change the content:

- *"What's the perf budget for the marketing site?"* — depends on the Lighthouse-95 / 120KB literals.
- *"Summarize the customer interview signal so far."* — depends on the "12 interviews / 8 themes / Dovetail" details.
- *"Why did we rule out framer-motion?"* — depends on the bundle-size phrasing in Bob's DM.
