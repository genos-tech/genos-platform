// How-to H8, share one project with another company: the two teams are connected (stage.py), one
// project is shared view only, and the other side accepts and sees that project and nothing else.
// Film it on a fresh stack: on a kept one the other company's inbox holds the earlier takes.
import { director, howto, signInAs } from "../../lib/howto.mjs";
import { config } from "../../lib/stack.mjs";

export default {
    length: 12,
    today: "2026-12-14T09:00:00+09:00",
    posterAt: 11.5,

    async record(cam) {
        const { page } = cam;
        const staged = cam.stage("stage.py");
        if (!/MATE Carol/.test(staged)) throw new Error(`stage.py failed:\n${staged}`);
        const d = director(cam);
        await page.reload();
        await d.wait(4000);

        // 1. The two companies are connected: the list in the Team Profile.
        await page.getByRole("button", { name: "Open Team Menu" }).click();
        await d.wait(800);
        await page.getByText("Show Team Profile", { exact: true }).click();
        await d.wait(2500);
        // Connected teams are under "More" on the team page.
        const more = page.getByRole("dialog").last().getByRole("button", { name: "More", exact: true });
        if ((await more.getAttribute("aria-expanded")) === "false") await more.click();
        const theirs = page.getByRole("dialog").last().getByText("Northwind Studio").first();
        await theirs.evaluate((e) => e.scrollIntoView({ block: "center" }));
        await page.mouse.move(1180, 600);
        await d.wait(800);
        await d.look(0, [640, 360], 1.15);
        await d.hold(0);
        d.step(1, "Connected once", 0.2, 2.6);
        await d.look(0.8, [640, 360], 1.15);
        await d.look(1.8, theirs, 1.6);
        await d.point(1.8, theirs);
        await d.hold(2.0);

        // 2. Share one project.
        await page.keyboard.press("Escape");
        await d.wait(600);
        await page.getByText("Tasks", { exact: true }).first().click();
        await d.wait(2500);
        await page.mouse.move(640, 500);
        await d.wait(600);
        await d.look(2.6, theirs.page().locator("body"), 1);
        await d.turn(2.7, { settle: 100, fade: 0.3 });
        d.step(2, "Share one project", 2.9, 6.0);
        await d.look(3.0, [0, 0], 1.5);
        // The project's picture at the top of Tasks opens its profile.
        await d.point(3.6, [291, 31]);
        d.track.ripples.push(3.6);
        await page.mouse.click(291, 31);
        await page.getByText(/^Project Profile/).waitFor();
        await d.wait(2500);
        const share = page.getByRole("button", { name: "Northwind Studio" });
        await share.evaluate((e) => e.scrollIntoView({ block: "center" }));
        await page.mouse.move(1180, 600);
        await d.wait(600);
        await d.hold(3.75, 0.2);
        await d.look(3.8, [0, 0], 1.5);
        await d.look(4.5, share, 1.45);
        await d.click(5.2, share, { settle: 3000, away: [1180, 600] });

        // 3. The other company: their own sign-in, their inbox.
        await signInAs(cam, config(), "carol@example.com", "local-film-only", "Northwind Studio");
        await page.getByText("Inbox", { exact: true }).first().click();
        await d.wait(2500);
        await page.getByText("Requests").first().click();
        await page.mouse.move(700, 500);
        await d.wait(2000);
        await d.look(5.9, share.page().locator("body"), 1.45);
        await d.turn(6.2, { settle: 100, fade: 0.35 });
        d.tag("Their screen", 6.3, 8.4, { top: true });
        d.step(3, "They accept", 6.3, 8.2);
        await d.look(6.3, [0, 0], 1.5);
        await d.click(7.5, page.getByRole("button", { name: "Approve", exact: true }).first(), {
            settle: 3500,
            away: [700, 500],
        });

        await d.wait(4000);
        await page.getByText("Tasks", { exact: true }).first().click();
        // Their only project opens by itself.
        const row = page.getByText("Launch readiness", { exact: true }).last();
        // The list can still be the one read before the share was accepted.
        await d.wait(3000);
        if (!(await row.isVisible())) await page.reload();
        await row.waitFor();
        await page.mouse.move(1180, 620);
        await d.look(8.3, [0, 0], 1.5);
        await d.turn(8.5, { settle: 1500, fade: 0.35 });
        d.tag("Only this project", 8.7, 12);
        await d.look(9.4, [0, 0], 1.5);
        await d.look(10.6, [640, 360], 1);
        await d.point(10.6, [1180, 620]);
        return d.track;
    },

    film: howto,
};
