import { expect, test } from "@playwright/test";
import type { Answer } from "../src/answer";

const answered: Answer = {
  status: "answered",
  answer: "Restart the service. [1]\n\nCheck the queue. [2]",
  citations: [
    {
      number: 1,
      quote: "Restart the service.",
      chunk: {
        source_id: "runbooks/maintenance.pdf",
        page_number: 3,
        text: "During maintenance, drain traffic first. Restart the service.",
      },
    },
    {
      number: 2,
      quote: "Check the queue.",
      chunk: {
        source_id: "runbooks/worker-recovery.md",
        start_line: 5,
        end_line: 6,
        text: "After recovery:\nCheck the queue.",
      },
    },
  ],
};

const abstained: Answer = { status: "abstained", answer: null, citations: [] };

test("asks a question and opens PDF and line citations", async ({ page }) => {
  await page.route("**/api/answer", async (route) => {
    expect(route.request().method()).toBe("POST");
    expect(route.request().postDataJSON()).toEqual({ question: "How do I recover?" });
    await expect(page.getByRole("status")).toHaveText("Looking for relevant passages…");
    await route.fulfill({ json: answered });
  });
  await page.goto("/");

  const ask = page.getByRole("button", { name: "Ask Atlas" });
  await expect(ask).toBeDisabled();
  await page.getByLabel("Your question").fill("  How do I recover? ");
  await ask.click();
  await expect(page.getByRole("status")).toHaveText("Answer ready with 2 citations.");

  const sources = page.getByRole("complementary", { name: "Sources" });
  await page.getByRole("button", { name: "Open citation 1" }).click();
  await expect(sources.getByRole("heading", { name: "Source passage" })).toBeFocused();
  await expect(sources.getByRole("blockquote")).toHaveText(answered.citations[0].chunk.text);
  await expect(sources.locator("mark")).toHaveText("Restart the service.");
  await expect(sources.locator(".passage-location")).toContainText("Page 3");

  await sources.getByRole("button", { name: /worker-recovery\.md/ }).click();
  await expect(sources.locator(".passage-location")).toContainText("Lines 5–6");
  await expect(sources.getByRole("blockquote")).toContainText("After recovery:");
  await expect(sources.locator("mark")).toHaveText("Check the queue.");
  await expect(page.getByRole("button", { name: "Open citation 2" })).toHaveAttribute("aria-pressed", "true");
});

test("an abstention clears the previous answer and source selection", async ({ page }) => {
  await page.route("**/api/answer", (route) => {
    const { question } = route.request().postDataJSON();
    return route.fulfill({ json: question === "Support phone number?" ? abstained : answered });
  });
  await page.goto("/");
  await page.getByRole("button", { name: /before restarting the import worker/ }).click();
  await page.getByRole("button", { name: "Open citation 1" }).click();

  const question = page.getByLabel("Your question");
  await question.fill("Support phone number?");
  await question.press("Control+Enter");

  await expect(page.getByRole("status")).toContainText("couldn’t find enough evidence");
  await expect(page.getByRole("button", { name: "Open citation 1" })).toHaveCount(0);
  await expect(page.getByRole("heading", { name: "Source passage" })).toHaveCount(0);
});

test("an API error keeps the question available for retry", async ({ page }) => {
  await page.route("**/api/answer", (route) =>
    route.fulfill({ status: 503, json: { detail: "Start Ollama and pull the configured answer model." } }),
    { times: 1 },
  );
  await page.goto("/");
  const question = page.getByLabel("Your question");
  const ask = page.getByRole("button", { name: "Ask Atlas" });
  await question.fill("How do I recover?");
  await ask.click();
  await expect(page.getByRole("alert")).toContainText("Start Ollama");
  await expect(question).toHaveValue("How do I recover?");
  await expect(ask).toBeEnabled();

  await page.route("**/api/answer", (route) => route.fulfill({ json: answered }));
  await ask.click();
  await expect(page.getByRole("alert")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Open citation 1" })).toBeVisible();
});

test("a narrow screen scrolls to the clicked citation without overflowing", async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 640 });
  await page.route("**/api/answer", (route) => route.fulfill({ json: answered }));
  await page.goto("/");
  await page.getByRole("button", { name: /before restarting the import worker/ }).click();
  await page.getByRole("button", { name: "Open citation 2" }).click();

  const heading = page.getByRole("heading", { name: "Source passage" });
  await expect(heading).toBeFocused();
  await expect(heading).toBeInViewport();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(360);
});
