// A team's own skills, made the way a member makes them: Settings, Genos, Skills, New skill.

/** Opens the Skills page in the settings. Returns the dialog. */
export async function openSkills(page) {
    await page.getByRole("button", { name: "Your menu" }).click();
    await page.getByRole("menuitem", { name: "Settings" }).click();
    const dialog = page.getByRole("dialog").last();
    await dialog.getByText("Genos", { exact: true }).first().click();
    await page.waitForTimeout(1200);
    await dialog.getByRole("button", { name: "Open", exact: true }).last().click();
    await dialog.getByRole("button", { name: "New skill" }).waitFor();
    await page.waitForTimeout(1500);
    return dialog;
}

/** Writes a skill and shares it with the team, which publishes it. Ends on the list. */
export async function makeSkill(page, dialog, { title, name, about, steps }) {
    await dialog.getByRole("button", { name: "New skill" }).click();
    await page.getByRole("menuitem", { name: "Blank skill" }).click();
    const field = dialog.getByRole("textbox", { name: "Title" });
    await field.waitFor();
    await page.waitForTimeout(1500);
    await dialog.locator("[contenteditable=true]").last().click();
    await page.keyboard.type("1. ");
    for (const [i, step] of steps.entries()) {
        if (i) await page.keyboard.press("Enter");
        await page.keyboard.type(step, { delay: 12 });
    }
    await page.waitForTimeout(3000); // the note saves itself
    await field.fill(title);
    await dialog.getByRole("textbox", { name: "Name to type" }).fill(name);
    await dialog.getByRole("textbox", { name: "Description" }).fill(about);
    await dialog.getByRole("button", { name: "My team", exact: true }).click();
    await page.waitForTimeout(1500); // the name is checked while you type
    await dialog.getByRole("button", { name: /^Save/ }).click();
    await page.waitForTimeout(2500);
    await dialog.getByRole("button", { name: "Skills", exact: true }).click();
    await page.waitForTimeout(1500);
}
