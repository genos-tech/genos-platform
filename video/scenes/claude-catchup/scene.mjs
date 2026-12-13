// Catch up in the terminal: /genos:catchup, the answer, then the first task it names, in Genos.
// A real Claude Code session: its answer is different in every take.
import { ask } from "../../terminal/claude.mjs";
import { APP, AWAY, alone, css, left, lineOf, off, placed, still } from "../../terminal/look.mjs";

const T = { answer: 2.2, app: 6.2, end: 10 };
const ROWS = 60;
const VIEW = 13; // the answer's lines in view, from its first one
// The open task fills the right half: its title, then its due date.
const TASK = placed(APP, [486, 16], [640, 14], 1.55);
const DUE = placed(APP, [486, 306], [640, 14], 1.55);

export default {
    length: 11.5,
    posterAt: 4.5,
    app: APP,
    terminal: { rows: ROWS },

    prepare({ django }) {
        // One task is late and one is due today, so the morning has something to say.
        django(`from datetime import timedelta
from django.core.cache import cache
from django.utils import timezone
from origin.models.task.task_models import TaskMaster
today = timezone.localdate()
mine = TaskMaster.objects.filter(assignee_id=USER, project__project_name="Launch plan")
assert mine.filter(title="Draft the announcement").update(due_date=today - timedelta(days=1)) == 1
assert mine.filter(title="Prepare the demo script").update(due_date=today) == 1
cache.clear()`);
    },

    async perform(ctx, claude) {
        await ask(claude, "ask", "/genos:catchup Launch plan", { ms: 60 });
        // The first task that the answer links.
        const task = /task:(\d+)/.exec(claude.events.map(([, d]) => d).join(""))?.[1];
        if (!task) throw new Error("The answer links no task");
        const printed = ctx.django(`from origin.models.task.task_models import TaskMaster
print("PROJECT", TaskMaster.objects.get(pk=${task}).project_id)`);
        const project = /PROJECT (\d+)/.exec(printed)[1];
        await ctx.page.goto(`${ctx.cfg.web}/workspace/tasks/project/${project}/task/${task}`);
        await ctx.page.waitForTimeout(7000);
        claude.mark("open");
        await ctx.app.shot();
    },

    edit(take) {
        const m = take.marks;
        const top = lineOf(take, /^ +Needs you/) - 1;
        const answer = (from) => alone(ROWS, from + VIEW);
        return {
            front: "terminal",
            cuts: [
                [0, m.ask, 1],
                [T.answer, m.askDone, 1],
                [T.app - 0.35, m.open + 1, 1],
            ],
            terminal: [
                [T.answer - 0.02, ...alone(ROWS)],
                [T.answer, ...answer(top)],
                [T.answer + 1.6, ...answer(top)],
                [T.app - 1, ...answer(top + 10)],
                [T.app - 0.3, ...answer(top + 10)],
                [T.app + 0.4, ...left(ROWS, top + 25)],
            ],
            app: [
                [T.app - 0.3, ...off(TASK)],
                [T.app + 0.4, ...TASK],
                [T.app + 1.4, ...TASK],
                [T.app + 2.3, ...DUE],
            ],
        };
    },

    film() {
        return {
            css,
            camera: still,
            cursor: [[0, ...AWAY]],
            captions: [
                { at: 0.2, out: T.answer - 0.1, text: "Ask in *Claude* *Code.*" },
                { at: T.answer + 0.15, out: T.app - 0.2, text: "Today, on *one* *screen.*" },
                { at: T.app + 0.05, text: "It comes from *Genos.*" },
            ],
            end: { at: T.end, line: "Start the day knowing." },
        };
    },
};
