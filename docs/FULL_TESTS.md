# Full Frontend Testing Plan

Comprehensive manual debugging/testing checklist for every page and feature in the web application.
Work through each section top-to-bottom. Mark items `[x]` as you verify them.

> **Prerequisites** — Docker containers running (`docker-compose up`), at least **two test users** created, and at least **one team** exists.

---

## 0. Environment & Startup

- [x] App loads at `http://localhost:...` without console errors
- [x] Dark mode renders correctly (toggle via system preference or MUI color scheme)
- [x] Light mode renders correctly
- [x] 404 page renders for unknown routes (e.g. `/nonexistent`)

---

## 1. Sign Up (`/SignUp`)

### 1-1. UI Rendering
- [x] Page renders with "Create Account" title
- [x] Name, Email, Password, Confirm Password fields are visible and required
- [x] "Sign in" link navigates to `/SignIn`
- [x] Footer shows copyright text

### 1-2. Validation
- [x] Submitting with empty fields does nothing (HTML5 required validation)
- [x] Mismatched passwords show "Passwords do not match." error alert
- [x] Invalid email format is rejected by browser validation

### 1-3. Happy Path
- [x] Fill valid name, email, password, confirm password → submit
- [x] On success, redirects to `/` (Sign In page)
- [x] Newly created user can sign in

### 1-4. Error Handling
- [x] Duplicate email returns an error message from API
- [x] Network failure shows meaningful error (disconnect network and submit)

---

## 2. Sign In (`/SignIn` or `/`)

### 2-1. UI Rendering
- [x] Page renders with "Welcome Back" title
- [x] Email and Password fields are visible and required
- [x] "Create an account" link navigates to `/SignUp`
- [x] "Forgot password?" link is present
- [x] "Remember me" checkbox is present

### 2-2. Validation
- [x] Submitting with empty fields does nothing
- [x] Invalid email format is rejected

### 2-3. Happy Path
- [x] Enter valid email + password → submit
- [x] On success, `localStorage` is populated: `isSigningIn`, `userName`, `userId`, `tsJoined`, `role`, `baseCountry`, `customStatus`, `userEmail`, `avatarImgPath`
- [x] Redirects to `/JoinTeam`

### 2-4. Remember Me
- [x] Check "Remember me", sign in → `signInEmail` is stored in `localStorage`
- [x] Revisiting `/SignIn` pre-fills the email field from `localStorage`

### 2-5. Error Handling
- [x] Wrong password shows error alert
- [x] Non-existent email shows error alert
- [x] Network failure shows meaningful error

---

## 3. Auth Guard (Protected Routes)

- [x] Visiting `/Home/*` without signing in → redirects to `/SignIn`
- [x] Visiting `/JoinTeam` without signing in → redirects to `/SignIn`
- [x] After sign-in, `localStorage.isSigningIn === "yes"` → protected routes accessible
- [x] After clearing `localStorage.isSigningIn` → redirected to `/SignIn`

---

## 4. Join Team / Create Team (`/JoinTeam`)

### 4-1. UI Rendering
- [x] "Team Management" title is visible
- [x] "Your Teams" section shows if user has joined teams
- [x] "Search by Team ID" section is visible
- [x] "Create New Team" section is visible
- [x] "Back to Sign In" link works

### 4-2. Your Teams List
- [x] Previously joined teams are listed
- [x] Clicking a team → calls `joinTeam` + `createDMChat` → redirects to `/Home`
- [x] Team name and email are displayed for each team

### 4-3. Search Team by ID
- [x] Enter a valid team ID → click "Search Team" → team info appears in "Team Found!" section
- [x] Team name and email are shown
- [x] "Request to Join" sends a WebSocket `join_team_request` event
- [x] Success message "Has sent a request to join the team!" appears
- [x] "Search Another" button resets the search form
- [x] Enter an invalid/nonexistent team ID → error message shown
- [x] Searching for an already-joined team → "Already joined" error

### 4-4. Create New Team
- [x] Enter a team name → click "Create Team"
- [x] On success, auto-joins the new team and redirects to `/Home`
- [x] Empty team name → button is submittable but API rejects
- [x] Duplicate team name → error shown

### 4-5. WebSocket
- [x] WebSocket connects when accessToken is available
- [x] `join_team_request` event is emitted correctly
- [x] `wsJoinTeamHook` handles responses

