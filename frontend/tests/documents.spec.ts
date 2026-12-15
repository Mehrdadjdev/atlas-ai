import { expect, test } from "@playwright/test";

const file = {
  name: "recovery.md",
  mimeType: "text/markdown",
  buffer: Buffer.from("# Recovery\n\nCheck the queue."),
};

function indexedDocument(sourceId: string) {
  return {
    source_id: sourceId,
    chunks: [{ source_id: sourceId, start_line: 3, end_line: 3, text: "Check the queue." }],
  };
}

test.beforeEach(async ({ page }) => {
  await page.route(/\/api\/ingestion\/documents\/catalog(?:\?|$)/, (route) =>
    route.fulfill({ json: { source_ids: [], next_after: null } }),
  );
});

test("indexes a document and shows its cited passages", async ({ page }) => {
  let saved = false;
  await page.route("**/api/ingestion/documents/catalog", (route) => route.fulfill({
    json: { source_ids: saved ? ["recovery.md"] : [], next_after: null },
  }));
  await page.route("**/api/ingestion/documents", async (route) => {
    expect(route.request().method()).toBe("POST");
    expect(route.request().headers()["content-type"]).toMatch(/^multipart\/form-data; boundary=/);
    expect(route.request().postData()).toContain('name="file"; filename="recovery.md"');
    expect(route.request().postData()).toContain("Check the queue.");
    expect(route.request().postData()).not.toContain('name="source_id"');
    await expect(page.getByRole("button", { name: "Indexing…" })).toBeDisabled();
    saved = true;
    await route.fulfill({ status: 201, json: indexedDocument("recovery.md") });
  });
  await page.goto("/");
  await page.getByRole("link", { name: "Documents" }).click();
  await expect(page).toHaveURL(/\/documents$/);
  const index = page.getByRole("button", { name: "Index document" });
  await expect(index).toBeDisabled();
  const picker = page.getByLabel("File", { exact: true });
  await picker.setInputFiles(file);
  await index.click();
  await expect(page.getByRole("complementary").getByRole("status")).toContainText("1 passage indexed");
  await expect(page.getByRole("button", { name: "recovery.md" })).toBeVisible();
  await expect(picker).toHaveValue("");
  await page.getByText("Passage 1").click();
  await expect(page.getByText("Check the queue.", { exact: true })).toBeVisible();
  await expect(page.getByText("Line 3", { exact: true })).toBeVisible();
  await page.getByRole("link", { name: "Ask Atlas a question" }).click();
  await expect(page.getByRole("heading", { name: "Ask Atlas" })).toBeVisible();
});

test("preserves the file after a duplicate ID and accepts a new ID", async ({ page }) => {
  const routePath = "**/api/ingestion/documents";
  await page.route(routePath, (route) => route.fulfill({
    status: 409,
    json: { detail: "This document ID is already stored." },
  }), { times: 1 });
  await page.goto("/documents");
  await page.getByLabel("File", { exact: true }).setInputFiles(file);
  const index = page.getByRole("button", { name: "Index document" });
  await index.click();
  await expect(page.getByRole("alert")).toHaveText("This document ID is already stored.");
  await expect(page.getByLabel("File", { exact: true })).toHaveValue(/recovery\.md$/);

  await page.route(routePath, async (route) => {
    const body = route.request().postData();
    expect(body).toContain('name="source_id"\r\n\r\nrunbooks/recovery.md\r\n');
    expect(body).toContain('filename="recovery.md"');
    await route.fulfill({ status: 201, json: indexedDocument("runbooks/recovery.md") });
  });
  await page.getByLabel("Source ID").fill("  runbooks/recovery.md  ");
  await index.click();
  await expect(page.getByRole("alert")).toHaveCount(0);
  await expect(page.getByRole("complementary").getByRole("status")).toContainText("runbooks/recovery.md");
});

test("reopens previously indexed passages after a reload and loads another page", async ({ page }) => {
  const specialId = "runbooks/queue +#.md";
  await page.route(/\/api\/ingestion\/documents\/catalog(?:\?|$)/, (route) => {
    const after = new URL(route.request().url()).searchParams.get("after");
    expect([null, specialId]).toContain(after);
    return route.fulfill({
      json: after
        ? { source_ids: ["worker.pdf"], next_after: null }
        : { source_ids: [specialId], next_after: specialId },
    });
  });
  await page.route(/\/api\/ingestion\/documents\?/, (route) => {
    const query = new URL(route.request().url()).searchParams;
    expect(query.get("include_embeddings")).toBe("false");
    expect([specialId, "worker.pdf"]).toContain(query.get("source_id"));
    const document = query.get("source_id") === specialId
      ? indexedDocument(specialId)
      : {
          source_id: "worker.pdf",
          chunks: [{ source_id: "worker.pdf", page_number: 4, text: "Verify the worker is healthy." }],
        };
    return route.fulfill({ json: document });
  });

  await page.goto("/documents");
  await expect(page.getByRole("button", { name: specialId })).toBeVisible();
  await page.reload();
  await page.getByRole("button", { name: specialId }).click();
  await page.getByText("Passage 1").click();
  await expect(page.getByText("Check the queue.", { exact: true })).toBeVisible();

  await page.getByRole("button", { name: "Load more documents" }).click();
  await page.getByRole("button", { name: "worker.pdf" }).click();
  await page.getByText("Passage 1").click();
  await expect(page.getByText("Verify the worker is healthy.", { exact: true })).toBeVisible();
  await expect(page.getByText("Page 4")).toBeVisible();
  await expect(page.getByText("Check the queue.", { exact: true })).toHaveCount(0);
});

test("blocks unsupported and empty files on a narrow screen", async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 640 });
  await page.goto("/documents");
  const picker = page.getByLabel("File", { exact: true });
  await picker.setInputFiles({ ...file, name: "recovery.zip" });
  await expect(page.getByRole("alert")).toHaveText("Choose a PDF, Markdown, or plain-text file.");
  await expect(page.getByRole("button", { name: "Index document" })).toBeDisabled();
  await picker.setInputFiles({ ...file, buffer: Buffer.alloc(0) });
  await expect(page.getByRole("alert")).toContainText("This file is empty.");
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(360);
});
