// The home page's main film (MIP-4202): three ordinary jobs given to three Claude Code windows at
// once. Their tasks fill an empty project, the one question waits in the Inbox, the person answers
// it and says "go on", and a new session says why. Filmed here, cut by hero/three-questions.mjs.
// The windows before Genos are scenes/three-questions-before.
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { textBox } from "../../film/look.mjs";
import { ask, genosToken, signedInClaude, writeRules } from "../../terminal/claude.mjs";
import { indexTeam, newSession } from "../../terminal/second.mjs";
import { newProject, openWorkspace } from "../../terminal/shoot.mjs";

/** Typed as they are: nothing says where to ask or to write anything down. */
export const JOBS = {
    bug: "Fix the sign-up bug",
    launch: "Plan the spring launch",
    suppliers: "Compare three suppliers",
};
/**
 * Each window is open in the folder of its job. The three are apart, as three pieces of work are:
 * side by side, the launch session also read the site's bug report and filed it a second time.
 */
export const FOLDERS = {
    bug: "shop/site",
    launch: "plans/spring-launch",
    suppliers: "buying/boxes",
};
// A click alone is saved as "owner gave no reason", so the person says why as they go on.
const NEXT = "go on. April was too late last year";
const WHY = "Why are we launching in March?";
const MODEL = "sonnet";
// Genos dates a record in UTC. In a time zone ahead of it Claude explains the difference on screen.
const env = { TZ: "UTC" };
const WIDTHS = [600];
const PROJECT = "Fern & Clay";

export const folder = "fern-and-clay";
export const terminal = { cols: 50, rows: 30 };
/** Seconds between two windows: typed one after the other, they work at once. */
export const STAGGER = 1.3;

const git = (cwd, ...args) =>
    execFileSync("git", ["-C", cwd, "-c", "user.name=Sam", "-c", "user.email=sam@example.com", ...args]); // prettier-ignore

/** The shop's three folders, each a repository of its own. */
export function shopFolder(project) {
    fs.cpSync(path.join(import.meta.dirname, "studio"), project, {
        recursive: true,
    });
    for (const name of Object.values(FOLDERS)) {
        const repo = path.join(project, name);
        git(repo, "init", "-q", "-b", "main");
        git(repo, "add", "-A");
        git(repo, "commit", "-qm", "Fern & Clay");
    }
}

/** What Claude wrote, read from the local database. */
const records = ({ django }) =>
    JSON.parse(
        /RECORDS (.*)/.exec(
            django(`import json
from origin.models.task.task_models import TaskMaster, TaskComments
from origin.models.task.task_question_models import TaskQuestion
from origin.models.note.task_note_models import TaskNoteMaster
from origin.models.note.personal_note_models import PersonalNoteMaster
rows = TaskMaster.objects.filter(project__code="FERN").order_by("task_id")
print("RECORDS", json.dumps({
    "tasks": [[t.task_id, t.title, t.status, t.parent_task_id] for t in rows],
    "questions": [[q.task_id, q.question, q.options, q.recommendation, bool(q.answered_at)] for q in TaskQuestion.objects.filter(task__in=rows).order_by("pk")],
    "notes": [[n.note_id, n.task_id, n.title] for n in TaskNoteMaster.objects.filter(project__code="FERN").order_by("note_id")],
    "personal": [[n.note_id, n.title] for n in PersonalNoteMaster.objects.filter(title__istartswith="Decision")],
}, default=str))`),
        )[1],
    );

const COMMON = new Set("a an and the for of to in on or with from new three twelve spring launch collection pots".split(" ")); // prettier-ignore
const words = (title) =>
    new Set((title.toLowerCase().match(/[a-z]+(-[a-z]+)?/g) ?? []).filter((w) => !COMMON.has(w)));
/**
 * Two tasks that a viewer would read as the same work: the list cuts a title after some 35 letters,
 * and two jobs can each file one thing. Returns the first such pair.
 */
