import { expect, test } from "@playwright/test";

const endpoint = "**/api/tools/answer";

test("shows which tool ran and opens its verified citation", async ({ page }) => {
  const quote = "Pause the queue before restarting.";
  await page.route(endpoint, async (route) => {
    expect(route.request().method()).toBe("POST");
    expect(route.request().postDataJSON()).toEqual({ question: "How do I recover?", workflow: "support" });
    await route.fulfill({
      json: {
        tool: { name: "search_index", input: "worker recovery", passages: 1 },
        answer: {
          status: "answered",
          answer: `${quote} [1]`,
          citations: [{
            number: 1,
            quote,
            chunk: {
              source_id: "runbooks/worker.md",
              start_line: 3,
              end_line: 4,
              text: `Recovery procedure.\n${quote}`,
            },
          }],
        },
      },
    });
  });
  await page.goto("/");
  await page.getByRole("link", { name: "Tools", exact: true }).click();
  await expect(page).toHaveURL(/\/tools$/);

  const access = page.getByRole("complementary", { name: "Tool access" });
  await expect(access).toContainText("Search index");
  await expect(access).toContainText("Read indexed document");
  await page.getByLabel("Your question").fill("How do I recover?");
  await page.getByRole("button", { name: "Run workflow" }).click();

  await expect(access).toContainText("Searched index");
  await expect(access).toContainText("worker recovery");
  await expect(access).toContainText("1 passage returned");
  await page.getByRole("button", { name: "Open citation 1" }).click();
  const sources = page.getByRole("complementary", { name: "Sources" });
  await expect(sources.getByRole("heading", { name: "Source passage" })).toBeFocused();
  await expect(sources.locator(".passage-location")).toContainText("Lines 3–4");
  await expect(sources.locator("mark")).toHaveText(quote);
});

test("shows an abstention when no tool runs on a narrow screen", async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 640 });
  await page.route(endpoint, (route) =>
    route.fulfill({
      json: { tool: null, answer: { status: "abstained", answer: null, citations: [] } },
    }),
  );
  await page.goto("/tools");
  await page.getByLabel("Your question").fill("List the files in my home directory.");
  await page.getByRole("button", { name: "Run workflow" }).click();
  await expect(page.getByRole("status")).toContainText("couldn’t find enough evidence");
  await expect(page.getByText("No tool was called.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Open citation 1" })).toHaveCount(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(360);
});
