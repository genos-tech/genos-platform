// A day of Claude with Genos, filmed in one go for the hero film (hero/film.mjs cuts it): an HTML
// note that also reads well on a phone, a Genos skill and a skill of the team, and at the end the
// Agent activity view of everything Claude did. All real: the sessions, the pages and the rows.
// It has no film of its own: `npm run session -- claude-day`, then `npm run hero`.
import { ask } from "../../terminal/claude.mjs";
import { sleep } from "../../terminal/session.mjs";
import { indexTeam, join, newSession } from "../../terminal/second.mjs";
import { newProject, openWorkspace } from "../../terminal/shoot.mjs";
import { WIDE } from "../../terminal/look.mjs";
import { makeSkill, openSkills } from "./skill.mjs";
import { readActivity, readPage } from "./views.mjs";

const SKILLS = [
    {
        title: "Meeting prep",
        name: "meeting-prep",
        about: "What to know before a call, on one page.",
        steps: ["Find the open tasks and decisions.", "List three questions to ask."],
    },
    {
        title: "Release notes",
        name: "our-release-notes",
        about: "What shipped, in our own words.",
        steps: ["Read what was closed this week.", "One line each, for customers."],
    },
    {
        title: "Client update",
        name: "client-update",
        about: "Where the launch stands, in words for a client.",
        steps: [
            "Read the project.",
            "Say what is done, what is next, and the launch date.",
            "Friendly, under 60 words. No task ids.",
        ],
    },
];

const newestPage = ({ django }) => {
    const printed = django(
        `from origin.models.note.personal_note_models import PersonalNoteMaster
from origin.models.note.task_note_models import TaskNoteMaster
mine = PersonalNoteMaster.objects.order_by("-ts_created_at").first()
task = TaskNoteMaster.objects.order_by("-ts_created_at").first()
if task and (not mine or task.ts_created_at > mine.ts_created_at):
    print(f"NOTE /workspace/notes/task/project/{task.project_id}/task/{task.task_id}/note/{task.note_id}")
else:
    print(f"NOTE /workspace/notes/my/{mine.note_id}")`
    );
    return /NOTE (\S+)/.exec(printed)[1];
};

export default {
    app: WIDE,
    folder: "shop",
    terminal: { rows: 40 },

    async prepare(ctx) {
        const { page } = ctx;
        newProject(ctx, "Billing launch", "BL");
        const dialog = await openSkills(page);
        for (const skill of SKILLS) await makeSkill(page, dialog, skill);
        indexTeam(ctx);
    },

    async perform(ctx, claude) {
        const { page, app } = ctx;
        ctx.data = { screens: {} };
        // What the terminal showed at the end of each request, for the places to ring.
        const keep = (name, session) => (ctx.data.screens[name] = session.screen());
        const fresh = async (work) => {
            const session = await newSession(ctx, claude);
            await work(session);
            join(claude, session);
        };

        // Off the film: the work of the morning, so that the day has more than two rows.
        await ask(claude, "plan", "Plan the billing launch. We go live on January 15.");
        indexTeam(ctx);

        // 1. An HTML note, on a laptop and on a phone.
        await fresh(async (s) => {
            await ask(s, "page", "/genos:html-page Our launch plan as a colorful roadmap");
            keep("page", s);
            const note = newestPage(ctx);
            await readPage(ctx, note, (name) => s.mark(name));
        });

        // 2. A skill that comes with Genos, then one that the team wrote.
        indexTeam(ctx);
        await fresh(async (s) => {
            s.mark("menu");
            await s.type("/genos:", 90);
            await sleep(1800);
            keep("menu", s);
            await ask(s, "catchup", "catchup Launch plan", { ms: 60 });
            keep("catchup", s);

            await openWorkspace(ctx);
            const dialog = await openSkills(page);
            await page.mouse.move(1180, 400);
            await app.point("skill", dialog.getByText("Client update", { exact: true }).first());
            s.mark("skills");
            await app.shot();
            await dialog.getByText("Client update", { exact: true }).first().click();
            await page.waitForTimeout(3500);
            await dialog.getByText("Instructions", { exact: true }).evaluate((e) => e.scrollIntoView({ block: "start" })); // prettier-ignore
            await page.waitForTimeout(1200);
            s.mark("steps");
            await app.shot();
            await ask(s, "own", "Run our client-update skill for the launch");
            keep("own", s);
        });

        // 3. What Claude did today.
        await readActivity(ctx, (name) => claude.mark(name));
    },
};
