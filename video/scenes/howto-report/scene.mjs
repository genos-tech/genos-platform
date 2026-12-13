// How-to H3, a report on a schedule: add the morning plan, run it once, read it in the Inbox. The
// plain report, so no AI is used.
import { director, howto } from "../../lib/howto.mjs";

export default {
    length: 10,
    // The report and its stamp come from the server's clock, so the app's day is the take's day.
    today: new Date().toISOString(),
    posterAt: 9.5,

    async record(cam) {
        const { page } = cam;
        cam.stage("stage.py");
        const d = director(cam);
        await page.mouse.move(640, 500);
        await d.wait(1500);

        await d.look(0, [640, 360], 1);
        await d.hold(0);
        d.step(1, "Open Schedules", 0.2, 2.3);
        await d.look(0.5, [640, 360], 1);
        await d.look(1.0, [1280, 0], 1.7);
        await d.click(1.3, page.getByRole("button", { name: "Assist schedules" }), {
            settle: 2000,
        });
        await d.look(1.5, [1280, 0], 1.7);
        await d.look(1.8, [640, 360], 1.2);

        d.step(2, "Add a report", 2.5, 4.4);
        await d.click(3.2, page.getByRole("button", { name: "Add", exact: true }).first(), {
            settle: 2000,
        });

        d.step(3, "Run it now", 4.6, 6.3);
        await d.click(5.2, page.getByRole("button", { name: "Run now" }), { settle: 5000 });

        // The morning plan ran, not the other suggested report.
        await page
            .getByText(/^Ran: What to do today/)
            .first()
            .waitFor();
        await d.click(6.3, page.getByRole("dialog").getByRole("button", { name: "Close" }));
        await d.look(6.0, [640, 360], 1.2);
        await d.look(6.8, [640, 360], 1);
        await d.click(7.2, page.getByText("Inbox", { exact: true }).first(), {
            settle: 3500,
            away: [900, 640],
        });
        d.tag("In your Inbox", 7.5, 10);
        await d.look(7.6, [640, 360], 1);
        await d.look(9.0, [640, 250], 1.1);
        await d.point(8.0, [900, 640]);
        return d.track;
    },

    film: howto,
};
