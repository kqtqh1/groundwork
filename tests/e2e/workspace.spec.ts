import { expect, test, type Page } from "@playwright/test";

// Run in order: later tests rely on state that earlier ones create on the shared test server.
test.describe.configure({ mode: "serial" });

const library = (page: Page) => page.locator("#library");

for (const [width, height] of [[1366, 768], [1440, 900], [1920, 1080]]) {
  test(`home fits one viewport at ${width}×${height}`, async ({ page }) => {
    await page.setViewportSize({ width, height });
    // with and without a Groq key: the missing-key note makes the page taller
    for (const configured of [true, false]) {
      await page.route("**/api/settings", async (route) => {
        const response = await route.fetch();
        await route.fulfill({ response, json: { ...(await response.json()), groq_key_configured: configured } });
      });
      await page.goto("/", { waitUntil: "networkidle" });
      await expect(page.locator("#key-note")).toBeVisible({ visible: !configured });
      const overflow = await page.evaluate(() => document.documentElement.scrollHeight - innerHeight);
      expect(overflow).toBeLessThanOrEqual(0);
    }
  });
}

test("mobile home has no sideways scroll", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0);
});

test("settings change theme, text size and motion, and persist", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Settings" }).click();
  await page.getByLabel("Dark").check();
  await page.getByLabel("Larger").check();
  await page.getByLabel("Reduce motion").check();
  const root = page.locator("html");
  await expect(root).toHaveAttribute("data-theme", "dark");
  await expect(root).toHaveAttribute("data-text", "larger");
  await expect(root).toHaveClass(/reduce-motion/);
  await page.reload();
  await expect(root).toHaveAttribute("data-theme", "dark");
  await page.getByRole("button", { name: "Settings" }).click();
  await page.getByLabel("System", { exact: true }).check();
  await page.getByLabel("Standard").check();
  await page.getByLabel("Follow system").check();
  await expect(root).toHaveAttribute("data-text", "standard");
});

test("library searches, renames, pins, files and compares sessions", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Sessions" }).click();
  const list = page.locator("#session-list");
  await expect(list.locator(".lib-item")).toHaveCount(2);
  await expect(list).toContainText("2 sources");

  await page.getByLabel("Search sessions").fill("sales.xlsx");
  await expect(list.locator(".lib-item")).toHaveCount(1);
  await expect(list).toContainText(/refund window/i);
  await page.getByLabel("Search sessions").fill("");
  await expect(list.locator(".lib-item")).toHaveCount(2);

  const shipping = list.locator(".lib-item", { hasText: "Shipping" });
  await shipping.getByRole("button", { name: "Rename" }).click();
  await page.getByLabel("Session title").fill("Delivery costs");
  await page.getByLabel("Session title").press("Enter");
  await expect(list).toContainText("Delivery costs");

  const delivery = list.locator(".lib-item", { hasText: "Delivery costs" });
  await delivery.getByRole("button", { name: "Folder" }).click();
  await page.getByLabel("Folder (leave empty for none)").fill("Retail");
  await page.getByLabel("Folder (leave empty for none)").press("Enter");
  await expect(list).toContainText("Folder: Retail");
  await page.getByLabel("Folder", { exact: true }).selectOption("Retail");
  await expect(list.locator(".lib-item")).toHaveCount(1);
  await page.getByLabel("Folder", { exact: true }).selectOption(" all");

  const refund = list.locator(".lib-item", { hasText: "Refund window" });
  await refund.getByRole("button", { name: "Pin" }).click();
  await expect(list.locator(".lib-item").first()).toContainText("Pinned");

  await list.getByRole("checkbox").nth(0).check();
  await list.getByRole("checkbox").nth(1).check();
  await page.getByRole("button", { name: "Compare" }).click();
  await expect(list).toContainText("1 source in common.");
  await expect(list.locator(".compare-col")).toHaveCount(2);
  await page.getByRole("button", { name: "Back to sessions" }).click();
  await expect(list.locator(".lib-item")).toHaveCount(2);
});

