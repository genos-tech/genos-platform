# Task ↔ Google Calendar Event Linkage — Implementation Plan

Forward-looking plan. Builds on the Google Calendar CRUD shipped in [`.claude/plans/another-question-i-want-vivid-gray.md`](../.claude/plans/another-question-i-want-vivid-gray.md). Lets a user schedule a meeting (or a focused-work block) directly from a task, with the calendar event linked back to the task for context.

Estimated effort: ~3-5 days.

---

## 1. Problem and goal

Tasks today carry a deadline date but nothing actually puts the deadline on the user's calendar. Engineers route their time through Google Calendar — having to manually create a meeting/block for every important task is friction that kills the integration. We want:

- A "Schedule" button on each task that opens a pre-filled new-event modal — title from the task, default time-window based on the task deadline, the user can edit before submitting.
- After submit, the event is created in Google Calendar AND the event ID is saved on the task so the task knows it owns this calendar entry.
- If the linked event already exists, the button becomes "View on Calendar" + an option to update or unlink.
- Unlinking removes the link in our DB but does NOT delete the event from Google (the user might still want it on their calendar).

Non-goals (deferred):

- **Two-way deadline sync.** If the user changes the deadline on the task or on the event, we don't auto-propagate. Two-way sync is its own multi-week project (conflict resolution, polling vs webhooks, etc.). MVP: one-way "create from task".
- **Multiple events per task.** Singular link. If a user wants to schedule a follow-up, they create a new event manually — not unusual.
- **Inviting other task assignees** as attendees. Calendar API supports it, but we don't yet have a notion of "this assignee's email I can put on a Calendar invite without confirmation" — most internal users are addressed via our `user_id`, not their personal Gmail. Skip until cross-user email visibility is figured out.
- **Email-primary or GitHub-primary users.** Same as Calendar Tab today — they have to connect Google first.

## 2. Architecture decisions

- **Single column on `TaskMaster`** — `linked_calendar_event_id` (CharField, nullable, max_length=128 — Google event IDs are ~26 chars but spec-wise variable). Optionally store `linked_calendar_id` (defaults `"primary"`).
- **No DB-side validation of the event ID** — Google's event IDs are opaque strings; we trust whatever the Create API returned.
- **Backend reuses the existing Calendar pass-through endpoints.** Frontend uses [`features/integrations/services/calendar.ts`](../frontend/weikiy/src/features/integrations/services/calendar.ts) to create / update / fetch. No new backend code beyond the column + serializer field.
- **Where the "Schedule" button lives** — same metadata band as the upcoming PR section from the [Task ↔ PR plan](./17_task_pr_linkage_implementation.md). Both integrations share that real estate.
- **Time defaults** — if the task has a deadline date but no time, default to a 30-minute block at the start of business hours on the deadline day (configurable via a small util). If the deadline is in the past, default to "tomorrow 09:00". If no deadline at all, default to "now + 1h, 30 min long".

## 3. Backend changes

### 3.1 New columns — [`origin/models/task/task_models.py`](../backend_django/origin/models/task/task_models.py)

```python
linked_calendar_event_id = models.CharField(max_length=128, null=True, blank=True)
linked_calendar_id = models.CharField(max_length=128, null=True, blank=True)
# null/empty linked_calendar_id implies "primary"
```

Migration `0102_task_linked_calendar_event.py`.

### 3.2 Serializer

Add both fields to the task serializer's `Meta.fields`. Both are nullable strings; no special validation needed (we never construct URLs from these without prefixing the Calendar API base).

### 3.3 No new endpoints

The Calendar endpoints at [`origin/views/common/calendar_views.py`](../backend_django/origin/views/common/calendar_views.py) cover everything:

- `POST /api/v2/calendar/events/` — used to create the event on "Schedule" submit.
- `PATCH /api/v2/calendar/events/<event_id>/` — used to edit the linked event from the task.
- `GET /api/v2/calendar/events/?from=...&to=...` — not needed; we read individual events via:
- `GET /api/v2/calendar/events/<event_id>/` — **wait, this doesn't exist yet.** See §3.4.
- `DELETE /api/v2/calendar/events/<event_id>/` — not used by this flow (unlink ≠ delete).

### 3.4 New endpoint — single-event read

We need to fetch one specific event by ID to show its current title/time on the task. The existing list endpoint takes a date range; that's wasteful for a single-event read. Add:

```
GET /api/v2/calendar/events/<event_id>/?calendar_id=primary
```

In `CalendarEventDetailView`, add a `get` method alongside the existing `patch` and `delete`. Same pass-through pattern: token via `get_valid_access_token`, hit `/calendars/{calendar_id}/events/{event_id}`, return JSON.

If Google returns 404 (event deleted on their side), surface as `{detail: "event_deleted_upstream"}` so the frontend can offer "unlink".

## 4. Frontend changes

### 4.1 Time-defaults helper — new `frontend/weikiy/src/features/tasks/utils/scheduleDefaults.ts`

Pure function `defaultEventTimes(task: TaskProps) → {start: Date, end: Date}` covering the three deadline cases from §2.

### 4.2 New component — `TaskScheduleSection.tsx`

Lives in [`features/tasks/components/contents/`](../frontend/weikiy/src/features/tasks/components/contents/). Three states keyed off `task.linked_calendar_event_id`:

**State A — not linked yet**:

- "Schedule on Calendar" button. Opens the event modal pre-filled with task title and default times.
- If Google isn't connected: "Connect Google" affordance instead, mirroring the GitHub pattern.

**State B — linked, event exists upstream**:

