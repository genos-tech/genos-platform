// You choose what the app may do: Genos's own approval page (which team, and deleting starts
// unticked), then the connected app in Settings, ended with one click. No AI takes part.
// Times are seconds on the film, places are page px of the window.
import { captionBand, inside, ring, textBox } from "../../film/look.mjs";
import { askToConnect, signInWith } from "../../lib/connect.mjs";
import { config } from "../../lib/stack.mjs";

const T = {
    add: 1.2,
    drop: 1.95,
    del: 3.0,
    allow: 4.75,
    apps: 5.3,
    revoke: 6.3,
    sure: 7.1,
    end: 8.5,
};

export default {
    length: 10.3,
    today: new Date().toISOString(),
    posterAt: 4.2,

    async record(cam) {
        const { page } = cam;
        const cfg = config();
        const staged = cam.stage("stage.py");
        const [, email, work, family] = /VISITOR (\S+) (\S+) (\S+)/.exec(staged) ?? [];
        if (!family) throw new Error(`stage.py failed:\n${staged}`);
        const team = /TEAM (.+)/.exec(staged)[1].trim();
        await signInWith(page, cam.web, email, "film-demo-visitor", team);
        const useTeam = (id) => page.evaluate((t) => localStorage.setItem("teamId", t), id);

        const app = await askToConnect(cfg.api, cfg.base + 9);
        await useTeam(family);
        await page.goto(app.address);
        const allow = page.getByRole("button", { name: "Allow", exact: true });
        await allow.waitFor();
        await page.waitForTimeout(1500);
        const box = async (locator) => {
            const r = await locator.boundingBox();
            return [r.x, r.y, r.width, r.height];
        };
        const tick = (name) => page.getByRole("checkbox", { name });
        // The box itself, at the start of its label.
        const square = async (locator) => {
            const [x, y, , height] = await box(locator);
            return [x + 11, y + height / 2];
        };
        const teamWork = await square(tick(team));
        const teamFamily = await square(tick("Family"));
        const deleting = await box(tick(/deleting/));
        const allowAt = await cam.centre(allow);
        await page.mouse.move(5, 400);
        await cam.hold(0);
        await page.mouse.click(...teamWork);
        await page.waitForTimeout(400);
        await cam.hold(T.add, { fade: 0.1 });
        await page.mouse.click(...teamFamily);
        await page.mouse.move(5, 400);
        await page.waitForTimeout(400);
        await cam.hold(T.drop, { fade: 0.1 });

        // Off camera: Genos asks for the password again before it connects an app.
        await allow.click();
        const password = page.getByRole("dialog").locator('input[type="password"]');
        await password.fill("film-demo-visitor");
        await page.getByRole("button", { name: "Continue" }).click();
        await app.connected;

        await page.goto(`${cam.web}/signin`);
        await useTeam(work);
        await page.goto(`${cam.web}/workspace/tasks`);
        await page.waitForTimeout(6000);
        await page.getByRole("button", { name: "Your menu" }).click();
        await page.getByRole("menuitem", { name: "Settings" }).click();
        await page.waitForTimeout(1200);
        const dialog = page.getByRole("dialog").last();
        await dialog.getByText("AI apps", { exact: true }).first().click();
        await page.waitForTimeout(2500);
        const revoke = dialog.getByRole("button", { name: /^Revoke/ });
        await revoke.first().scrollIntoViewIfNeeded();
        await page.mouse.move(5, 400);
        await page.waitForTimeout(800);
        const card = await textBox(page, "Claude Code (plugin:genos:genos)");
        const revokeAt = await cam.centre(revoke.first());
        await cam.hold(T.apps, { fade: 0.35 });
        await revoke.first().click();
        await page.mouse.move(5, 400);
        await page.waitForTimeout(600);
        const sureAt = await cam.centre(revoke.last());
        await cam.hold(T.revoke + 0.1, { fade: 0.15 });
        await revoke.last().click();
        await page.mouse.move(5, 400);
        await page.waitForTimeout(1500);
        await cam.hold(T.sure + 0.1, { fade: 0.25 });
        return { teamWork, teamFamily, deleting, allowAt, card, revokeAt, sureAt };
    },

    film({ teamWork, teamFamily, deleting, allowAt, card, revokeAt, sureAt }) {
        return {
            css: captionBand,
            camera: inside([
                [0, 640, 290, 1.7],
                [0.4, 640, 290, 1.7],
                [1.05, 640, teamWork[1] + 30, 2.1],
                [2.4, 640, teamWork[1] + 30, 2.15],
                [T.del, 640, deleting[1] + 55, 2.5],
                [4.2, 640, deleting[1] + 57, 2.55],
                [4.7, 640, allowAt[1] + 10, 2.1],
                [5.0, 640, allowAt[1] + 10, 2.1],
                [5.7, card[0] + 320, card[1] + 70, 1.9],
                [8.9, card[0] + 305, card[1] + 72, 2],
            ]),
            cursor: [
                [0, 900, 330],
                [0.35, 900, 330],
                [T.add - 0.1, ...teamWork],
                [T.add + 0.2, ...teamWork],
                [T.drop - 0.1, ...teamFamily],
                [T.drop + 0.2, ...teamFamily],
                [T.del, 790, deleting[1] + 60],
                [4.1, 790, deleting[1] + 60],
                [T.allow - 0.15, ...allowAt],
                [5.2, ...allowAt],
                [T.revoke - 0.1, ...revokeAt],
                [T.revoke + 0.25, ...revokeAt],
                [T.sure - 0.1, ...sureAt],
                [T.sure + 0.3, ...sureAt],
                [T.sure + 1, sureAt[0] + 60, sureAt[1] + 60],
            ],
            ripples: [T.add - 0.05, T.drop - 0.05, T.allow, T.revoke, T.sure],
            rings: [ring(deleting, T.del + 0.1, 4.15)],
            captions: [
                { at: 0.2, out: 2.5, text: "Choose the *team.*" },
                { at: T.del - 0.1, out: 4.5, text: "Deleting starts *off.*" },
                { at: T.apps + 0.2, text: "End it *any* *time.*" },
            ],
            end: { at: T.end, line: "You decide what it may do." },
        };
    },
};
