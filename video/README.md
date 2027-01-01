# Product video clips

Films the real Genos app on demo data and renders a short clip from it. One scene file, one command.

```bash
cd genos-platform/video
npm run setup                # once: pinned packages and Playwright's Chrome
npm run clip -- line-map     # about 6 minutes; the first run also builds images
```

It starts a local stack, signs in to a fresh demo workspace, photographs every frame of the scene,
renders, and takes the stack down. The result is in `video/out/<scene>/` (gitignored):

| File                        | What it is                                                  |
| --------------------------- | ----------------------------------------------------------- |
| `<scene>-1080p60.mp4`       | Full export, H.264, silent                                  |
| `<scene>-web.mp4`           | 720p30 web copy, under 1 MB per 10 s (the run fails if not) |
| `<scene>-poster.png`        | The still at the scene's `posterAt`                         |
| `<scene>-contact-sheet.png` | A still every half second, for review                       |

**Needs:** Docker, Node 22 or newer, and checkouts of genos-api, genos-frontend, genos-sockets and
genos-collab beside genos-platform (or point `GENOS_API_DIR`, `GENOS_FRONTEND_DIR`,
`GENOS_SOCKETS_DIR`, `GENOS_COLLAB_DIR` at them, for example at worktrees of `origin/main`). It
films whatever is checked out there, so fetch first. If the frontend has no `node_modules`, the tool
runs `npm ci` there.

## Options

| Option                 | Use                                                                     |
| ---------------------- | ----------------------------------------------------------------------- |
| `--keep-up`            | Leave the containers running for the next take (`--down` stops them)    |
| `--render-only`        | Skip filming: compose and render the last take again (camera, words)    |
| `--rebuild`            | Build the frontend again even if its commit is unchanged                |
| `--ai`                 | Allow a scene with a real Genos AI answer. **Billed**, see below        |
| `VIDEO_PORT_BASE=3480` | Four ports from here. Change it when someone else films on this machine |

## The demo stack and its data

`stack/docker-compose.yml` runs api, sockets, collab, Postgres (in RAM) and Redis; the frontend is
built once and served by the tool.

- **No credentials.** No AI, billing or email key reaches it, so filming costs nothing, and Genos AI
  does not answer there: a scene that needs a real answer films the public demo (below) and runs only
  with `--ai`. Search works only with the search engine that the Claude Code scenes start.
  The filmed browser can reach `localhost` only.
- **No real data.** Every take signs in as a new demo visitor, and the content is the api's demo
  seeder (`origin/services/demo_seeder.py`). Never point the tool at production.
- **Arranging the data:** a scene may bring a `stage.py`, run in the api's Django shell before the
  camera starts (short titles, dates, links). It edits only the local demo database.
- **Dates never age:** the scene's `today` sets the browser's clock, and `stage.py` uses fixed dates
  beside it.

## Filming the public demo

A scene with `public: "https://genosai.dev"` films the public demo instead of the local stack, as
any visitor would: "Try the demo", one sign-in per take (the site allows 10 an hour from one
address), analytics rejected, the real clock, and nothing reachable but that site. No stack starts
and `cam.stage` is not available. It is the way to film a real Genos AI answer without a key
(`scenes/answer-check/`): the run prints how many questions it asked. Keep `out/` and
`.work/<port>/<scene>/` of a good take: `--render-only` changes camera and words from them without
asking again. A new demo builds its content after sign-in, so wait before searching.

## Add a scene

Make `scenes/<name>/scene.mjs` (copy `scenes/line-map/`). It default-exports:

```js
export default {
    length: 10, // seconds of film
    today: "2026-12-14T09:00:00+09:00", // what "today" is inside the app
    posterAt: 3.6,
    // optional: fps (60), window ({width: 1280, height: 720}), locale ("en-US"), timezone

    async record(cam) {
        // Drive the app. cam.page is a signed-in Playwright page.
        cam.stage("stage.py"); // optional data setup, returns what it prints
        await cam.hold(0); // photograph now, shown from 0 s
        await cam.drag(from, to, [1, 3]); // drag and film every frame from 1 s to 3 s
        await cam.hold(4, { fade: 0.3 }); // the next still, faded in
        await cam.type("Plan the launch", [4.5, 6]); // key by key, filmed
        await cam.film([6, 7], () => cam.page.mouse.wheel(0, 8)); // any step, once per frame
        return { spot: await cam.centre(cam.page.getByRole("button", { name: "Undo" })) };
    },

    film(points) {
        // What is drawn over the footage; `points` is what record returned.
        return {
            camera: [
                [0, 640, 360, 1],
                [2, ...points.spot, 1.9],
            ], // [t, x, y, zoom, turn?, tilt?]
            cursor: [
                [0, 520, 420],
                [1, ...points.spot],
            ], // [t, x, y]
            presses: [], // [from, to]: cursor held down
            ripples: [], // click times
            marks: [], // {x, y, width, in, out}: red underline
            rings: [], // {x, y, width, height, in, out}: purple ring around something
            css: "", // extra style, for example `captionBand`
            captions: [{ at: 0.25, out: 1.75, text: "One date *slips.*" }], // *purple* !red!
            end: { at: 7.95, line: "See what one date moves." }, // the purple end card
        };
    },
};
```

