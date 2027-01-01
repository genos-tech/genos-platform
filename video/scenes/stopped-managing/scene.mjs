// "I stopped managing my tasks" (MIP-4202): an ordinary development job, said without naming Genos.
// The task, the progress and the decision arrive in Genos, the Inbox's Agent work tab shows the one
// thing that needs the person, they answer there, and a new Claude Code session carries on. Two real
// sessions on a small made-up shop (shop/). Filmed here, cut by hero/stopped-managing.mjs.
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { textBox } from "../../film/look.mjs";
import { ask, writeRules } from "../../terminal/claude.mjs";
import { indexTeam, join, newSession } from "../../terminal/second.mjs";
import { newProject, openWorkspace } from "../../terminal/shoot.mjs";

const JOB =
    "Add a CSV export of our orders so the bookkeeper can open it in Excel. I'm leaving the terminal now, so don't ask me here: if something is mine to decide, ask me where I'll see it later.";
const NEXT = "Carry on with the CSV export.";
const MODEL = "sonnet";
const PROJECT = "Shop back office";

const git = (cwd, ...args) =>
    execFileSync("git", ["-C", cwd, "-c", "user.name=Sam", "-c", "user.email=sam@example.com", ...args]); // prettier-ignore

/** What Claude wrote, read from the local database: a take that misses a part is thrown away. */
const records = ({ django }) =>
    JSON.parse(
        /RECORDS (.*)/.exec(
            django(`import json
from origin.models.task.task_models import TaskMaster, TaskComments
from origin.models.task.task_question_models import TaskQuestion
from origin.models.note.task_note_models import TaskNoteMaster
from origin.models.note.personal_note_models import PersonalNoteMaster
task = TaskMaster.objects.filter(project__code="SHOP").order_by("task_id").first()
q = TaskQuestion.objects.filter(task=task).order_by("pk").first() if task else None
print("RECORDS", json.dumps({
    "tasks": TaskMaster.objects.filter(project__code="SHOP").count(),
    "status": task and task.status,
    "comments": TaskComments.objects.filter(task=task).count() if task else 0,
    "question": q and {"options": q.options, "answered": bool(q.answered_at)},
    "decisions": TaskNoteMaster.objects.filter(task=task, title__istartswith="Decision").count() if task else 0,
}))`),
        )[1],
    );

export default {
    folder: "shop",
    app: { width: 1200, height: 760 },
    terminal: { cols: 64, rows: 36 },
    claude: { model: MODEL },

    async prepare(ctx) {
        const { project } = ctx.set;
        fs.cpSync(path.join(import.meta.dirname, "shop"), project, { recursive: true });
        writeRules(ctx.set, {
            addons: ["software work"],
            about: [
                `My main project: ${PROJECT}. New tasks go there unless I say otherwise.`,
                "My work: software. Answer in English.",
            ],
        });
        git(project, "init", "-q", "-b", "main");
        git(project, "add", "-A");
        git(project, "commit", "-qm", "The shop's back office");
        ctx.project = newProject(ctx, PROJECT, "SHOP");
        // A demo task that an app "worked on" days ago would stand in Agent work beside ours.
        ctx.django(`from origin.models.task.task_models import TaskMaster
TaskMaster.objects.filter(title="Confirm legal sign-off").update(status="Closed")`);
        await openWorkspace(ctx, `/workspace/tasks/project/${ctx.project}`);
    },

    async perform(ctx, claude) {
        const { page, app } = ctx;
        const still = async (name) => {
            await app.shot();
            claude.mark(name);
        };
        app.roll();
        // The project's list is open in Genos: the task arrives by itself.
        const arrives = page
            .getByText("SHOP-1", { exact: true })
            .first()
            .waitFor({ timeout: 600_000 })
            .then(
                () => claude.mark("landed"),
                (error) => error,
            );
        const waits = page
            .getByText("Pending", { exact: true })
            .first()
            .waitFor({ timeout: 600_000 })
            .then(
                () => claude.mark("pending"),
                () => {},
            );
        await ask(claude, "ask", JOB, { ms: 30, seconds: 600 });
        const missed = await arrives;
        if (missed) throw new Error("No task arrived: film again");
        await waits;
        await page.waitForTimeout(3000);
        await app.stop();
        const made = records(ctx);
        console.log("Records:", JSON.stringify(made));
        if (!made.question?.options?.length || made.question.answered)
            throw new Error("Claude left no open question with options: film again");
        if (!made.decisions) throw new Error("Claude wrote no decision note: film again");

        // The task: what was done.
        await app.point("row", page.getByText("SHOP-1", { exact: true }).first());
        await still("list");
        await page.getByText("SHOP-1", { exact: true }).first().click();
        await page.waitForTimeout(5000);
        await page.mouse.move(5, 750);
        await still("task");
        const comments = page.getByRole("tab", { name: /^Comments/ }).last();
        const tab = await comments.boundingBox();
        await page.mouse.move(900, 500);
        claude.mark("scroll");
        await app.scroll(Math.max(tab.y - 60, 0), { step: 12 });
        await page.mouse.move(5, 750);
        await page.waitForTimeout(1500);
        await still("comments");
        // The comment from its start: what was done, and what is left.
        await page.mouse.move(900, 500);
        await page.mouse.wheel(0, -6000);
        await page.waitForTimeout(1500);
        await page.mouse.move(5, 750);
        await page.waitForTimeout(500);
        await still("commentTop");

        // The decision note, as the person opens it.
        await app.point("notesTab", page.getByRole("tab", { name: /^Notes/ }).last());
        await page
            .getByRole("tab", { name: /^Notes/ })
            .last()
            .click();
        await page.waitForTimeout(2000);
        const note = page.getByRole("tabpanel").last().getByText(/^Decision$/).first(); // prettier-ignore
        await app.point("noteRow", note);
        await page.mouse.move(5, 750);
        await still("notes");
        await note.click();
        await page.waitForTimeout(6000);
        await page.mouse.move(5, 750);
        await page.waitForTimeout(800);
        await still("note");

        // The Inbox: a connected person lands on Agent work.
        const inbox = page.getByRole("link", { name: /inbox/i }).or(page.getByRole("button", { name: /inbox/i })).first(); // prettier-ignore
        await app.point("inboxNav", inbox);
        await inbox.click();
        await page.getByTestId("agent-work-questions").waitFor();
        await page.mouse.move(700, 700);
        await page.waitForTimeout(2500);
        await still("inbox");
        const option = page
            .getByTestId("agent-work-questions")
            .getByRole("button", { name: made.question.options[0], exact: true });
        await app.point("option", option);
        const questions = await page.getByTestId("agent-work-questions").boundingBox();
        app.points.questions = [questions.x, questions.y, questions.width, questions.height];
        await option.hover();
        await page.waitForTimeout(500);
        await still("choose");
        await option.click();
        await page
            .getByText(/^Saved: /)
            .first()
            .waitFor();
        await page.mouse.move(700, 700);
        await page.waitForTimeout(1500);
        app.points.saved = await textBox(page, "Saved: ");
        await still("saved");

        // A new session, which knows nothing of the first. Genos's own job indexes the team's work.
        indexTeam(ctx);
        const second = await newSession(ctx, claude, undefined, { model: MODEL });
        await ask(second, "again", NEXT, { seconds: 600 });
        join(claude, second);
        await openWorkspace(ctx, "/workspace/inbox");
        await page.mouse.move(700, 700);
        await page.waitForTimeout(3000);
        await still("after");
        console.log("Records after:", JSON.stringify(records(ctx)));
        ctx.data = { made };
    },
};
