// How-to H2, ask well: @ picks a person, # picks a project. The search under the box runs for real
// on keywords; Ask is not pressed, so no AI is used.
import { director, howto } from "../../lib/howto.mjs";

// The stack's search service (stack/docker-compose.yml), read before the stack starts.
process.env.COMPOSE_PROFILES = "search";

export default {
    length: 9,
    today: "2026-12-14T09:00:00+09:00",
    posterAt: 7.5,

    async record(cam) {
        const { page } = cam;
        cam.stage("../../film-set/search.py");
        const d = director(cam);
        const box = page.locator("textarea").filter({ visible: true }).first();
        await page.mouse.move(900, 600);
        await d.wait(2000);
        const near = [808, 250];

        await d.look(0, [640, 360], 1);
        await d.hold(0);
        d.step(1, "@ for a person", 0.3, 3.2);
        await d.look(0.3, [640, 360], 1);
        await d.look(1.1, near, 1.5);
        await d.click(1.0, box);
        await d.type("What did @Bo", [1.2, 2.2]);
        await d.turn(2.3, { fade: 0.1 });
        const bob = page.getByText("Bob Martinez").filter({ visible: true }).last();
        await d.click(2.9, bob, { travel: 0.4 });

        d.step(2, "# for a project", 3.4, 5.9);
        await d.type("do for #Web", [3.5, 4.8]);
        await d.turn(4.9, { fade: 0.1 });
        const site = page.getByText("Website Redesign").filter({ visible: true }).last();
        await d.click(5.5, site, { travel: 0.4, settle: 4000 });

        d.step(3, "Then Ask", 6.1, 9);
        await d.look(6.3, near, 1.5);
        await d.point(6.2, [1000, 420]);
        await d.point(7.0, page.getByRole("button", { name: "Ask", exact: true }).first());
        await page.mouse.move(900, 600);
        await d.turn(6.6, { settle: 500, fade: 0.2 });
        return d.track;
    },

    film: howto,
};
