// Claude draws: one request, and a rich HTML note (a diagram, a chart, cards) opens in Genos, then
// the same note on a phone, where the diagram stacks. For the hero film; no film of its own.
import { ask } from "../../terminal/claude.mjs";
import { WIDE } from "../../terminal/look.mjs";
import { indexTeam } from "../../terminal/second.mjs";
import { openWorkspace } from "../../terminal/shoot.mjs";

const REQUEST =
    "/genos:html-page Our launch plan, bold and colorful: a big flow diagram with arrows, a chart, cards. Stacked on a phone.";

/** The address of the note that Claude saved last. */
const newestNote = ({ django }) => {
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

    prepare: (ctx) => indexTeam(ctx),

    async perform(ctx, claude) {
        const { page, app, cfg } = ctx;
        await ask(claude, "page", REQUEST);
        const note = newestNote(ctx);
        const mark = (name) => claude.mark(name);
        await openWorkspace(ctx, note);
        await page.mouse.move(800, 500);
        await page.waitForTimeout(2500);
        mark("note");
        await app.shot();
        await app.scroll(1500);
        mark("noteRead");
        await app.phone(cfg.web + note, mark, 2100);
    },
};