---

## 5. Main App Shell (`/Home/*`)

### 5-1. Initial Load
- [x] `InitialLoad` component shows while loading
- [x] After load, main container with `<Routes>` is visible
- [x] Default redirect goes to `/Home/inbox`

### 5-2. App Initialization Hooks
- [x] `useAppInitialization` — returns `accessToken`, `myself`, etc.
- [x] `useWebSocket` — socket connects with correct query params and auth header
- [x] `useProjectTaskManagement` — projects and tasks load for current team
- [x] `useServiceInitialization` — notes, chats, inbox managers initialize
- [x] `webSocketSync` — real-time events are processed

### 5-3. Navigation Sidebar
- [x] Sidebar is visible on all pages (Inbox, Chat, Tasks, Notes)
- [x] Clicking Inbox icon → navigates to `/Home/inbox`
- [x] Clicking Chat icon → navigates to `/Home/chat`
- [x] Clicking Tasks icon → navigates to `/Home/tasks`
- [x] Clicking Notes icon → navigates to `/Home/notes`
- [x] Active service is highlighted in sidebar
- [x] Team dropdown is accessible from sidebar
- [x] User profile avatar is visible and clickable

---

## 6. Inbox (`/Home/inbox/*`)

### 6-1. UI Rendering
- [x] Inbox header renders with title
- [x] Tab header shows "Activities" and "Requests" tabs
- [x] Default route redirects to `/Home/inbox/activities`
- [x] Background gradient decoration renders (dark and light mode)

### 6-2. Activities Tab (`/Home/inbox/activities`)
- [x] Activity inbox items load and display
- [x] Each `InboxBubble` renders with correct content
- [x] Empty state shows "No activities yet" with subtitle
- [x] Scrolling works (Virtuoso list)
- [x] Clicking an activity item navigates to `/Home/inbox/activities/:itemId`
- [x] Activity item with `:itemId` route highlights/selects that item

### 6-3. Requests Tab (`/Home/inbox/requests`)
- [x] Request inbox items load and display
- [x] Unread request count badge shows in tab header
- [x] Empty state shows "No pending requests"
- [x] Request items (team join, project join) render correctly
- [x] Clicking a request item navigates to `/Home/inbox/requests/:itemId`
- [x] Accepting/rejecting requests works and updates the list

### 6-4. Mark Read
- [x] Viewing an inbox item marks it as read
- [x] Unread count decrements after viewing

---

## 7. Chat (`/Home/chat/*`)

### 7-1. Chat Sidebar
- [x] Chat sidebar renders with chat list
- [x] Chat search (`ChatSearch`) — type a keyword → matching chats appear
- [x] Chat list items show avatar, name, last message preview, timestamp
- [x] Pinned chats appear at the top of the list
- [x] Activity section (`ActivityContent`, `ActivityHeader`, `ActivityTypeChips`) is visible and filterable
- [x] Flagged messages section (`chatListItemForFlagMessages`) shows flagged items
- [x] Clicking a chat item selects it and opens the main chat pane
- [x] Chat sidebar dividers separate sections correctly

### 7-2. DM (Direct Message) Chat
- [x] Opening a DM chat loads history (`loadDMHistory`)
- [x] Messages render in `MessageBubble` with correct user name, avatar, timestamp
- [x] Send a text message → message appears in chat
- [x] Receive a message from another user (via WebSocket) → message appears in real-time
- [x] Message read status updates (`updateReadStatus`)
- [x] Scroll to bottom on new message
- [x] Load older messages on scroll up (infinite scroll)

### 7-3. GM (Group Message) Chat
- [x] Create a new GM chat (`ModalCreateGM`) — select members, set name → create
- [x] GM chat loads history (`loadGMHistory`)
- [x] Send and receive messages in GM
- [x] GM profile (`ModalGMProfile`) shows group info and members
- [x] Join an existing GM (`ModalJoinGM`) — search and join
- [x] GM-specific details load via `loadSpecificGM` and `loadGMProfile`

### 7-4. MDM (Multi-DM) Chat
- [x] Create a new MDM chat (`ModalCreateMDM`) — select multiple users
- [x] MDM chat loads history (`loadMDMHistory`)
- [x] Send and receive messages in MDM
- [x] MDM chat group is created (`createMDMChatGroup`)

