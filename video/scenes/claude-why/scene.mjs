// "Why did we decide that?": a plan changes and the reason is said once in Claude Code; a new
// session, which knows nothing of it, answers with what, why and who; then the Decisions list.
// Real Claude Code sessions, with the plugin and the rules installed as a user installs them.
import { indexTeam, join } from "../../terminal/second.mjs";
import { sleep } from "../../terminal/session.mjs";
import { newProject, openWorkspace } from "../../terminal/shoot.mjs";
import { run, setUp } from "../claude-first-steps/run.mjs";
import { film, edit } from "./film.mjs";

const EARLIER = "We launch billing on January 15, when support is back from the holidays.";
const CHANGE = "We move the billing launch to January 22: the payment provider's review takes one more week."; // prettier-ignore
const ASK = "Why did we move the billing launch?";
const REMINDERS = /rules aren't in your memory|before you finish|Stop hook/i;

const ready = async (claude) => {
    await claude.waitFor(/← for agents|shortcuts|shift\+tab/, 40);
    await claude.quiet(2500, 20);
    return claude;
};
const say = async (claude, name, text, ms = 45) => {
    claude.mark(name);
    await claude.type(text, ms);
    await sleep(600);
    claude.mark(`${name}Sent`);
    claude.press("enter");
    await run(claude, name);
};
const leave = async (claude) => {
    await claude.type("/exit", 40);
    claude.press("enter");
    await sleep(2000);
    claude.close();
    claude.close = () => {};
};

export default {
    length: 66,
    fps: 30,
    posterAt: 2.5,
    ownHome: true,
    // A workspace of its own: the demo's has a launch decision that would mix into the answer.
    account: {
        name: "Sam Rivera",
        email: "sam.rivera@example.com",
        password: "Film-demo-visitor-1",
    },
    app: { width: 1000, height: 700 },
    folder: "shop",
    terminal: { cols: 70, rows: 44 },

    async prepare(ctx) {
        ctx.project = newProject(ctx, "Billing launch", "BL");
        // Off camera: setup (the rules, after a yes) and, in a session of its own, the first plan.
        const setup = await ready(ctx.again());
        await setUp(setup, ctx.set.home, 10);
        await leave(setup);
        const before = await ready(ctx.again());
        await say(before, "before", EARLIER, 10);
        console.log(`--- earlier ---\n${before.screen()}`);
        ctx.earlier = before.history();
        await leave(before);
        indexTeam(ctx);
    },

    async perform(ctx, claude) {
        const { app, page } = ctx;
        await ready(claude);
        claude.mark("start");
        await sleep(1200);
        await say(claude, "change", CHANGE);
        console.log(`--- change ---\n${claude.screen()}`);
        const first = claude.history();
        await leave(claude);
        indexTeam(ctx);

        // The note that Claude wrote.
        const printed = ctx.django(
            `from origin.models.note.task_note_models import TaskNoteMaster
from origin.models.note.personal_note_models import PersonalNoteMaster
from origin.models.note.decision_models import NoteDecision
for d in NoteDecision.objects.all():
    print("ROW", {k: v for k, v in d.__dict__.items() if not k.startswith("_")})
for n in TaskNoteMaster.objects.order_by("-note_id")[:4]:
    print("TASKNOTE", n.note_id, n.project_id, n.task_id, n.title)
for n in PersonalNoteMaster.objects.filter(title__istartswith="Decision").order_by("-note_id")[:4]:
    print("PERSONAL", n.note_id, n.title)`
        );
        console.log(printed);
        ctx.records = printed;

        const second = await ready(ctx.again());
        second.mark("fresh");
        await sleep(1500);
        await say(second, "again", ASK);
        console.log(`--- again ---\n${second.screen()}`);

        // The Decisions list.
        await openWorkspace(ctx, "/workspace/notes/decisions");
        await page.mouse.move(5, 690);
        second.mark("list");
        await app.shot();
        const row = page.getByText(/launch billing on/i).last();
        await app.point("row", row);
        await row.click();
        await page.waitForTimeout(6000);
        await page.mouse.move(5, 690);
        second.mark("opened");
        await app.shot();
        ctx.data = { records: printed, earlier: ctx.earlier };
        join(claude, second);
        const all = `${ctx.earlier}\n${first}\n${claude.history()}`;
        ctx.data.sessions = all;
        if (REMINDERS.test(all))
            throw new Error("A Genos reminder is on screen: film another take");
    },

    edit,
    film,
};