export function twins(titles) {
    for (const [i, a] of titles.entries())
        for (const b of titles.slice(i + 1)) {
            const [x, y] = [words(a), words(b)];
            const shared = [...x].filter((w) => y.has(w)).length;
            const sameStart = a.slice(0, 24).toLowerCase() === b.slice(0, 24).toLowerCase();
            if (sameStart || (shared > 1 && shared >= Math.min(x.size, y.size) / 2)) return [a, b];
        }
    return null;
}
const oneRowEach = ({ tasks }) => {
    const pair = twins(tasks.map((t) => t[1]));
    if (pair) throw new Error(`Two rows read as the same work: ${pair.join(" / ")}: film again`);
};

export default {
    folder,
    app: { width: 1200, height: 760 },
    terminal,
    claude: { model: MODEL, inside: FOLDERS.launch, env },

    async prepare(ctx) {
        const { project } = ctx.set;
        shopFolder(project);
        writeRules(ctx.set, {
            addons: ["software work", "planning and reporting (product, project leads, founders)"],
            about: [
                `My main project: ${PROJECT}. New tasks go there unless I say otherwise.`,
                "My work: I run a small shop. Answer in English, in a few short sentences.",
            ],
        });
        ctx.project = newProject(ctx, PROJECT, "FERN");
        // A demo task that an app "worked on" days ago would stand in Agent work beside ours.
        ctx.django(`from origin.models.task.task_models import TaskMaster
TaskMaster.objects.filter(title="Confirm legal sign-off").update(status="Closed")`);
        // The list as its own settings can show it: the title and the status first, no tags, and
        // closed tasks too.
        await ctx.page.evaluate((project) => {
            const hidden = ["tags", "priority", "effortLevel"];
            localStorage.setItem("genos.taskTable.columnPrefs.v1", JSON.stringify({ fields: ["title", "status"], visibility: Object.fromEntries(hidden.map((f) => [f, false])) })); // prettier-ignore
            localStorage.setItem(`taskFilters:table:${project}`, JSON.stringify({ status: ["All"] })); // prettier-ignore
        }, ctx.project);
        await openWorkspace(ctx, `/workspace/tasks/project/${ctx.project}`);
    },

    async perform(ctx, claude) {
        const { page, app, set, clock } = ctx;
        const still = async (name) => {
            await app.shot();
            claude.mark(name);
        };
        const token = genosToken(set, ctx.cfg.api);
        const options = { ...claude.size, clock, token, model: MODEL, env };
        const windows = {
            launch: claude,
            bug: await signedInClaude(set, { ...options, inside: FOLDERS.bug }),
            suppliers: await signedInClaude(set, {
                ...options,
                inside: FOLDERS.suppliers,
            }),
        };
        ctx.windows = windows;

        app.roll();
        await page.waitForTimeout(1000);
        // What the list says, every half second, with the time: the cut finds its moments here.
        const rows = [];
        let watching = true;
        const watch = (async () => {
            while (watching) {
                const text = await page
                    .evaluate(
                        () => document.querySelector("main")?.innerText ?? document.body.innerText,
                    ) // prettier-ignore
                    .catch(() => "");
                if (text !== rows.at(-1)?.[1]) rows.push([clock(), text]);
                await page.waitForTimeout(500);
            }
        })();
        const wait = (ms) => new Promise((r) => setTimeout(r, ms));
        await Promise.all(
            Object.entries(JOBS).map(async ([name, text], i) => {
                await wait(i * STAGGER * 1000);
                await ask(windows[name], name, text, {
                    ms: 50,
                    seconds: 900,
                    inTerminal: false,
                });
                console.log(name, "done at", Math.round(clock()));
            }),
        );
        await page.waitForTimeout(3000);
        await still("list");
        await app.stop();
        watching = false;
        await watch;
        const made = records(ctx);
        ctx.data = { made, rows, project: ctx.project };
        console.log("Records:", JSON.stringify(made, null, 1));
        const open = made.questions.filter((q) => !q[4] && q[2].length);
        if (open.length !== 1) throw new Error(`${open.length} open questions: film again`);
        oneRowEach(made);

        // The Inbox: a connected person lands on Agent work. Photographed at three widths of the
        // window; the cut takes the one that reads best.
        const inbox = page.getByRole("link", { name: /inbox/i }).or(page.getByRole("button", { name: /inbox/i })).first(); // prettier-ignore
        await inbox.click();
        const questions = page.getByTestId("agent-work-questions");
        // The app looks for new questions once a minute, not on opening the Inbox.
        await questions.waitFor({ timeout: 90_000 });
        const march = open[0][2].find((choice) => /March/.test(choice));
        if (!march) throw new Error("No choice says March: film again");
        const option = questions.getByRole("button", { name: march, exact: true });
        const boxOf = async (locator) => {
            const r = await locator.boundingBox();
            return [r.x, r.y, r.width, r.height];
        };
        await page.waitForTimeout(2500);
        for (const width of WIDTHS) {
            await app.resize(width, 760);
            await page.mouse.move(width - 20, 740);
            await page.waitForTimeout(1500);
            app.points[`questions${width}`] = await boxOf(questions);
            await still(`inbox${width}`);
            await app.point(`option${width}`, option);
            await option.hover();
            await page.waitForTimeout(500);
            await still(`choose${width}`);
        }
        await option.click();
        await page.getByText(/^Saved: /).first().waitFor(); // prettier-ignore
        for (const width of WIDTHS) {
            await app.resize(width, 760);
            await page.mouse.move(width - 20, 740);
            await page.waitForTimeout(1500);
            app.points[`saved${width}`] = await textBox(page, "Saved: ");
            await still(`saved${width}`);
        }
        await app.resize(1200, 760);

        // The person's second step: the same window hears that it may go on.
        await ask(claude, "go", NEXT, { ms: 60, seconds: 900, inTerminal: false });
        ctx.data.after = records(ctx);
        console.log("After:", JSON.stringify(ctx.data.after, null, 1));
        oneRowEach(ctx.data.after);

        // A new session, which knows nothing of the others. Genos's own job indexes the work.
        // Their last screens are read first: Claude Code clears its screen when it ends.
        for (const w of Object.values(windows)) {
            const last = w.history();
            w.history = () => last;
            if (w !== claude) w.close();
        }
        indexTeam(ctx);
        const fresh = await newSession(ctx, claude, token, {
            model: MODEL,
            inside: FOLDERS.launch,
            env,
        });
        windows.why = fresh;
        await ask(fresh, "why", WHY, { seconds: 600 });

        // The decision it speaks of, as the person opens it.
        const { notes, personal } = ctx.data.after;
        const note = notes.find((n) => /^Decision/i.test(n[2]) && /launch|March|April/i.test(n[2]));
        if (note)
            await openWorkspace(ctx, `/workspace/notes/task/project/${ctx.project}/task/${note[1]}/note/${note[0]}`); // prettier-ignore
        else if (personal.length) await openWorkspace(ctx, `/workspace/notes/my/${personal[0][0]}`);
        else throw new Error("No decision note: film again");
        for (const width of WIDTHS) {
            await app.resize(width, 760);
            await page.mouse.move(5, 750);
            await page.waitForTimeout(4000);
            app.points[`note${width}`] = await textBox(page, "Decision: ").catch(() => null);
            await still(`note${width}`);
        }
        await app.resize(1200, 760);

        // The list again, as it stands now.
        await openWorkspace(ctx, `/workspace/tasks/project/${ctx.project}`);
        await page.mouse.move(5, 750);
        await page.waitForTimeout(3000);
        await still("end");
        // The launch opened: its own tasks.
        await page.getByRole("button", { name: /expand|sub-?tasks/i }).first().click({ timeout: 5000 }).catch((e) => console.log("No expand button:", e.message.split("\n")[0])); // prettier-ignore
        await page.mouse.move(5, 750);
        await page.waitForTimeout(3000);
        await still("open");
        app.points.titles = await page.evaluate(() => document.body.innerText);
    },
};
