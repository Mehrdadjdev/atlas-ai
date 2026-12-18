import { expect, test } from "@playwright/test";

test("unlocks a protected workspace in memory and locks it again", async ({ page }) => {
  const key = "test-access-key".repeat(4);
  await page.route("**/api/**", async route => {
    const allowed = route.request().headers().authorization === `Bearer ${key}`;
    if (!allowed) {
      await route.fulfill({ status: 401, json: {detail: "Locked"} });
      return;
    }
    await route.fulfill({json: route.request().url().endsWith("/session")
      ? {role: "reader"} : {entries: [], next_before: null}});
  });
  await page.goto("/");
  await page.getByLabel("Workspace key").fill(key);
  await page.getByRole("button", {name: "Unlock"}).click();
  await page.getByRole("link", {name: "Tools",exact:true}).click();
  await expect(page.getByRole("heading", {name: "Document tools"})).toBeVisible();
  expect(await page.evaluate(() => JSON.stringify([localStorage,sessionStorage]))).not.toContain(key);
  await page.getByRole("button",{name:"Lock",exact:true}).click();
  await expect(page.getByLabel("Workspace key")).toBeVisible();
});
