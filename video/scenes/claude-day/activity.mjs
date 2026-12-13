import { openWorkspace } from "../../terminal/shoot.mjs";

/** The Agent Activity tab of the Tasks home: who used which app, and for what. No AI. */
export async function readActivity(ctx, mark) {
    const { page, app } = ctx;
    await openWorkspace(ctx, "/workspace/tasks");
    await page.getByText("Home", { exact: true }).filter({ visible: true }).first().click();
    await page.waitForTimeout(2500);
    const tab = page.getByRole("tab", { name: "Agent Activity" });
    await app.point("tab", tab);
    mark("home");
    await app.shot();
    await tab.click();
    await page.getByTestId("agent-activity-tab").waitFor();
    await page.mouse.move(765, 500);
    await page.waitForTimeout(4000);
    mark("activity");
    await app.shot();
    const tile = await page.getByTestId("agent-total-claude").boundingBox();
    app.points.tile = [tile.x, tile.y, tile.width, tile.height];
    // Until the changes of the first project stand at the top.
    const group = page.getByText("Billing launch", { exact: true }).last();
    await app.scroll((await group.boundingBox()).y - 110);
    mark("activityRead");
}
