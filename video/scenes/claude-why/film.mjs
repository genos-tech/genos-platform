// The edit of "Why did we decide that?": the change, the new session's answer with what, why and
// who ringed, then the Decisions list.
import { END_CARD, storyboard } from "../../terminal/beats.mjs";
import { onStage } from "../../terminal/cut.mjs";
import { css } from "../../terminal/look.mjs";
import { onTerminal } from "../../terminal/second.mjs";

const APP = { width: 1000, height: 700 };
const LIST = ["app", 625, 170, 1.7];
const NOTE = ["app", 625, 275, 1.7];
const term = (to) => ["term", 1.95, to];
/** A circle on the words `text` of the last screen. */
const on = (text) => (take, _app, place) => {
    const [x, y, width, height] = onTerminal(take, text, place);
    return [{ x: x - 8, y, width: width + 16, height }];
};
/** A circle on the replaced line of the opened decision, which stands at this place of the app. */
const replaced = (_take, place) => {
    const [x, y] = onStage([326, 292], place, APP);
    return [{ x, y, width: 660 * place[2], height: 62 * place[2], after: 0.6 }];
};
const answer = (cap, len, ...texts) => ({
    len,
    view: term(18),
    rate: 0,
    cap,
    rings: (take, app, place) => texts.flatMap((t) => on(t)(take, app, place)),
});

export const edit = (take) =>
    storyboard(
        take,
        { app: APP, css, end: { ...END_CARD, credit: `Demo data. ${END_CARD.credit}` } },
        [
            { len: 3.5, view: ["title", "Why did we decide that?", "Claude Code with the Genos plugin"] }, // prettier-ignore
            { len: 5.5, mark: "change", until: "changeSent", view: term(43), cap: "A plan changes. You say why, once." }, // prettier-ignore
            { len: 7, mark: "changeSent", until: "changeDone", view: term(18), cap: "Claude saves it as a decision in Genos." }, // prettier-ignore
            { len: 4.5, view: term(22), rate: 0, cap: "The old date is marked as replaced." }, // prettier-ignore
            { len: 3, mark: "fresh", until: "again", view: term(13), cap: "A new session. It knows nothing of that one." }, // prettier-ignore
            { len: 3.5, mark: "again", until: "againSent", view: term(43), cap: "Ask why." },
            { len: 3, mark: "againSent", until: "againDone", view: term(18), cap: "" },
            answer("What: January 15 became January 22.", 4.5, "from 2027-01-15 to 2027-01-22"),
            answer(
                "Why: one more week of payment review.",
                5,
                "payment provider's review takes one more week"
            ),
            answer("Who: the owner. When: January 1.", 4.5, "decided by the owner on 2027-01-01"),
            { len: 5, mark: "list", view: LIST, rate: 0, cap: "Decisions also stand in one list.", click: "row" }, // prettier-ignore
            { len: 7, mark: "opened", view: NOTE, rate: 0, cap: "What it replaced stays on record.", rings: replaced }, // prettier-ignore
            { len: 4.5, view: ["title", "You still say why.", "A reason nobody says is not saved."], cap: "" }, // prettier-ignore
        ]
    );
export const film = (points) => points.film;