Places are page pixels of the 1280x720 window, times are seconds. The camera and cursor hold a value
and ease to the next one. To move the drawn cursor in step with a `drag`, give `cursor` the same two times and places (both
use the same easing). The look (cursor, caption style, end card) is shared: `film/kit.js` and
`film/kit.css`.

`film/look.mjs` helps when the app fills the frame: `captionBand` (captions on a soft white band),
`inside` (keeps the camera in the window), `ring` and `textBox` (where a text is on the page).
`lib/connect.mjs` connects an app through Genos's own approval page, as Claude Code does, without AI.

Film in time order. To click: `hold` the still, click, wait, then `hold` at the click's time.

**How-to clips** (`scenes/howto-*`, the /docs pages) use `lib/howto.mjs`: a `director` whose
`click`, `look`, `point`, `step` and `tag` act on the app and note at once where the cursor, camera
and words go, so `film` is just `howto`. They carry numbered step pills and no end card: a how-to
ends on its result. Shared data setups are in `film-set/`:

- `film-set/search.py` indexes the demo so that the search under the ask box finds it. The stack
  holds no AI key, so the vectors are placeholders and matches come from keywords. A scene that
  needs it sets `process.env.COMPOSE_PROFILES = "search"` to start OpenSearch.
- `film-set/skills.py` gives the visitor three skills for the `/` menu.

`howto-share` signs in as a second company: film it on a fresh stack (`npm run stack:down` first),
or that company's inbox still holds the earlier takes.

**Task graph clips** (`line-map`, `runway`, `workload`, `graph-links`, `all-milestones`,
`working-days`) open the graph with `lib/graph.mjs`, and most start from `scenes/runway/stage.py`.
In the graph, click with `page.mouse.click`: Playwright's own click can wait for ever for an element
there to stand still.

**Limit:** the app's own animations run on the real clock, while a frame takes a variable time to
photograph. So do not film a menu opening or a transition frame by frame: `hold` before and after it
with a `fade`.

## A second person, and words over a busy screen

`lib/mate.mjs` signs a teammate of the demo visitor in on a second page, through the app's own
form (`people/teammates.py` gives the seeded teammates a password in the local database). What
they type then reaches the filmed page as it would for real users: see `scenes/thread-to-task/`
(chat) and `scenes/write-together/` (a shared note). Everything they do is off camera.

A caption with `chip: true` gets a white backing, for when the words would lie on app text; `y`
moves it down or up (1080p px, 690 by default). One accent mark colours one word: write
`*join* *in.*`, not `*join in.*`.

## Claude Code scenes

Scenes with a `perform` show a real Claude Code session beside the app. They are filmed with
another command, and nothing on the terminal is drawn: every byte that Claude Code prints is
recorded, with its time, and played back.

```bash
npm run session -- claude-plan              # film, cut and render (about 6 minutes)
npm run session -- claude-plan --cut-only   # cut and render the recorded session again
```

**This uses AI.** Except for `claude-connect`, a take runs `claude` with the account it is signed in
to on this machine: 4 to 12 calls. `--cut-only` uses none. Every take adds its count to
`.work/<port base>/ai-calls.jsonl`.

- **Only the local stack.** The session loads a fresh copy of the published plugin with one change,
  its address. Your own settings, plugins, claude.ai connectors and memory files stay out, and no
  name or email is on screen. Its transcript moves to `.work/` and leaves your Claude Code history.
- **The Genos rules, as a user has them:** `writeRules(ctx.set, { addons, about })` in `prepare`
  writes the rules of the plugin's own template into the demo project's `CLAUDE.md`.
- **The end-of-turn reminder:** the plugin prints `Stop says: Genos: ...` after a turn that wrote
  to Genos. End each terminal shot before it prints, and check the contact sheet.