### 7-5. PM (Project Message) Chat
- [x] PM chat loads history (`loadPMHistory`)
- [x] PM chat shows project-associated messages
- [x] PM message update (`updatePMMessage`) works
- [x] Loading specific PM (`loadSpecificPM`) works

### 7-6. Message Actions
- [x] Edit a message (`BubbleEditButton`) — opens editor, save → message updated
- [x] Delete a message (`BubbleDeleteButton`) — confirm modal (`ModalDeleteMessage`) → message removed
- [x] Reply to a message (`BubbleReplyButton`) → thread opens
- [x] Flag a message (`BubbleFlagButton`) → message flagged, appears in flagged list
- [x] Unflag a message → removed from flagged list
- [x] More menu (`BubbleMoreMenu`) shows all available actions
- [x] Open task from message (`BubbleOpenTaskButton`) → task preview opens
- [x] Message bubble attachment sheet (`BubbleAttachmentSheet`) shows attachments

### 7-7. Thread Chat
- [x] Click reply on a message → thread pane opens (`ThreadChatPane`)
- [x] Thread header (`ThreadChatPaneHeader`) shows original message info
- [x] Thread messages load (`loadSpecificThreadMessages`)
- [x] Send a reply in thread → message appears
- [x] Thread message bubble (`ThreadMessageBubble`) renders correctly
- [x] Thread message edit (`BubbleThreadEditButton`) works
- [x] Thread message more menu (`BubbleThreadMoreMenu`) works
- [x] Delete a thread message (`deleteThreadMessage`)
- [x] Load thread by task ID (`loadSpecificThreadMessagesByTaskId`)

### 7-8. Sub Chat Pane
- [x] Sub chat pane opens when selecting a second chat
- [x] Sub chat header (`SubChatPaneHeader`) shows chat info
- [x] Sub chat panel is resizable via drag handle

### 7-9. Chat Editor
- [x] `ChatEditorSection` renders with rich text editor
- [x] Typing and formatting (bold, italic, etc.) works
- [x] File drag & drop (`handleFileDrop`) — drop a file → upload starts
- [x] Mention a user with `@` → autocomplete appears
- [x] Send message with Enter key

### 7-10. ToDo Pane
- [x] ToDo pane visibility toggles (`isToDoVisible`)
- [x] ToDos load (`loadTodo`)
- [x] Create a new ToDo (`createNewTodo`)
- [x] Update ToDo status (`updateTodo`)
- [x] Incomplete ToDo count badge shows in sidebar

### 7-11. Chat Note Panel
- [x] Open chat note from chat → chat note panel renders
- [x] Chat note content loads and is editable

### 7-12. Task Preview in Chat
- [x] Open task preview from chat → `TaskPreviewPanel` renders
- [x] Task details are shown correctly

### 7-13. Create Task from Chat
- [x] Create task panel opens (`CreateTaskPanel`)
- [x] Fill task details → create → task is created

### 7-14. Chat Routing (`useChatRouting`)
- [x] URL reflects current chat (e.g. `/Home/chat/dm/:id`)
- [x] Direct URL navigation opens the correct chat
- [x] Browser back/forward navigates between chats

### 7-15. Pin Chats
- [x] Pin a chat (`updatePinnedChats`) → appears at top
- [x] Unpin a chat → returns to normal position

### 7-16. Error Handling
- [x] `ErrorSnackbar` shows on API failures
- [x] Disconnected WebSocket → reconnect attempt, user notified

---

## 8. Tasks (`/Home/tasks/*`)

### 8-1. Task Home Layout
- [x] Task sidebar renders (projects list, sprint boards, ongoing items)
- [x] Task home header (`TaskHomeHeader`) renders with controls
- [x] Task home content area loads

### 8-2. Task Sidebar
- [x] `TaskSidebarMain` renders project list
- [x] `OngoingsListItem` shows ongoing projects
- [x] `JoinProjectListItem` shows joinable projects
- [x] `SprintBoardListItem` — click to open sprint board
- [x] `SearchBox` — search for tasks by keyword
- [x] Sidebar items highlight when selected

### 8-3. Project Management
- [x] Create project (`ModalCreateProject`) — enter name, configure privacy → create
- [x] Join project (`ModalJoinProject`) — select project → join
- [x] Delete project (`ModalDeleteProject`) — confirm → project removed
- [x] Project tags load (`loadProjectTags`)
- [x] Project tasks load (`loadProjectTasks`)

