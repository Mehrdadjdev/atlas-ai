import { resolve } from "node:path";
import { expect, test } from "@playwright/test";

test("compares saved retrieval reports and drills into question rankings", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("link", { name: "Evaluation" }).click();
  await expect(page.getByRole("heading", { name: "Evaluation" })).toBeVisible();
  await expect(page.getByText("9 answerable questions")).toBeVisible();
  const metrics = page.getByRole("region", { name: "Retrieval metrics" });
  await expect(metrics.getByRole("row", { name: /^Semantic/ })).toContainText("100%");

  await page.getByRole("combobox", { name: "Report", exact: true }).selectOption("retrieval-v2");
  await expect(page.getByText("6 answerable questions")).toBeVisible();
  await page.getByRole("combobox", { name: "Search method", exact: true }).selectOption("keyword");
  const ranks = page.getByRole("region", { name: "Question rankings table" });
  await expect(ranks.getByRole("row", { name: /^Dispatch fallback/ })).toContainText("No match");
});

test("filters answer cases and shows a failed case’s captured citation", async ({ page }) => {
  await page.goto("/evaluation");
  await page.getByRole("combobox", { name: "Report", exact: true }).selectOption("answers-v1");
  await expect(page.getByText("24 / 28")).toBeVisible();
  await page.getByRole("combobox", { name: "Trial", exact: true }).selectOption("2");
  await page.getByLabel("Failed only").check();
  const cases = page.getByRole("region", { name: "Answer cases" });
  await expect(cases.getByText("Wrong worker error code", { exact: true })).toHaveCount(1);
  await expect(cases.getByText("Service action", { exact: true })).toHaveCount(0);
  await cases.getByText("Wrong worker error code", { exact: true }).click();
  await expect(cases.getByText("demo/worker-recovery.md · Line 3", { exact: true })).toBeVisible();
  await expect(cases.getByRole("blockquote")).toContainText("ATLAS402");

  await page.getByRole("combobox", { name: "Report", exact: true }).selectOption("answers-v2");
  await expect(page.getByText("18 / 20")).toBeVisible();
});

test("opens a local report and keeps it visible when another file is invalid", async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 640 });
  await page.goto("/evaluation");
  const file = page.getByLabel("Open JSON report");
  await file.setInputFiles(resolve("public/evaluation/answers-v2.json"));
  await expect(page.getByText("18 / 20")).toBeVisible();
  await expect(page.getByRole("combobox", { name: "Report", exact: true })).toHaveValue("imported");

  await file.setInputFiles({
    name: "other.json",
    mimeType: "application/json",
    buffer: Buffer.from('{"wrong": true}'),
  });
  await expect(page.getByRole("alert")).toContainText("Choose a JSON report");
  await expect(page.getByText("18 / 20")).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(360);
});

test("inspects timed planner reports and filters failures on mobile", async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 720 });
  await page.goto("/evaluation");
  const reports = page.getByRole("combobox", { name: "Report", exact: true });
  await reports.selectOption("tools-v1");
  const decisions = page.getByRole("region", { name: "Planner decisions" });
  await expect(decisions.locator("summary")).toHaveCount(18);
  await decisions.locator("summary").filter({ hasText: "ATLAS402" }).first().click();
  await expect(decisions.getByText("Required terms").first()).toBeVisible();

  await reports.selectOption("tools-v2");
  await expect(page.getByText(/tools-v2.json/).first()).toBeVisible();
  const response = await page.request.get("/evaluation/tools-v2.json");
  const data = await response.json();
  const slowest = data.cases.find((row: { latency_ms: number }) =>
    row.latency_ms === data.summary.max_latency_ms,
  );
  await page.getByLabel("Slowest first").check();
  const first = decisions.locator("summary").first();
  await expect(first).toContainText(slowest.question);
  await first.click();
  await expect(decisions.getByText("Generated tokens").first()).toBeVisible();
  await page.getByLabel("Failed only").check();
  await expect(decisions.locator("summary")).toHaveCount(18 - data.summary.overall.correct);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(360);

  await page.getByLabel("Open JSON report").setInputFiles(resolve("public/evaluation/tools-v1.json"));
  await expect(reports).toHaveValue("imported");
  await expect(page.getByRole("region", { name: "Tool planner" })).toContainText("tools-v1.json");
});