- **`clean: true`** runs Claude Code in an empty home with no account, for what needs no AI.
- **Nothing about your account:** the cut stops if the picture would show your plan or how much of
  it you have used, which Claude Code prints for a few seconds. Move that cut a little.
- A session is different every time. Read `.work/<port base>/<scene>/session.txt` after a take, and
  film again if the answer does not show what the words say.

A scene has, beside `film`:

| Part                   | What it does                                                                       |
| ---------------------- | ---------------------------------------------------------------------------------- |
| `prepare(ctx)`         | Arranges the data off camera: `ctx.django(code)`, `newProject`, `openWorkspace`    |
| `perform(ctx, claude)` | The session: `ask(claude, name, text)`, `ctx.app.roll()`, `claude.mark(name)`      |
| `edit(take)`           | `cuts` (film time, session time, speed) and where the two windows stand, over time |

`ctx.app.phone(url, mark, pixels)` films the same page on a phone, scrolled; `phone` in `edit` says
where it stands.

Both windows run on one clock. A cut skips waiting; a cut that goes back in time is refused, so the
film keeps the order in which things happened.

**Two Claude sessions in one take** (`npm run session`, see `scenes/next-session`): `newSession` in
`terminal/second.mjs` starts a fresh Claude Code, or a teammate's with their own token
(`scenes/teammate-finds`), and `join` puts it behind the first. Call `indexTeam` between them: in
production a job fills the search index every few minutes, here nothing does. Filling it is free,
`stack/embed.mjs` stands in for the paid embedding service.

Two Claude Code windows on one connection are **one** session to Genos (Claude Code sends no
session id), so the task chip shows one mark. For two marks, `otherConnection` signs the same demo
visitor in a second time, off camera and without AI, and gives `newSession` that token: see
`scenes/two-agents` (two sessions each write a note on one task; the row shows two marks, the
comments show both notes). The same visitor's own sessions show from reads and writes.

**A new person, or an account of their own.** `newPerson: true` starts on the sign-up page with an
empty home: no settings, no memory file, the plugin installed on camera. `ownHome: true` does the
connection off camera and then films sessions from that home; `account: { name, email, password }`
signs a new account up for it, so the demo workspace's own records do not mix in. Both run `claude`
with the token of this machine's login (it is not written anywhere and cannot be renewed: about an
hour must be left on it), with auto memory off, so a later session knows an earlier one from Genos
only, and with `GENOS_HOOKS=off`, the plugin's own switch for its reminder lines.

**A long take, cut by beats** (`terminal/beats.mjs`): `edit(take)` lists beats, each with what is in
view (terminal, app or words alone), the mark of the session it starts at, its length, its caption,
a click and rings. It says "Sped up" and "Waiting cut" on screen itself. See
`scenes/claude-why` and `scenes/claude-first-steps`. Their sound is added afterwards:

```bash
npm run score -- claude-why ~/inspired.mp3   # <name>-1080p-music.mp4 and <name>-web-music.mp4
```

## The hero film

`hero/film.mjs` cuts 70 seconds, Claude with Genos, from the takes of six scenes, each with its own
timing, on the 2 s beat of the music (120 a minute). Films nothing and uses no AI:

```bash
npm run hero -- ~/inspired.mp3                 # about 8 minutes
npm run hero -- ~/inspired.mp3 --only skills   # one part again, then join
npm run hero -- ~/inspired.mp3 --join-only     # sound, web copies and sheet again
```

It needs the takes of `claude-records`, `who-wrote-what`, `claude-page`, `claude-day`,
`asks-first` and `next-session` in `.work/<port base>/`: film those scenes first (four use Claude, one a Genos AI
question), or copy kept takes there. `--order` with the part names cuts another order into a folder
of its own.

Two scenes have no film of their own. `claude-page` (about 9 AI calls) is a rich HTML note on a laptop
and on a phone: look at its diagram before you keep a take, and set how far the pages move in
`hero/film.mjs`. `claude-day` (about 17) is a Genos skill, a skill of the team, and the Agent Activity
view of what that same Claude did. Result, in `out/hero/`:

| File                     | What it is                                                |
| ------------------------ | --------------------------------------------------------- |
| `hero-1080p60.mp4`       | The film with music and soft clicks, -16 LUFS             |
| `hero-web.mp4`           | The same, 1080p30 and lighter, to play on a click         |
| `hero-loop.mp4`          | 16 s for the top of the home page: muted, under 3 MB      |
| `hero-poster.png`        | The still of the film; `hero-loop-poster.png` of the loop |
| `hero-contact-sheet.png` | A still every second                                      |

