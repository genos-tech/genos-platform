# How to Test

All tests run inside Docker containers. Make sure the containers are running via `docker-compose`.

## Django Backend (215 tests)

```bash
docker exec python bash -c "cd /home/django && python manage.py test origin.tests --keepdb -v2"
```

### Test modules

| Module | Coverage |
|---|---|
| `test_views.py` | Auth signup/signin, profile update |
| `test_team_views.py` | Team create, exist, join, members, member info, user profile |
| `test_dm_views.py` | DM create, check existence, ID lookup, history, messages |
| `test_gm_views.py` | GM create, profile, join, history, messages |
| `test_pm_views.py` | PM history, message send, message update (message_id/task_id) |
| `test_task_views.py` | Task CRUD, comments, search, missing param guards |
| `test_project_views.py` | Project create, exist, join, list, tags |
| `test_note_views.py` | Personal note CRUD, meta, favorites, user isolation |
| `test_inbox_views.py` | Inbox create, list, mark read |
| `test_activity_views.py` | Activity CRUD, read status, history, mark all read |

### Running a single test module

```bash
docker exec python bash -c "cd /home/django && python manage.py test origin.tests.test_task_views --keepdb -v2"
```

### Running a single test

```bash
docker exec python bash -c "cd /home/django && python manage.py test origin.tests.test_task_views.TestTaskViews.test_create_task_with_content --keepdb -v2"
```

---

## Flask Backend (60 tests)

```bash
docker exec python bash -c "cd /home/flask && python -m pytest tests/ -v"
```

### Test modules

| Module | Coverage |
|---|---|
| `test_utils.py` | Timestamps, string cleaning, URL sanitization, mention extraction |
| `test_main_handler.py` | `http_request_with_token`, `_sanitize_url`, mutable defaults, error handling |
| `test_socketio_events.py` | Connect/disconnect, heartbeat, `param_error` consistency |

### Running a single test file

```bash
docker exec python bash -c "cd /home/flask && python -m pytest tests/test_main_handler.py -v"
```

---

## Frontend (48 tests)

```bash
docker exec react bash -c "cd /app/weikiy && npx vitest run"
```

### Test files

| File | Coverage |
|---|---|
| `dateUtils.test.ts` | Date formatting and timestamp utilities |
| `downloadUtils.test.ts` | File download with mocked fetch/DOM |
| `api.test.ts` | `nonAuthApi` and `authApi` Axios instance config |
| `services/auth.test.ts` | `signIn`, `signUp` with error handling |
| `services/chat.test.ts` | `loadDMHistory`, `deleteMessage`, `updateReadStatus` |
| `services/task.test.ts` | `loadTeamTasks` |
| `services/note.test.ts` | `loadAllMyNotes` |
| `services/team.test.ts` | `loadMyTeams`, `loadTeamMembers`, `createTeam` |
| `components/AuthGuard.test.tsx` | Redirect logic for unauthenticated users |

### Running in watch mode

```bash
docker exec react bash -c "cd /app/weikiy && npx vitest"
```

### Running a single test file

```bash
docker exec react bash -c "cd /app/weikiy && npx vitest run src/__tests__/services/chat.test.ts"
```

---

## Run All Tests at Once

```bash
docker exec python bash -c "cd /home/django && python manage.py test origin.tests --keepdb -v2" && \
docker exec python bash -c "cd /home/flask && python -m pytest tests/ -v" && \
docker exec react bash -c "cd /app/weikiy && npx vitest run"
```
