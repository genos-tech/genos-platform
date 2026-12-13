// What the scenes on the public demo share.

/**
 * Opens the Genos page and waits until its search shows `title`: the demo's content is built and
 * indexed after the sign-in. Only a search, so nothing is billed. Gives back the empty box.
 */
export async function readyToAsk(page, words, title) {
    await page.getByText("Genos", { exact: true }).first().click();
    const box = page.getByPlaceholder(/press Enter to ask/);
    const clear = async () => {
        await box.click();
        await box.press("Control+a");
        await box.press("Backspace");
    };
    const shown = (seconds) =>
        page
            .getByText(title)
            .first()
            .waitFor({ timeout: seconds * 1000 })
            .then(
                () => true,
                () => false,
            );
    // An early search can keep its empty result, so each try asks for other words.
    await page.waitForTimeout(45_000);
    for (const word of words) {
        await clear();
        await page.keyboard.type(word, { delay: 80 });
        if (!(await shown(25))) continue;
        await page.waitForTimeout(1500);
        await clear();
        await page.waitForTimeout(1500);
        return box;
    }
    throw new Error("The demo's search never answered");
}

/** Opens a task by its title, with the search box above the task table of its project: from another
 * project the box finds the task but does not open it. */
export async function openTask(page, project, title) {
    await page.getByText("Tasks", { exact: true }).first().click();
    await page.waitForTimeout(4000);
    // Not a mouse click: on the narrow sidebar a project's buttons cover its name.
    await page.getByText(project, { exact: true }).first().dispatchEvent("click");
    await page.waitForTimeout(3000);
    await page
        .getByPlaceholder(/Search all tasks/)
        .first()
        .click();
    await page.keyboard.type(title, { delay: 60 });
    await page.getByRole("option").filter({ hasText: title }).first().click();
    await page.waitForTimeout(5000);
}