- Show: event title (truncated, click opens `htmlLink` in new tab), formatted start time, "Edit" and "Unlink" buttons.
- Edit reopens the same modal pre-filled from the fetched event payload.
- Unlink: clears the columns on the task; the event stays on Google Calendar.

**State C — linked, event deleted upstream** (404 from `event_deleted_upstream`):

- Show: "The linked event was deleted on Google Calendar." with "Unlink" (clears our column) and "Re-schedule" (jumps to State A flow).

### 4.3 Event modal — reuse the Calendar tab's modal, lifted out

The new-event modal in [`IntegrationsHome.tsx`](../frontend/weikiy/src/features/integrations/IntegrationsHome.tsx)'s `CalendarTab` is currently inline. Extract it into `frontend/weikiy/src/features/integrations/components/CalendarEventModal.tsx`:

```tsx
interface Props {
    accessToken: string;
    open: boolean;
    onClose: () => void;
    initial?: {summary?: string; start?: string; end?: string; description?: string; calendar_id?: string};
    editingEventId?: string;        // when set, modal patches instead of creates
    onSaved?: (event: CalendarEvent) => void;
}
```

`onSaved` is the hook for task-side wiring: the parent receives the `event.id`, saves it to the task's `linked_calendar_event_id`, refreshes the section.

### 4.4 Wire into the task detail view

In [`TaskPreview.tsx`](../frontend/weikiy/src/features/tasks/components/contents/TaskPreview.tsx), add `TaskScheduleSection` alongside the other metadata sections (next to the future "Linked PR" block from [17_task_pr_linkage_implementation.md](./17_task_pr_linkage_implementation.md)).

### 4.5 Service additions

In [`features/integrations/services/calendar.ts`](../frontend/weikiy/src/features/integrations/services/calendar.ts):

```ts
export const getEvent = async (
    accessToken: string,
    eventId: string,
    opts?: {calendarId?: string},
    setErrorMessage?: (m: string) => void,
): Promise<CalendarEvent | "google_not_connected" | "event_deleted_upstream" | null>;
```

The "deleted upstream" signal is the discriminator State C keys off.

### 4.6 Saving back to the task

Tasks already have an update endpoint. After the modal's `onSaved` fires, call the existing task PATCH with `{linked_calendar_event_id, linked_calendar_id}`.

### 4.7 i18n

Add `t.tasks.schedule.{header, scheduleButton, editButton, unlinkButton, connectPrompt, deletedUpstream, defaultEventTitle}` and so on. Reuse the existing modal labels from `t.admin.auth.integrations.calendar` where possible (don't duplicate "Title"/"Start"/"End" strings).

## 5. UX details

- **What if the user disconnects Google after linking?** The Schedule section enters a "Connect Google to manage this event" state. Once they reconnect, the section recovers — the event ID is still valid, the fetch resumes working.
- **Edit-in-modal then submit** patches the upstream event. We do NOT re-fetch the event between open and submit, so if someone else (or the user on another device) modifies the event while the modal is open, the submit overwrites it. Acceptable for v1; calendar events are usually single-author.
- **Time-zone handling** — Google returns `dateTime` in RFC3339 with offset; convert to local for display, send back to Google in the user's local zone. The Calendar tab modal already does this — reuse the same logic in the lifted modal.

## 6. Out of scope (deferred)

- **Two-way sync.** If the user moves the event on Google Calendar, we don't reflect that on the task. Polling on task open would refresh, but propagating event → task deadline is a product decision (does the task deadline follow the event? what if there are multiple linked events historically?).
- **Recurring events.** Create a single-instance event for now. Recurring events have a thicker model (master vs instance IDs) that's not worth bringing in.
- **Multi-attendee invites** — see §1.
- **Event removal on task delete.** When a task is deleted, the linked event stays on Google. We could cascade-delete, but that surprises the user. Document the behavior and revisit if users ask for the cascade.

## 7. Verification

1. Apply migration `0102`.
2. Connect Google from `/workspace/integrations`.
3. Open a task with a deadline → see "Schedule on Calendar" button in the new section.
4. Click → modal opens with the task title and a default time-window centered around the deadline.
5. Submit → event appears on the user's primary Google Calendar (verify in Google web UI) → modal closes → task section flips to State B showing the event.
6. Click "Edit" → modal opens with the upstream event's current title/times → change the title → submit → upstream event updates.
7. Delete the event on Google Calendar web UI → reload the task → section enters State C ("deleted upstream") → "Unlink" clears the columns.
8. Disconnect Google → reload the task → section shows "Connect Google" prompt; the link DB columns stay (so reconnecting brings the linkage back).
9. Open a task with no deadline → "Schedule" defaults to "now + 1h, 30 min long".
10. Open a task with a past-deadline → defaults to tomorrow 09:00.

## 8. Notes for the implementer

- The lifted `CalendarEventModal` should be the SINGLE event-modal in the app. Both the integrations-page Calendar tab and the task Schedule section consume it. Don't fork.
- Keep `defaultEventTimes` pure and side-effect-free. It's the kind of helper that ends up unit-tested when somebody finally writes a tests folder for `features/tasks/utils/`.
- The new `getEvent` service method needs a corresponding `GET` handler on `CalendarEventDetailView` (only `patch` and `delete` exist today). Don't forget the route doesn't change — same path, just adding the method.
- For consistency, the Calendar tab on the integrations page could grow a "Linked from task" badge on event rows it owns. Easy lookup: `Task.objects.filter(linked_calendar_event_id=event_id).first()`. Add as a polish follow-up.