test("restoring a session opens its answer and spreadsheet preview highlights the row", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Sessions" }).click();
  await library(page).getByRole("button", { name: /refund window/i }).click();
  await expect(page.locator("#answer")).toContainText("What is the refund window?");
  await page.locator("#source-list .source", { hasText: "sales.xlsx" }).getByRole("button", { name: "Preview" }).click();
  const preview = page.locator("#preview");
  await expect(preview.locator("table")).toContainText("North");
  await page.getByLabel("Find in document").fill("south");
  await expect(page.locator("#preview-count")).toHaveText("1 of 1");
  await page.getByRole("button", { name: "Zoom in" }).click();
  await expect(page.locator("#zoom-level")).toHaveText("110%");
  await expect(preview.getByRole("link", { name: "Download" })).toHaveAttribute("href", /\/api\/files\//);
});

test("files tab protects cited files and deletes unused ones", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Sessions" }).click();
  await page.getByRole("tab", { name: "Files" }).click();
  const files = page.locator("#file-list");
  const cited = files.locator(".lib-item", { hasText: "sales.xlsx" });
  await expect(cited.getByRole("button", { name: "Delete" })).toBeDisabled();
  const unused = files.locator(".lib-item", { hasText: "notes.md" });
  await unused.getByRole("button", { name: "Delete" }).click();
  await page.getByRole("button", { name: "Delete file" }).click();
  await expect(files.locator(".lib-item")).toHaveCount(1);
});

test("analysis shows per-source progress, can be cancelled, and recovers failed sources", async ({ page }) => {
  await page.goto("/");
  await page.locator("#url-input").fill("https://a.example/one https://unreachable.example/two");
  await page.getByRole("button", { name: "Add", exact: true }).click();
  await page.locator("#question").fill("What is the refund window?");
  await page.locator("#analyze-btn").click();
  await expect(page.locator("#answer .stage-detail").first()).toContainText(/source 1 of 2/);
  await page.locator("#answer").getByRole("button", { name: "Cancel" }).click();
  await expect(page.locator("#answer")).toContainText("Analysis cancelled");
  await expect(page.locator("#ask-btn")).toBeEnabled();

  await page.locator("#answer").getByRole("button", { name: "Run again" }).click();
  await expect(page.locator("#answer")).toContainText("Refunds take 30 days.", { timeout: 15_000 });
  await expect(page.locator("#answer")).not.toContainText("Not found in any verified quote");
  const failed = page.locator("#source-list .source", { hasText: "unreachable.example" });
  await expect(failed).toContainText("Couldn’t load");
  await expect(failed.getByRole("button", { name: "Retry" })).toBeVisible();

  await page.locator("#evidence").getByRole("button", { name: "Show in document" }).click();
  await expect(page.locator("#preview .pv-cite")).toHaveText("Refunds take 30 days");
  await page.locator("#preview").getByRole("button", { name: "Close" }).click();

  await failed.getByRole("button", { name: "Replace" }).click();
  await expect(page.locator("#side-url")).toHaveValue("https://unreachable.example/two");
});

test("a summary number missing from every verified quote is flagged", async ({ page }) => {
  await page.goto("/");
  await page.locator("#url-input").fill("https://flag.example/page");
  await page.locator("#add-btn").click();
  await page.locator("#question").fill("Give a wrong summary");
  await page.locator("#analyze-btn").click();
  await expect(page.locator("#answer")).toContainText("Not found in any verified quote: 999.", { timeout: 15_000 });
});

test("closing the page mid-run frees the server for the next analysis", async ({ browser }) => {
  const first = await browser.newPage();
  await first.goto("/");
  await first.locator("#url-input").fill("https://left.example/page");
  await first.locator("#add-btn").click();
  await first.locator("#question").fill("What is the refund window?");
  await first.locator("#analyze-btn").click();
  await expect(first.locator("#answer .stage-detail").first()).toContainText(/source 1 of 1/);
  await first.close();

  const second = await browser.newPage();
  await second.goto("/");
  await second.locator("#url-input").fill("https://next.example/page");
  await second.locator("#add-btn").click();
  await second.locator("#question").fill("What is the refund window?");
  await second.locator("#analyze-btn").click();
  await expect(second.locator("#answer")).toContainText("Refunds take 30 days.", { timeout: 15_000 });
  await second.close();
});

test("evaluation dashboard lists the benchmark before the first run", async ({ page }) => {
  await page.goto("/evaluation");
  await expect(page.locator("#run")).toBeEnabled();
  await expect(page.locator("#dataset-note")).toContainText(/\d+ questions/);
  await expect(page.locator("#metrics")).toContainText("No completed run yet");
  expect(await page.locator("#cases details").count()).toBeGreaterThanOrEqual(50);
});
