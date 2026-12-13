// How-to H6, bring your team in: the team menu, the addresses, send. Mail goes to the console of
// the local api, and the addresses are at example.com.
import { director, howto } from "../../lib/howto.mjs";

export default {
    length: 9,
    today: "2026-12-14T09:00:00+09:00",
    posterAt: 8.5,

    async record(cam) {
        const { page } = cam;
        const d = director(cam);
        await page.mouse.move(640, 500);
        await d.wait(1500);

        await d.look(0, [0, 0], 1.6);
        await d.hold(0);
        d.step(1, "Team Profile", 0.2, 2.6);
        await d.click(0.9, page.getByRole("button", { name: "Open Team Menu" }), {
            away: [210, 210],
        });
        await d.click(1.8, page.getByText("Show Team Profile", { exact: true }), { settle: 2500 });
        await d.look(1.9, [0, 0], 1.6);
        await d.look(2.6, [640, 360], 1.2);

        await d.click(3.2, page.getByRole("button", { name: "Invite members" }), { settle: 1500 });
        d.step(2, "Type the emails", 3.4, 6.0);
        const box = page.getByPlaceholder("name@example.com");
        await d.look(3.4, [640, 360], 1.2);
        await d.look(4.0, [640, 350], 1.5);
        await d.click(3.9, box, { travel: 0.3 });
        await d.type("erin@example.com", [4.2, 4.9]);
        await page.keyboard.press("Enter");
        await d.wait(500);
        await d.type("frank@example.com", [5.1, 5.9]);
        await d.turn(6.0, { settle: 600, fade: 0.1 });

        d.step(3, "Send", 6.2, 7.6);
        await d.click(6.8, page.getByRole("button", { name: "Send invites" }), { settle: 3000 });
        await d.look(7.0, [640, 350], 1.5);
        d.tag("Invites sent", 7.8, 9);
        await d.look(8.0, [640, 350], 1.6);
        await d.point(7.8, [900, 560]);
        return d.track;
    },

    film: howto,
};