test("distinguishes native and experimental planning on the same questions", async ({ page }) => {
  await page.goto("/evaluation");
  const reports = page.getByRole("combobox", { name: "Report", exact: true });
  const panel = page.getByRole("region", { name: "Tool planner" });
  await reports.selectOption("tools-v3");
  await expect(panel).toContainText("Native tools");
  const questions = page.getByRole("region", { name: "Planner decisions" }).locator("summary strong");
  await expect(questions).toHaveCount(18);
  const original = await questions.allTextContents();
  await reports.selectOption("tools-v3-structured");
  await expect(panel).toContainText("Structured experiment");
  await expect(questions).toHaveText(original);

  await reports.selectOption("tools-v4");
  await expect(panel).toContainText("tools-v4.json · Native tools");
  const validation = await questions.allTextContents();
  expect(validation).toHaveLength(18);
  for (const variant of ["structured", "examples"]) {
    await reports.selectOption(`tools-v4-${variant}`);
    const label = variant === "examples" ? "Structured experiment with examples" : "Structured experiment";
    await expect(panel).toContainText(`tools-v4.json · ${label}`);
    await expect(questions).toHaveText(validation);
  }

  await reports.selectOption("tools-dev-examples");
  await expect(panel).toContainText("tools-dev.json · Structured experiment with examples");
  await expect(panel).toContainText("Abstention (3/6)");
  const development = await questions.allTextContents();
  expect(development).toHaveLength(18);
  await reports.selectOption("tools-dev-intent");
  await expect(panel).toContainText("tools-dev.json · Structured experiment · Intent first");
  await expect(panel).toContainText("Abstention (6/6)");
  await expect(panel).toContainText("18 / 18");
  await expect(questions).toHaveText(development);
  await reports.selectOption("tools-dev-references");
  await expect(panel).toContainText("tools-dev.json · Structured experiment · Python filenames");
  await expect(panel).toContainText("17 / 18");
  await expect(questions).toHaveText(development);

  await reports.selectOption("tools-v5");
  await expect(panel).toContainText("tools-v5.json · Native tools");
  const fresh = await questions.allTextContents();
  expect(fresh).toHaveLength(18);
  for (const [variant, label] of [["intent", "Intent first"], ["references", "Python filenames"]]) {
    await reports.selectOption(`tools-v5-${variant}`);
    await expect(panel).toContainText(`tools-v5.json · Structured experiment · ${label}`);
    await expect(questions).toHaveText(fresh);
  }
});

test("compares capability questions with operations on paired datasets", async ({ page }) => {
  await page.goto("/evaluation");
  const reports = page.getByRole("combobox", { name: "Report", exact: true });
  const panel = page.getByRole("region", { name: "Tool planner" });
  const questions = page.getByRole("region", { name: "Planner decisions" }).locator("summary strong");
  for (const [version, pairs] of [["v6", 8], ["v7", 7]]) {
    await reports.selectOption(`tools-${version}-references`);
    await expect(panel).toContainText(`tools-${version}.json · Structured experiment · Python filenames`);
    await expect(panel).toContainText(`${pairs} / 12 pairs`);
    await expect(questions).toHaveCount(24);
    const original = await questions.allTextContents();
    await reports.selectOption(`tools-${version}-capabilities`);
    await expect(panel).toContainText(`tools-${version}.json · Structured experiment · Capabilities`);
    await expect(panel).toContainText("11 / 12 pairs");
    await expect(panel).toContainText("23 / 24");
    await expect(questions).toHaveText(original);
  }
});

test("compares abstention checks on the same requests", async ({ page }) => {
  await page.goto("/evaluation");
  const reports = page.getByRole("combobox", { name: "Report", exact: true });
  const panel = page.getByRole("region", { name: "Tool planner" });
  const questions = page.getByRole("region", { name: "Planner decisions" }).locator("summary strong");
  for (const version of ["v8", "v9"]) {
    await reports.selectOption(`tools-${version}-capabilities`);
    await expect(panel).toContainText(`tools-${version}.json · Structured experiment · Capabilities`);
    await expect(questions).toHaveCount(24);
    const original = await questions.allTextContents();
    if (version === "v8") await expect(panel).toContainText("Abstention (7/12)");
    await reports.selectOption(`tools-${version}-guarded`);
    await expect(panel).toContainText(`tools-${version}.json · Structured experiment · Guarded`);
    await expect(questions).toHaveText(original);
    if (version === "v8") await expect(panel).toContainText("12 / 12 pairs");
  }
});

