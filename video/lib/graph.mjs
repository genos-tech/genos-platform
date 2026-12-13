// The way into the task graph that the task graph scenes share.

/** Runs the stage files, opens the task that the first one prints as "ROOT <project> <task>" and
 * its task graph on `view`. Returns the graph dialog. */
export async function openGraph(cam, view, ...stages) {
    const { page } = cam;
    const [staged] = stages.map((file) => cam.stage(file));
    const [, project, task] = /ROOT (\d+) (\d+)/.exec(staged) ?? [];
    if (!task) throw new Error(`stage.py failed:\n${staged}`);
    await page.goto(`${cam.web}/workspace/tasks/project/${project}/task/${task}`);
    await page.waitForTimeout(7000);
    // The task graph button of the opened milestone (the table has one too, further left).
    await page
        .getByRole("button", { name: /^Open task graph/ })
        .last()
        .click();
    const graph = page.getByRole("dialog").filter({ visible: true }).last();
    await graph.getByText(view, { exact: true }).first().click();
    await page.mouse.move(5, 5);
    await page.waitForTimeout(3000);
    return graph;
}