### 8-4. Tag Management
- [x] Create tag (`ModalCreateTag`) — enter name, pick color (`TagColorPickerMenu`) → create
- [x] Tags appear in task filter and task form
- [x] Filter tasks by tag (`loadTeamTaskListByTag`)

### 8-5. Task Table View
- [x] `TaskTable` renders with columns: title, status, assignee, priority, due date, tags
- [x] `TaskTableFormat` formats data correctly
- [x] `DraggableTaskTable` — drag rows to reorder
- [x] `DraggableTaskRow` — individual row is draggable
- [x] `TaskFilterMenu` — filter by status, assignee, priority, tag → table updates
- [x] Clicking a task row opens task preview/details

### 8-6. Sprint Board View
- [x] `SprintBoard` renders with columns (To Do, In Progress, Done, etc.)
- [x] `SprintBoardColumn` shows tasks grouped by status
- [x] `SprintBoardCard` — each card shows task title, assignee, priority
- [x] Drag a card between columns → task status updates
- [x] Card click → opens task details

### 8-7. Task Dashboard
- [x] `TaskHomeContent` renders dashboard metrics/summary

### 8-8. Task Creation
- [x] `CreateTaskForm` renders with fields: title, body, assignee, due date, priority, tags, project, attachments
- [x] `TaskTitleBlock` — enter task title
- [x] `TaskCreateBodyBlock` — enter task description (rich text)
- [x] `TaskCreateAttachmentBlock` — attach files
- [x] `TaskCreateFooter` — submit button, cancel button
- [x] `TaskCustomBarBlock` — set priority, assignee, due date, tags
- [x] `TaskDueDateInput` — date picker works
- [x] `ACTeamUsers` autocomplete — select assignee from team members
- [x] Submit → task created, appears in table/board
- [x] Create task with minimum fields (title only) → works
- [x] Create task with all fields → works
- [x] Cancel → form closes without saving

### 8-9. Task Preview / Detail
- [x] `TaskPreview` loads task details (`loadSpecificTask`)
- [x] `TaskMainBlock` shows title, body, status, assignee, priority
- [x] `TaskBodyBlock` renders rich-text task body
- [x] `TaskTabBlock` shows tabs (Comments, Sub-tasks, etc.)
- [x] `TaskSubTasksBlock` — lists child tasks (`loadSpecificChildTasks`)
- [x] `DynamicURLManager` — manages URLs attached to tasks

### 8-10. Task Comments
- [x] `TaskCommentEditorBlock` — type and submit a comment
- [x] `TaskCommentBubble` — comments render with author, timestamp, content
- [x] Load comments (`loadTaskComments`)
- [x] Comment notifications trigger (`taskCommentHooks`)

### 8-11. Task Update
- [x] Edit task inline (`updateTaskFromTable`)
- [x] Update specific task (`sendUpdatedSpecificTask`)
- [x] Autocomplete options update (`updateTaskAutoCompleteOptions`)
- [x] Task update by another user (WebSocket) → UI refreshes (`setIsTaskUpdatedBySomeone`)

### 8-12. Task Deletion
- [x] Delete task (`ModalDeleteTask`) — confirm → task removed from list
- [x] Delete empty/draft task (`deleteEmptyTask`)
- [x] Delete task attachment (`deleteTaskAttachment`)

### 8-13. Task Search
- [x] Search tasks (`loadTaskSearchList`) — type keyword → results appear

### 8-14. Task Routing (`useTaskRouting`)
- [x] URL reflects current project and task
- [x] Direct URL navigation opens correct project/task

---

## 9. Notes (`/Home/notes/*`)

### 9-1. Note Home Layout
- [ ] Note sidebar (`NoteSidebar`) renders with note type tabs
- [ ] Note content area (`NoteContentRenderer`) loads selected note
- [ ] Resize handle between sidebar and content works

### 9-2. My Notes (`currentNoteType === 0`)
- [ ] My notes list loads (`loadAllMyNotes`)
- [ ] Note metadata loads (`loadMyNoteMeta`)
- [ ] Create a new personal note (`createEmptyMyNote`)
- [ ] Note content loads in editor (`loadSpecificNote`)
- [ ] Edit note content → auto-saves (`sendUpdatedMyNote`)
- [ ] Delete note (`ModalDeleteMyNote`) → confirm → note removed
- [ ] `MyNoteMain` component renders correctly

