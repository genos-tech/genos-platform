// A second Claude Code session in one take: a new session that knows nothing of the first, or a
// teammate's. Both run on the take's clock, so the film can cut from one to the other.
import { cleanClaude, genosToken, set, signedInClaude } from "./claude.mjs";
import { connect } from "./shoot.mjs";

/** Ends `claude` and starts a new session; with a teammate's `token` it is their Claude. */
export async function newSession(ctx, claude, token = genosToken(ctx.set, ctx.cfg.api), options = {}) {
    claude.close();
    claude.close = () => {};
    return signedInClaude(ctx.set, { ...claude.size, clock: ctx.clock, token, ...options });
}

/** Writes the second session behind the first one, as if one terminal had shown both. */
export function join(claude, second) {
    const start = second.events[0][0];
    const before = claude.events.filter(([at]) => at < start);
    claude.events = [...before, [start - 0.001, "\x1bc"], ...second.events];
    Object.assign(claude.marks, second.marks);
    // Read before it closes: Claude Code clears its screen when it ends.
    const last = second.history();
    claude.history = () => last;
    second.close();
}

/** Fills the search index with the team's work, with Genos's own indexer. In production a job does
 * this every few minutes; here it runs between the two sessions. */
export function indexTeam({ django }) {
    const printed = django(
        `from django.core.management import call_command
from origin.models.common.team_models import TeamMaster
call_command("opensearch_reindex", team_id=str(TeamMaster.objects.get(owner_id=USER).team_id))
print("INDEXED")`,
    );
    if (!/INDEXED/.test(printed)) throw new Error(`The index was not filled:\n${printed}`);
}

/** The address of the newest decision note that this visitor's Claude wrote, on a task or not. */
export function decisionNote({ django }) {
    const printed = django(
        `from origin.models.note.task_note_models import TaskNoteMaster
from origin.models.note.personal_note_models import PersonalNoteMaster
note = TaskNoteMaster.objects.filter(title__istartswith="Decision", title__icontains="billing").order_by("-note_id").first()
if note:
    print(f"NOTE /workspace/notes/task/project/{note.project_id}/task/{note.task_id}/note/{note.note_id}")
else:
    note = PersonalNoteMaster.objects.filter(title__istartswith="Decision").order_by("-note_id").first()
    print(f"NOTE /workspace/notes/my/{note.note_id}")`,
    );
    const found = /NOTE (\S+)/.exec(printed);
    if (!found) throw new Error("Claude saved no decision note");
    return found[1];
}

/** Where the terminal shows `text` on its last screen, in film set px, when it stands at `place`
 * (from `alone` or `left`): [x, y, width, height]. */
export function onTerminal({ lines, terminal: { cols, rows } }, text, [x, y, scale]) {
    const screen = lines.slice(-rows);
    const row = screen.findIndex((line) => line.includes(text));
    if (row < 0) throw new Error(`Not in the terminal: ${text}`);
    // The sizes of terminal/stage.html: its font, and the space around the lines.
    const [letter, line, top, side, bottom] = [7.8, 20.675, 34, 18, 16];
    const left = side + screen[row].indexOf(text) * letter - (cols * letter + 2 * side) / 2;
    const above = top + row * line - (top + rows * line + bottom) / 2;
    return [x + left * scale, y + above * scale, text.length * letter * scale, line * scale];
}

/**
 * A second connection of the same demo visitor to Genos, signed in through the approval page as
 * Claude Code does, off camera and without AI. Two sessions of one connection are one session to
 * Genos (Claude Code sends no session id), so a second window needs a connection of its own.
 * Returns its token for `newSession`.
 */
export async function otherConnection(ctx, claude) {
    const other = set(ctx.cfg.api);
    const clean = cleanClaude(other, { ...claude.size, clock: ctx.clock });
    try {
        await clean.quiet(2000, 20);
        await connect(ctx, clean, { again: true, folders: other });
        return genosToken(other, ctx.cfg.api);
    } finally {
        clean.close();
        // Claude Code may still write to its home as it ends.
        await new Promise((r) => setTimeout(r, 2000));
        try {
            other.remove();
        } catch {
            /* a temporary folder: the system clears it */
        }
    }
}