test("shows intent errors separately from tool decisions", async ({ page }) => {
  await page.goto("/evaluation");
  const reports = page.getByRole("combobox", { name: "Report", exact: true });
  const panel = page.getByRole("region", { name: "Tool planner" });
  await reports.selectOption("tools-v9-categories");
  await expect(panel).toContainText("24 / 24");
  await expect(panel).not.toContainText("Correct intent");
  await reports.selectOption("tools-v10-guarded");
  await expect(panel).toContainText("19 / 24");
  await expect(panel).not.toContainText("Correct intent");
  await reports.selectOption("tools-v10-categories");
  await expect(panel).toContainText("tools-v10.json · Structured experiment · Three intents");
  await expect(panel.getByText("Correct intent").locator("..")).toContainText("23 / 24");
  await page.getByLabel("Failed only").check();
  const failure = page.locator("details").filter({ hasText: "locking a stolen tablet" });
  await failure.locator("summary").click();
  await expect(failure.getByText("Expected intent").locator("..")).toContainText("documentation");
  await expect(failure.getByText("Model intent").locator("..")).toContainText("operation");
});

test("shows declined source locations and skipped model calls", async ({ page }) => {
  await page.goto("/evaluation");
  const reports = page.getByRole("combobox", { name: "Report", exact: true });
  const panel = page.getByRole("region", { name: "Tool planner" });
  await reports.selectOption("tools-v11-categories");
  await expect(panel).toContainText("Abstention (0/12)");
  await reports.selectOption("tools-v11-scoped");
  await expect(panel).toContainText("Abstention (12/12)");
  await expect(panel.getByText("Skipped model calls").locator("..")).toContainText("12 / 24");
  for (const [source, reason] of [["my Downloads folder", "Local file"], ["the vendor portal", "External source"]]) {
    const row = page.locator("details").filter({ hasText: `release.pdf from ${source}` });
    await row.locator("summary").click();
    await expect(row.getByText("Declined before model call").locator("..")).toContainText(reason);
    await expect(row.getByText("Model intent")).toHaveCount(0);
  }
});

test("distinguishes quoted examples from access requests", async ({ page }) => {
  await page.goto("/evaluation");
  const reports = page.getByRole("combobox", { name: "Report", exact: true });
  const panel = page.getByRole("region", { name: "Tool planner" });
  await reports.selectOption("tools-v12-scoped");
  await expect(panel).toContainText("0 / 12 pairs");
  await reports.selectOption("tools-v12-contextual");
  await expect(panel).toContainText("12 / 12 pairs");
  await expect(panel.getByText("Skipped model calls").locator("..")).toContainText("12 / 24");
  const row = page.locator("details").filter({ hasText: "Does the gateway allow a callback" });
  await row.locator("summary").click();
  await expect(row).toContainText("Masked before model call");
  await expect(row.getByText("Tool input").locator("..")).toContainText("[example URL]");
});

test("compares retrieval rank and citation quality after masking", async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 720 });
  await page.goto("/evaluation");
  const reports = page.getByRole("combobox", { name: "Report", exact: true });
  const panel = page.getByRole("region", { name: "Answer quality" });
  await reports.selectOption("answers-v4-original");
  await expect(panel).toContainText("14 / 14");
  await reports.selectOption("answers-v4-masked");
  await expect(panel).toContainText("6 / 14");
  await expect(panel.getByText("Retrieval recall@4").locator("..")).toContainText("83.3%");
  const row = page.locator("details").filter({ hasText: "Port https" });
  await row.locator("summary").click();
  await expect(row).toContainText("[example URL]");
  await expect(row.getByText("Expected passage rank").locator("..")).toContainText("2");
  await expect(row.getByRole("blockquote")).toContainText("80.");
  await reports.selectOption("answers-v4-typed");
  await expect(panel).toContainText("14 / 14");
  await row.locator("summary").click();
  await expect(row).toContainText("[HTTPS example]");
  await expect(row.getByRole("blockquote")).toContainText("443.");
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(360);
});

test("compares workflow routes, declined requests and verified answers", async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 720 });
  await page.goto("/evaluation");
  const reports = page.getByRole("combobox", { name: "Report", exact: true });
  const panel = page.getByRole("region", { name: "Answer quality" });
  await reports.selectOption("answers-v5-masked");
  await expect(panel.getByText("Cases passed").locator("..")).toContainText("10 / 20");
  await expect(panel.getByText("Correct routes").locator("..")).toContainText("20 / 20");
  await reports.selectOption("answers-v5-typed");
  await expect(panel.getByText("Cases passed").locator("..")).toContainText("20 / 20");
  const cases = page.getByRole("region", { name: "Answer cases" });
  const indexed = cases.locator("details").filter({ hasText: "Indexed pdf" });
  await indexed.locator("summary").click();
  await expect(indexed).toContainText("[example .pdf file]");
  await expect(indexed.getByText("Actual tool").locator("..")).toContainText("read_indexed_document");
  await expect(indexed.getByRole("blockquote")).toContainText("48 MB");
  const blocked = cases.locator("details").filter({ hasText: "Mixed run" });
  await blocked.locator("summary").click();
  await expect(blocked).toContainText("Declined before model call");
  await expect(blocked.getByText("Actual tool").locator("..")).toContainText("No call");
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(360);
});