### 9-3. Chat Notes
- [ ] Chat notes list loads (`loadAllChatNotes`)
- [ ] Load notes for specific chat (`loadChatNotesByChatId`)
- [ ] Chat note metadata loads (`loadChatNoteMeta`)
- [ ] Create a new chat note (`createEmptyChatNote`)
- [ ] Edit and save chat note (`sendUpdatedChatNote`)
- [ ] Delete chat note (`ModalDeleteChatNote`)
- [ ] Chat sub-notes load (`loadChatSubNotes`)
- [ ] `ACChatNoteChat` autocomplete selects chat for note

### 9-4. Task Notes
- [ ] Task notes list loads (`loadAllTaskNotes`)
- [ ] Load notes for specific task (`loadTaskNotes`)
- [ ] Task note metadata loads (`loadTaskNoteMeta`)
- [ ] Create a new task note (`createEmptyTaskNote`)
- [ ] Edit and save task note (`sendUpdatedTaskNote`)
- [ ] Delete task note (`ModalDeleteTaskNote`)
- [ ] `TaskNoteHeader` renders with task info
- [ ] `TaskPreviewPanel` in notes — opens task details side panel
- [ ] Task meta loads (`loadTaskMeta`)

### 9-5. Favorite Notes
- [ ] `FavoriteNoteSection` shows favorite notes
- [ ] Toggle favorite on a note (`toggleNoteFavorite`)
- [ ] Check favorite status (`checkNoteFavorite`)
- [ ] Favorite notes metadata loads (`loadFavoriteNotesMeta`)
- [ ] Unfavorite a note → removed from favorites section

### 9-6. Common Note Operations
- [ ] Check if note exists (`checkNoteExists`)
- [ ] Add note via common service (`addNote`)
- [ ] Note renders in both dark and light themes

### 9-7. Note Routing (`useNoteRouting`)
- [ ] URL reflects current note type and note ID
- [ ] Direct URL navigation opens correct note

---

## 10. User Profile (`ModalUserProfile`)

### 10-1. UI Rendering
- [ ] Modal opens with "My Profile" for own profile
- [ ] Modal shows "{username}'s Profile" for other users
- [ ] Avatar displays correctly (image or initial letter)
- [ ] Email, phone, team name, team ID, user ID are displayed
- [ ] Joined date shows correctly (or "N/A")

### 10-2. Profile Image Upload
- [ ] Click edit icon on avatar → file picker opens
- [ ] Select a `.jpg` or `.png` → uploads → avatar updates
- [ ] Image is renamed to `profile.jpg` before upload
- [ ] `localStorage.avatarImgPath` updates after upload

### 10-3. Profile Fields
- [ ] `UserProfileRole` — role is displayed/editable (for own profile)
- [ ] `UserProfileBaseCountry` — country is displayed/editable
- [ ] `UserProfileStatus` — custom status with emoji picker works
- [ ] Emoji picker opens and allows selecting emoji

### 10-4. Send DM Button
- [ ] Click "Send DM" → loads DM ID (`loadDMIdByUserId`) → navigates to chat
- [ ] For own profile, DM goes to self-chat

---

## 11. Team Profile (`ModalTeamProfile`)

### 11-1. UI Rendering
- [ ] Modal opens with "Team Profile - {teamName}"
- [ ] Team avatar displays correctly
- [ ] Team name, team ID, owner name, owner email, created date are shown
- [ ] Member list renders with avatars and status

### 11-2. Team Image Upload (Owner Only)
- [ ] Team owner sees edit icon on team avatar
- [ ] Non-owners do not see the edit icon
- [ ] Upload new team image → team avatar updates

### 11-3. Member Search
- [ ] Type in member search box → list filters by name/email
- [ ] Clear search → full list restored
- [ ] "No members found" message shows for non-matching queries

### 11-4. Member Interaction
- [ ] Click a member → opens their user profile modal
- [ ] `AvatarWithStatus` shows online/offline status

---

## 12. Team Dropdown (`teamDropdown`)

- [ ] Team dropdown renders in sidebar/header
- [ ] Shows current team name
- [ ] Lists all joined teams
- [ ] Switching team → reloads data for new team
- [ ] Create team option opens `ModalCreateTeam`

