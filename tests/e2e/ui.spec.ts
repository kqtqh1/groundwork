import { expect, test, type Page } from "@playwright/test";

// Keyboard paths, answer settings, the spreadsheet panel and layouts at three widths.
// These tests read state only (no new answers or sessions), so workspace.spec.ts still sees its fixtures.

async function restoreRefundSession(page: Page): Promise<void> {
  await page.goto("/");
  await page.getByRole("button", { name: "Sessions" }).click();
  await page.locator("#library").getByRole("button", { name: /refund window/i }).click();
  await expect(page.locator("#answer")).toContainText("What is the refund window?");
}

test("keyboard opens and closes dialogs and moves between library tabs", async ({ page }) => {
  await page.goto("/");
  const settings = page.getByRole("button", { name: "Settings" });
  await settings.focus();
  await page.keyboard.press("Enter");
  await expect(page.locator("#settings")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.locator("#settings")).toBeHidden();
  await expect(settings).toBeFocused(); // focus returns to the button that opened the dialog

  await page.getByRole("button", { name: "Sessions" }).click();
  const sessionsTab = page.getByRole("tab", { name: "Sessions" });
  await sessionsTab.focus();
  await page.keyboard.press("ArrowRight");
  const filesTab = page.getByRole("tab", { name: "Files" });
  await expect(filesTab).toBeFocused();
  await expect(filesTab).toHaveAttribute("aria-selected", "true");
  await expect(page.locator("#lib-files")).toBeVisible();
});

test("answer settings are sent with questions and show the answer cache", async ({ page }) => {
  await page.goto("/");
  const server = await (await page.request.get("/api/settings")).json();
  if (server.groq_key_configured) await expect(page.locator("#key-note")).toBeHidden();
  else await expect(page.locator("#key-note")).toBeVisible();
  // nothing chosen yet: requests follow the server's settings
  expect(await page.evaluate(() => (window as unknown as { answerSettings(): object }).answerSettings())).toEqual({});

  await page.getByRole("button", { name: "Settings" }).click();
  await expect(page.getByLabel("Fusion")).toBeChecked(); // server default ranking
  await expect(page.locator("#cache-stats")).toContainText("answers saved");
  await expect(page.locator("#cache-stats")).toContainText("no repeats asked yet"); // unknown, not 0%
  await page.getByLabel("Cross-encoder").check();
  await page.getByLabel("Always ask again").check();
  expect(await page.evaluate(() => (window as unknown as { answerSettings(): object }).answerSettings()))
    .toEqual({ reranker: "cross-encoder", cache: false });
  await page.getByRole("button", { name: "Clear saved answers" }).click();
  await expect(page.locator("#cache-stats")).toContainText("0 answers saved");
});

test("spreadsheet preview filters and groups rows with provenance", async ({ page }) => {
  await restoreRefundSession(page);
  await page.locator("#source-list .source", { hasText: "sales.xlsx" }).getByRole("button", { name: "Preview" }).click();
  const tool = page.locator("#sheet-tool");
  await tool.getByText("Analyze table").click();
  await tool.getByLabel("Filter", { exact: true }).selectOption("Revenue");
  await tool.getByLabel("Condition", { exact: true }).selectOption(">");
  await tool.getByLabel("Value", { exact: true }).fill("100");
  await tool.getByRole("button", { name: "Run" }).click();
  const output = tool.locator(".sheet-output");
  await expect(output.locator("tbody tr")).toHaveCount(1);
  await expect(output).toContainText("North");
  await expect(output.getByRole("status")).toContainText("1 row from 2 rows of Sales, computed by Groundwork (1 step).");

  // "contains" matches the digits as text, not as a parsed number
  await tool.getByLabel("Condition", { exact: true }).selectOption("contains");
  await tool.getByLabel("Value", { exact: true }).fill("12");
  await tool.getByRole("button", { name: "Run" }).click();
  await expect(output.locator("tbody tr")).toHaveCount(1);

  await tool.getByLabel("Filter", { exact: true }).selectOption("");
  await expect(output.locator("tbody tr")).toHaveCount(0); // an old result is cleared when settings change
  await expect(tool.getByLabel("Value", { exact: true })).toBeHidden();
  await tool.getByLabel("Group by", { exact: true }).selectOption("Region");
  await tool.getByLabel("Calculate", { exact: true }).selectOption("sum");
  await tool.getByLabel("Of", { exact: true }).selectOption("Revenue");
  await tool.getByRole("button", { name: "Run" }).click();
  await expect(output.locator("tbody tr")).toHaveCount(2);

  // a bad value is reported, not run
  await tool.getByLabel("Group by", { exact: true }).selectOption("");
  await tool.getByLabel("Filter", { exact: true }).selectOption("Revenue");
  await tool.getByLabel("Condition", { exact: true }).selectOption(">");
  await tool.getByLabel("Value", { exact: true }).fill("lots");
  await tool.getByRole("button", { name: "Run" }).click();
  await expect(output.getByRole("alert")).toBeVisible();
});

for (const [name, width, height] of [["mobile", 375, 812], ["tablet", 768, 1024], ["desktop", 1280, 800]] as const) {
  test(`${name} layout (${width}px) has no sideways scroll and keeps controls reachable`, async ({ page }) => {
    await page.setViewportSize({ width, height });
    const sideways = () => page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
    await page.goto("/");
    await expect(page.getByRole("button", { name: "Analyze sources" })).toBeVisible();
    expect(await sideways()).toBeLessThanOrEqual(0);

    await restoreRefundSession(page);
    await page.keyboard.press("Escape");
    expect(await sideways()).toBeLessThanOrEqual(0);
    const evidenceTab = page.locator("#tab-evidence");
    if (width < 1180) { // app.ts: narrow layouts below 1180px switch panels with tabs
      await evidenceTab.click();
      await expect(evidenceTab).toHaveAttribute("aria-pressed", "true");
      await expect(page.locator("#panel-evidence")).toBeVisible();
    } else {
      await expect(page.locator("#panel-evidence")).toBeVisible();
      await expect(page.locator("#panel-answer")).toBeVisible();
    }

    await page.goto("/evaluation");
    await expect(page.locator("h1")).toBeVisible();
    expect(await sideways()).toBeLessThanOrEqual(0);
  });
}