test("compares named reads with searches for later passages", async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 720 });
  await page.goto("/evaluation");
  const reports = page.getByRole("combobox", { name: "Report", exact: true });
  const panel = page.getByRole("region", { name: "Answer quality" });
  await reports.selectOption("answers-v6-masked");
  await expect(panel.getByText("Cases passed").locator("..")).toContainText("13 / 24");
  await reports.selectOption("answers-v6-typed");
  await expect(panel.getByText("Cases passed").locator("..")).toContainText("15 / 24");
  const group = page.getByRole("combobox", { name: "Case group" });
  const cases = page.getByRole("region", { name: "Answer cases" });
  await group.selectOption("late-read");
  await expect(cases.locator("details")).toHaveCount(4);
  const read = cases.locator("details").filter({ hasText: "Amber refresh read" });
  await read.locator("summary").click();
  await expect(read.getByText("Failure stage").locator("..")).toContainText("Retrieval");
  await expect(read).toContainText("No match");
  await group.selectOption("late-search");
  await expect(cases.locator("details")).toHaveCount(4);
  const search = cases.locator("details").filter({ hasText: "Amber refresh search" });
  await search.locator("summary").click();
  await expect(search.getByRole("blockquote")).toContainText("17 minutes");
  await expect(search).toContainText("Line 9");
  await reports.selectOption("answers-v6-ranked");
  await expect(panel.getByText("Cases passed").locator("..")).toContainText("19 / 24");
  await group.selectOption("late-read");
  await expect(cases.locator("details")).toHaveCount(4);
  await read.locator("summary").click();
  await expect(read.getByText("Expected passage rank").locator("..")).toContainText("1");
  await expect(read.getByRole("blockquote")).toContainText("17 minutes");
  await expect(read).toContainText("eval/amber-relay.txt · Line 9");
  await expect(read).not.toContainText("indigo-relay");
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(360);
});

test("shows where the stress set fails by case group", async ({ page }) => {
  await page.goto("/evaluation");
  const reports = page.getByRole("combobox", { name: "Report", exact: true });
  const panel = page.getByRole("region", { name: "Answer quality" });
  await reports.selectOption("answers-v7-extended");
  await expect(panel.getByText("Cases passed").locator("..")).toContainText("39 / 58");
  const cases = page.getByRole("region", { name: "Answer cases" });
  await page.getByRole("combobox", { name: "Case group" }).selectOption("near-miss");
  await expect(cases.locator("details")).toHaveCount(6);
  await reports.selectOption("answers-v7");
  await expect(panel.getByText("Cases passed").locator("..")).toContainText("38 / 58");
});

test("compares the stress set and the holdout before and after Phase 7", async ({ page }) => {
  await page.goto("/evaluation");
  const reports = page.getByRole("combobox", { name: "Report", exact: true });
  const passed = page.getByRole("region", { name: "Answer quality" }).getByText("Cases passed").locator("..");
  await reports.selectOption("answers-v7-phase7-extended");
  await expect(passed).toContainText("48 / 58");
  await reports.selectOption("answers-v7-phase7");
  await expect(passed).toContainText("46 / 58");
  await reports.selectOption("answers-v8-baseline-extended");
  await expect(passed).toContainText("31 / 42");
  await reports.selectOption("answers-v8-phase7-extended");
  await expect(passed).toContainText("32 / 42");
  await reports.selectOption("answers-v8-final-extended");
  await expect(passed).toContainText("31 / 42");
  await page.getByRole("combobox", { name: "Case group" }).selectOption("near-miss");
  await expect(page.getByRole("region", { name: "Answer cases" }).locator("details")).toHaveCount(4);
});

test("compares the sealed v9 holdout before and after Phase 8", async ({ page }) => {
  await page.goto("/evaluation");
  const reports = page.getByRole("combobox", { name: "Report", exact: true });
  const passed = page.getByRole("region", { name: "Answer quality" }).getByText("Cases passed").locator("..");
  await reports.selectOption("answers-v9-baseline-extended");
  await expect(passed).toContainText("42 / 58");
  await reports.selectOption("answers-v9-phase8-extended");
  await expect(passed).toContainText("47 / 58");
  await page.getByRole("combobox", { name: "Case group" }).selectOption("near-miss");
  await expect(page.getByRole("region", { name: "Answer cases" }).locator("details")).toHaveCount(6);
  await reports.selectOption("answers-v7-phase8-extended");
  await expect(passed).toContainText("50 / 58");
  await reports.selectOption("answers-v8-phase8-extended");
  await expect(passed).toContainText("35 / 42");
});