---

## 13. Create Team Modal (`ModalCreateTeam`)

- [ ] Modal opens with "Create New Team" title
- [ ] Input field for team name
- [ ] Enter key submits the form
- [ ] "Create" button is disabled when name is empty
- [ ] "Cancel" button closes modal without action
- [ ] Submit → team created → team list updates
- [ ] Duplicate team name → error alert shown

---

## 14. Project Profile (`ModalProjectProfile`)

- [ ] Modal opens with project details
- [ ] Project name and metadata display correctly
- [ ] Project members are listed

---

## 15. WebSocket & Real-Time

- [ ] WebSocket connects on app initialization
- [ ] Heartbeat (`heartbeat` event) keeps connection alive
- [ ] `connect` event fires successfully
- [ ] `disconnect` event → reconnection attempts (up to 5)
- [ ] New DM message from another user → appears in real-time
- [ ] New GM/MDM message → appears in real-time
- [ ] Task updated by another user → `setIsTaskUpdatedBySomeone` triggers refresh
- [ ] Task comment added by another user → `setIsTaskCommentUpdated` triggers refresh
- [ ] Inbox item created → appears in inbox in real-time
- [ ] Team join request received → appears in requests tab

---

## 16. Cross-Feature Interactions

### 16-1. Chat → Task
- [ ] Create task from chat message → task created with chat context
- [ ] Open task preview from chat bubble → task details panel opens
- [ ] Thread by task ID loads correctly

### 16-2. Chat → Notes
- [ ] Open chat note from chat → note panel opens
- [ ] Chat note references the correct chat

### 16-3. Tasks → Notes
- [ ] Open task note from task detail → note opens
- [ ] Task preview in notes panel shows task details

### 16-4. Inbox → Chat
- [n/a] Click an inbox activity → navigates to relevant chat/task

### 16-5. Profile → Chat
- [ ] "Send DM" from user profile → opens DM chat with that user

---

## 17. Edge Cases & Error Handling

- [x] Large number of messages (1000+) — scrolling performance is acceptable
- [ ] Large number of tasks (500+) — table/board performance is acceptable
- [x] Rapid tab switching (Inbox → Chat → Tasks → Notes) — no crashes or stale data
- [x] Multiple browser tabs open — no WebSocket conflicts
- [ ] Session expiry (token expired) — redirects to sign-in, shows meaningful message
- [ ] API 500 errors — error snackbar/alert displayed, app does not crash
- [ ] API network timeout — handled gracefully
- [ ] Empty states render correctly for all lists (chats, tasks, notes, inbox)
- [ ] Very long text in messages/task titles — text wraps or truncates properly
- [ ] Special characters in team names, usernames, messages — no XSS or display issues
- [ ] Concurrent edits (two users editing same task) — last-write-wins or conflict shown

---

## 18. Responsive & Theme

- [x] Dark mode: all pages render without broken styles or invisible text
- [x] Light mode: all pages render correctly
- [x] Panel resizing (chat sidebar, sub-chat, thread, notes sidebar) persists after page reload
- [ ] Window resize — layout adapts without overflow or collapse
- [x] Minimum window width — sidebar collapses gracefully

---

## 19. Additianals

- [ ] Switchig teams: data must be freshed after switching team
- [ ] Chat notitioncation: Activity, Mention, etc... all expected
- [ ] Recents Notes: show recently opnened notes in the note sidebar
- [ ] Emoji picker: Emoji picker places proper position

---


## Execution Order (Recommended)

1. **Section 0** — Environment
2. **Section 1–4** — Auth flow (Sign Up → Sign In → Auth Guard → Join/Create Team)
3. **Section 5** — App shell and sidebar navigation
4. **Section 6** — Inbox (simplest authenticated page)
5. **Section 12–13** — Team management (dropdown, create team modal)
6. **Section 10–11** — User and team profiles
7. **Section 7** — Chat (largest feature — work through sub-sections 7-1 to 7-16)
8. **Section 8** — Tasks (second largest — 8-1 to 8-14)
9. **Section 9** — Notes (9-1 to 9-7)
10. **Section 14** — Project profile
11. **Section 15** — WebSocket & real-time (requires two browser sessions)
12. **Section 16** — Cross-feature interactions
13. **Section 17** — Edge cases
14. **Section 18** — Responsive & theme
