// How-to H4, run a skill with /: the menu under the ask box lists the member's skills, and picking
// one writes its name in the box. Ask is not pressed, so no AI is used.
import { director, howto } from "../../lib/howto.mjs";

// The stack's search service (stack/docker-compose.yml), read before the stack starts.
process.env.COMPOSE_PROFILES = "search";

export default {
    length: 7,
    today: "2026-12-14T09:00:00+09:00",
    posterAt: 5.8,

    async record(cam) {
        const { page } = cam;
        cam.stage("../../film-set/skills.py");
        cam.stage("../../film-set/search.py");
        const d = director(cam);
        const box = page.locator("textarea").filter({ visible: true }).first();
        await page.reload();
        await page.mouse.move(900, 600);
        await d.wait(5000);
        const near = [808, 300];

        await d.look(0, [640, 360], 1);
        await d.hold(0);
        d.step(1, "Type /", 0.3, 2.3);
        await d.look(0.3, [640, 360], 1);
        await d.look(1.1, near, 1.5);
        await d.click(1.0, box);
        await d.type("/", [1.3, 1.6]);
        await d.turn(1.8, { fade: 0.15 });

        d.step(2, "Pick a skill", 2.5, 4.6);
        const skill = page
            .getByText("/friday-review", { exact: true })
            .filter({ visible: true })
            .first();
        await d.click(3.6, skill, { travel: 0.8, settle: 2000 });

        d.step(3, "Then Ask", 4.8, 7);
        await d.point(5.6, page.getByRole("button", { name: "Ask", exact: true }).first());
        await page.mouse.move(900, 600);
        await d.turn(5.2, { settle: 500, fade: 0.2 });
        return d.track;
    },

    film: howto,
};
