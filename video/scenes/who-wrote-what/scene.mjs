// Who wrote what: a task's Activity, where Claude's lines carry Claude's mark and yours do not.
// Times are seconds on the finished film, places are page px of the 1280x720 window.
import { captionBand, inside, ring } from "../../film/look.mjs";

const T = { open: 1.75, claude: 3.1, you: 5.3, end: 7.6 };
const PANEL = 978; // the middle of the task panel

export default {
    length: 9.4,
    // The demo's rows are some days old, counted from the day of the take.
    today: new Date().toISOString(),
    posterAt: 4.6,

    async record(cam) {
        const { page } = cam;
        const staged = cam.stage("stage.py");
        const [, project, task] = /TASK (\d+) (\d+)/.exec(staged) ?? [];
        if (!task) throw new Error(`stage.py failed:\n${staged}`);
        await page.goto(`${cam.web}/workspace/tasks/project/${project}/task/${task}`);
        await page.waitForTimeout(6000);
        await page.mouse.move(PANEL, 400);
        await page.mouse.wheel(0, 5000);
        await page.waitForTimeout(1200);
        const tab = (name) => page.getByRole("tab", { name }).last();
        const top = async (name) => (await tab(name).boundingBox()).y;
        // The two tabs are of different height: scroll so that the tab bar stays where it is.
        await tab("Activity").click();
        await page.waitForTimeout(1200);
        const bar = await top("Activity");
        await tab("Comments").click();
        await page.waitForTimeout(1200);
        await page.mouse.move(PANEL, 300);
        await page.mouse.wheel(0, (await top("Comments")) - bar);
        await page.waitForTimeout(900);
        await page.mouse.move(400, 600);
        await page.waitForTimeout(900);

        const activity = await cam.centre(tab("Activity"));
        await cam.hold(0);
        await tab("Activity").click();
        await page.mouse.move(400, 600);
        await page.waitForTimeout(1500);
        await cam.hold(T.open, { fade: 0.25 });

        // Every row: its box, and the box of the Claude mark when it has one.
        const rows = await page.evaluate(() => {
            const box = (e) => {
                const r = e.getBoundingClientRect();
                return [r.x, r.y, r.width, r.height];
            };
            return [...document.querySelectorAll("p, span, div")]
                .filter((e) => /^Sam Taylor\s*(posted|changed|created)/.test(e.textContent))
                .filter(
                    (e) =>
                        ![...e.children].some((c) =>
                            /^Sam Taylor\s*(posted|changed|created)/.test(c.textContent),
                        ),
                )
                .map((e) => ({
                    text: box(e),
                    mark: [...e.querySelectorAll('[aria-label*="Claude"], img, svg')]
                        .filter((m) => /claude/i.test(m.outerHTML))
                        .map(box)[0],
                }));
        });
        return { activity, rows };
    },

    film({ activity, rows }) {
        const marked = rows.filter((r) => r.mark);
        const own = rows.filter((r) => !r.mark);
        const list = (rows[0].text[1] + rows.at(-1).text[1]) / 2 + 58;
        return {
            css: captionBand,
            camera: inside([
                [0, PANEL, 560, 1.6],
                [1.5, PANEL, 550, 1.8],
                [T.claude - 0.4, PANEL, 550, 1.85],
                [T.claude + 0.5, PANEL, list, 2.36],
                [T.end + 0.8, PANEL, list, 2.46],
            ]),
            cursor: [
                [0, activity[0] - 190, activity[1] + 150],
                [0.5, activity[0] - 190, activity[1] + 150],
                [1.45, ...activity],
                [2.1, ...activity],
                [3.2, activity[0] + 120, activity[1] + 20],
            ],
            ripples: [1.55],
            rings: [
                ...marked.map((r, i) => ring(r.mark, T.claude + 0.5 + i * 0.25, T.you - 0.1)),
                ...own.map((r, i) =>
                    ring(
                        [...r.text.slice(0, 2), 380, r.text[3]],
                        T.you + 0.4 + i * 0.25,
                        T.end + 1,
                        6,
                    ),
                ),
            ],
            captions: [
                { at: 0.2, out: 2.6, text: "Open the *history.*" },
                { at: T.claude, out: T.you - 0.2, text: "*Claude* wrote this." },
                { at: T.you + 0.1, text: "*You* wrote this." },
            ],
            end: { at: T.end, line: "See who wrote what." },
        };
    },
};
