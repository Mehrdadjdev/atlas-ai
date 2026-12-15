import { expect, test } from "@playwright/test";
import type { Page, Route } from "@playwright/test";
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
const historyPath = "**/api/answer/history";
const createdAt = "2026-12-15T20:00:00Z";

function saved(question: string, result: Answer, id = 1) {
  return { id, question, result, created_at: createdAt };
}

function mockAnswer(page: Page, respond: (route: Route) => Promise<void>) {
  return page.route(historyPath, (route) =>
    route.request().method() === "POST" ? respond(route) : route.fallback(),
  );
}

test.beforeEach(async ({ page }) => {
  await page.route(historyPath, (route) =>
    route.fulfill({ json: { entries: [], next_before: null } }),
  );
});

test("asks a question and opens PDF and line citations", async ({ page }) => {
  await mockAnswer(page, async (route) => {
    expect(route.request().method()).toBe("POST");
    expect(route.request().postDataJSON()).toEqual({ question: "How do I recover?" });
    await expect(page.locator("#answer-region").getByRole("status")).toHaveText("Looking for relevant passages…");
    await route.fulfill({ json: saved("How do I recover?", answered) });
  });
  await page.goto("/");

  const ask = page.getByRole("button", { name: "Ask Atlas" });
  await expect(ask).toBeDisabled();
  await page.getByLabel("Your question").fill("  How do I recover? ");
  await ask.click();
  await expect(page.locator("#answer-region").getByRole("status")).toHaveText("Answer ready with 2 citations.");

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
  await mockAnswer(page, (route) => {
    const { question } = route.request().postDataJSON();
    return route.fulfill({ json: saved(question, question === "Support phone number?" ? abstained : answered) });
  });
  await page.goto("/");
  await page.getByRole("button", { name: /before restarting the import worker/ }).click();
  await page.getByRole("button", { name: "Open citation 1" }).click();

  const question = page.getByLabel("Your question");
  await question.fill("Support phone number?");
  await question.press("Control+Enter");

  await expect(page.locator("#answer-region").getByRole("status")).toContainText("couldn’t find enough evidence");
  await expect(page.getByRole("button", { name: "Open citation 1" })).toHaveCount(0);
  await expect(page.getByRole("heading", { name: "Source passage" })).toHaveCount(0);
});

test("an API error keeps the question available for retry", async ({ page }) => {
  let attempts = 0;
  await mockAnswer(page, (route) =>
    ++attempts === 1
      ? route.fulfill({ status: 503, json: { detail: "Start Ollama and pull the configured answer model." } })
      : route.fulfill({ json: saved("How do I recover?", answered) }),
  );
  await page.goto("/");
  const question = page.getByLabel("Your question");
  const ask = page.getByRole("button", { name: "Ask Atlas" });
  await question.fill("How do I recover?");
  await ask.click();
  await expect(page.getByRole("alert")).toContainText("Start Ollama");
  await expect(question).toHaveValue("How do I recover?");
  await expect(ask).toBeEnabled();

  await ask.click();
  await expect(page.getByRole("alert")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Open citation 1" })).toBeVisible();
});

test("a narrow screen scrolls to the clicked citation without overflowing", async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 640 });
  await mockAnswer(page, (route) =>
    route.fulfill({ json: saved(route.request().postDataJSON().question, answered) }),
  );
  await page.goto("/");
  await page.getByRole("button", { name: /before restarting the import worker/ }).click();
  await page.getByRole("button", { name: "Open citation 2" }).click();

  const heading = page.getByRole("heading", { name: "Source passage" });
  await expect(heading).toBeFocused();
  await expect(heading).toBeInViewport();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(360);
});

test("reopens a saved answer after reload without another model request", async ({ page }) => {
  const question = "Which steps are in the incident runbook?";
  const entry = saved(question, answered, 8);
  let generated = 0;
  await page.route(historyPath, (route) => {
    if (route.request().method() === "POST") {
      generated += 1;
      return route.fulfill({ status: 201, json: entry });
    }
    return route.fulfill({
      json: {
        entries: generated ? [{ id: entry.id, question, created_at: createdAt }] : [],
        next_before: null,
      },
    });
  });
  await page.route("**/api/answer/history/8", (route) => {
    expect(route.request().method()).toBe("GET");
    return route.fulfill({ json: entry });
  });
  await page.goto("/");
  await page.getByLabel("Your question").fill(question);
  await page.getByRole("button", { name: "Ask Atlas" }).click();
  const history = page.getByRole("complementary", { name: "Conversation history" });
  const questionButton = history.getByRole("button", { name: "Which steps are in the incident runbook?" });
  await expect(questionButton).toBeVisible();
  await page.reload();
  await questionButton.click();
  await expect(page.getByLabel("Your question")).toHaveValue(question);
  await expect(page.getByRole("heading", { name: "Answer", exact: true })).toBeFocused();
  await page.getByRole("button", { name: "Open citation 2" }).click();
  await expect(page.locator("mark")).toHaveText("Check the queue.");
  expect(generated).toBe(1);
});