The music is not in the repo. "Inspired" by Kevin MacLeod is CC BY 4.0: the end card credits it, and
the credit must also stand under the film and in a YouTube text:
`Music: "Inspired" Kevin MacLeod (incompetech.com), licensed under Creative Commons: By Attribution 4.0, http://creativecommons.org/licenses/by/4.0/`

`badges` in a scene's film name a window (Claude or Genos, with its mark), so that the picture says
who did what without a sentence.

## The main film of the home page: three questions

`hero/three-questions.mjs`, 62 s: three jobs given to Claude, three questions nobody can answer a
week later, then Genos answering the same three. Its silent loop (`loopPart`, 8 s) has words of its own.

```bash
npm run session -- three-questions --shoot-only          # about 5 minutes, about 32 AI calls
npm run session -- three-questions-before --shoot-only   # the first shot, without Genos: 12 calls
npm run hero -- ~/inspired.mp3 --film three-questions    # no AI
```

- **Several Claude Code windows in one take:** a scene puts them in `ctx.windows` by name. Each has
  its own marks, and `windows` in `edit` gives each its cuts and its place (`strip` in
  `terminal/look.mjs` shows a few lines of one). `inside` opens a window in a folder of the project,
  `plain` opens it without Genos.
- The jobs are typed as they are; nothing tells Claude where to ask or to write anything down. The
  take stops when Claude asks in the terminal, when the Inbox does not hold exactly one question,
  when no decision note was written, or when two rows of the list read as the same work. Then film
  again.
- The three jobs must not touch each other. Their folders are apart, each a repository of its own,
  and none speaks of another: a session that finds another job's bug report files it a second time.
- The plugin's hooks stay on, so Claude Code prints the plugin's reminder after a turn that wrote to
  Genos. Every shot shows the lines from the person's own message on, above or below that line.
- `app.resize` photographs the app in a narrower window, so that a card stands large in the film.
- `panels` in a film draws what is not a screen of a product: the three questions and the neglected
  board.

## "One job, from start to finish"

A 53 s film from one take ("I stopped managing my tasks" in posts): an ordinary job given to Claude
Code, the task and its decision note in Genos, the question answered in the Inbox's Agent work tab,
and a new session that reads the answer.
`hero/stopped-managing.mjs` cuts it; `--film` writes it to `out/stopped-managing/`, with the files
`scripts/lp-clips.mjs --film one-job` of genos-frontend reads.

```bash
npm run session -- stopped-managing --shoot-only            # about 6 minutes, about 20 AI calls
npm run hero -- ~/inspired.mp3 --film stopped-managing      # no AI
```

Claude words every take its own way. The scene stops when a take has no open question with choices
or no decision note. Before you cut a new take, read `session.txt`, and set again the terminal rows
and the places in the app in the hero file.

## Cut a screen recording

For an app that cannot be filmed here, such as claude.ai, a person records the screen and a scene
cuts it:

```bash
npm run recording -- claude-one-request ~/take.mov
```

The scene has `shots` instead of `record`: from film time `at`, the recording from `from` to `to`
(no `to`: a still), seen through `view` (`[x, y, width]` in the recording's pixels, always 16:9).
Shots keep the order of the recording. `paint` covers a box on plain background. Give the views so
that browser tabs, the address bar, names and usage lines stay out, then look at every still. The
recording is not in the repo and must not be: it holds what the views leave out. `framed` in
`film/look.mjs` puts the words under the footage.

## Re-film after a UI change

1. Fetch the sibling repos and run `npm run clip -- <scene>`.
2. If it stops, open the `failed.png` it names: usually a button or label the scene looks for moved.
   Fix the locator in `scene.mjs`.
3. Look at the contact sheet. The run prints every request that failed: an error toast in the film
   comes from one of those.
   Places measured in `record` follow the layout by themselves; the fixed
   numbers in `film` (camera frames, where the cursor rests) may need a nudge.
4. Iterate quickly: `--keep-up` while fixing `record`, `--render-only` while fixing `film`.

Every caption is a claim about the product: check it against what the clip shows.

## Parts

Playwright (films), [HyperFrames](https://github.com/heygen-com/hyperframes) (composes; version
pinned in `package.json`, telemetry and update checks off), GSAP (animation; free to use, not open
source), ffmpeg (encodes). `npm test` covers the footage timing and the composition. Upgrade
HyperFrames on purpose, then compare the contact sheets.
