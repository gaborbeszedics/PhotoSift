/**
 * Full user journey E2E (ADR-0006): configure → scan → review → export.
 *
 * Runs against the demo backend seeded by tests/e2e/serve_demo.py and the
 * production build served via `vite preview` (see playwright.config.ts).
 * Tests in this file run serially; the first one performs first-run setup,
 * later ones sign in with the same credentials.
 */

import { expect, test, type Page } from "@playwright/test";

const ADMIN_USER = "e2e-admin";
const ADMIN_PASS = "e2e-password-123";

/** Sign in (or perform first-run setup) and wait for the dashboard. */
async function signIn(page: Page): Promise<void> {
  await page.goto("/");
  const submit = page.getByRole("button", { name: /Create admin account|Sign in/ });
  await expect(submit).toBeVisible({ timeout: 10_000 });
  await page.getByLabel("Username").fill(ADMIN_USER);
  await page.getByLabel("Password").fill(ADMIN_PASS);
  await submit.click();
  await expect(page.getByRole("tab", { name: "Dashboard" })).toBeVisible({
    timeout: 10_000,
  });
}

test("first-run setup lands on the dashboard with seeded stats", async ({ page }) => {
  await signIn(page);
  await expect(page.getByText("Total items")).toBeVisible();
  const totalCard = page.getByText("Total items").locator("xpath=..");
  await expect(totalCard).toContainText("8");
  const keepCard = page.getByText("Keep", { exact: true }).locator("xpath=..");
  await expect(keepCard).toContainText("2");
});

test("dashboard shows a setup banner when no media source is configured", async ({ page }) => {
  await signIn(page);
  // The demo backend has no DSM settings, so the first-run guidance banner
  // must appear and its button must jump to the Settings tab.
  await expect(page.getByText(/No media source is connected yet/)).toBeVisible();
  await page.getByRole("button", { name: "Open settings" }).click();
  await expect(page.getByText("Synology Photos connection")).toBeVisible();
});

test("language menu switches between English and Hungarian", async ({ page }) => {
  await signIn(page);
  const menuButton = page.getByLabel("language menu");
  await menuButton.click();
  await page.getByRole("menuitem", { name: "Magyar" }).click();
  await expect(page.getByRole("tab", { name: "Áttekintés" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Kijelentkezés" })).toBeVisible();
  await menuButton.click();
  await page.getByRole("menuitem", { name: "English" }).click();
  await expect(page.getByRole("tab", { name: "Dashboard" })).toBeVisible();
});

test("scan runs to completion", async ({ page }) => {
  await signIn(page);
  await page.getByRole("button", { name: "Start scan" }).click();
  await expect(page.getByText("Last scan finished")).toBeVisible({ timeout: 15_000 });
});

test("browse search opens the item detail with score and semantics", async ({ page }) => {
  await signIn(page);
  await page.getByRole("tab", { name: "Browse" }).click();
  await page.getByLabel("Search path…").fill("sunset");
  // The browse table shows the file name (full path lives in the tooltip).
  const row = page.getByText("sunset-beach.jpg", { exact: true });
  await expect(row).toBeVisible({ timeout: 10_000 });
  await row.click();
  await expect(page.getByRole("heading", { name: "/photos/demo/sunset-beach.jpg" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "0.92" })).toBeVisible();
  // Score breakdown: localized headers + the per-check meaning column.
  await expect(page.getByRole("columnheader", { name: "Contribution" })).toBeVisible();
  await expect(page.getByRole("columnheader", { name: "What it means" })).toBeVisible();
  await expect(page.getByText(/Laplacian variance/)).toBeVisible();
  // The info icon opens a popover explaining the panel.
  const breakdownCard = page
    .getByText("Score breakdown")
    .locator("xpath=ancestor::div[contains(@class,'MuiPaper')]");
  await breakdownCard.getByRole("button", { name: "Explain this panel" }).click();
  await expect(page.getByText("About the score breakdown")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByText("Semantic analysis")).toBeVisible();
  await expect(page.getByText("A sunset over the beach with warm colors.")).toBeVisible();
});

test("item detail columns are localized in Hungarian", async ({ page }) => {
  await signIn(page);
  const menuButton = page.getByLabel("language menu");
  await menuButton.click();
  await page.getByRole("menuitem", { name: "Magyar" }).click();
  await page.getByRole("tab", { name: "Böngészés" }).click();
  await page.getByLabel("Keresés útvonalra…").fill("sunset");
  await page.getByText("sunset-beach.jpg", { exact: true }).click();
  await expect(page.getByRole("columnheader", { name: "Hozzájárulás" })).toBeVisible();
  await expect(page.getByRole("columnheader", { name: "Jelentés" })).toBeVisible();
  await expect(page.getByText(/Laplacian-varianciából/)).toBeVisible();
  // Technical checks panel headers are localized too (scope to that card:
  // "Ellenőrzés" also appears as the breakdown table's first column).
  const techCard = page
    .getByText("Technikai ellenőrzések")
    .locator("xpath=ancestor::div[contains(@class,'MuiPaper')]");
  await expect(techCard.getByRole("columnheader", { name: "Ellenőrzés" })).toBeVisible();
  await expect(techCard.getByRole("columnheader", { name: "Állapot" })).toBeVisible();
  // The info popover is localized too.
  await techCard.getByRole("button", { name: "A panel magyarázata" }).click();
  await expect(page.getByText("A technikai ellenőrzésekről")).toBeVisible();
  await page.keyboard.press("Escape");
  // Switch back so later tests keep seeing English.
  await menuButton.click();
  await page.getByRole("menuitem", { name: "English" }).click();
});

test("review workflow marks an item as reviewed", async ({ page }) => {
  await signIn(page);
  await page.getByRole("tab", { name: "Browse" }).click();
  await page.getByLabel("Search path…").fill("sunset");
  await page.getByText("sunset-beach.jpg", { exact: true }).click();
  await page.getByRole("button", { name: "Mark reviewed" }).click();
  // Back in the browser, the reviewed filter must now include the item.
  await page.getByRole("button", { name: "Back" }).click();
  await page.getByLabel("Review").click();
  await page.getByRole("option", { name: "Reviewed" }).click();
  await expect(page.getByText("sunset-beach.jpg", { exact: true })).toBeVisible({
    timeout: 10_000,
  });
});

test("settings save shows a confirmation", async ({ page }) => {
  await signIn(page);
  await page.getByRole("tab", { name: "Settings" }).click();
  // Target the slider role explicitly: the info-icon tooltip also carries an
  // aria-label mentioning "keep threshold", which would break getByLabel.
  await page.getByRole("slider", { name: "Keep threshold" }).fill("0.7");
  // Save the Scoring card via its own form (the DSM and Vision cards come first).
  const scoringCard = page.getByText("Scoring").locator("xpath=ancestor::div[contains(@class,'MuiPaper')]");
  await scoringCard.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("Settings saved.")).toBeVisible({ timeout: 10_000 });
});

test("DSM connection settings save shows a confirmation", async ({ page }) => {
  await signIn(page);
  await page.getByRole("tab", { name: "Settings" }).click();
  const dsmCard = page
    .getByText("Synology Photos connection")
    .locator("xpath=ancestor::div[contains(@class,'MuiPaper')]");
  await dsmCard.getByLabel("NAS host or address").fill("192.168.55.99");
  await dsmCard.getByLabel("Account").fill("photosift-svc");
  // The visibility toggle button shares the "Password" label, so target the input.
  await dsmCard.getByRole("textbox", { name: "Password" }).fill("secret-password");
  await dsmCard.getByLabel("Photos folder ID").fill("album-42");
  await dsmCard.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("Settings saved.")).toBeVisible({ timeout: 10_000 });
  // Reload: the password comes back in clear text (revealed via the eye toggle),
  // other fields persist.
  await page.reload();
  await page.getByRole("tab", { name: "Settings" }).click();
  await expect(dsmCard.getByLabel("NAS host or address")).toHaveValue("192.168.55.99");
  await expect(dsmCard.getByRole("textbox", { name: "Password" })).toHaveValue("secret-password");
  await expect(dsmCard.getByLabel("Photos folder ID")).toHaveValue("album-42");
});

test("DSM connection test reports failures inline", async ({ page }) => {
  await signIn(page);
  await page.getByRole("tab", { name: "Settings" }).click();
  const dsmCard = page
    .getByText("Synology Photos connection")
    .locator("xpath=ancestor::div[contains(@class,'MuiPaper')]");
  await dsmCard.getByLabel("NAS host or address").fill("127.0.0.1");
  await dsmCard.getByLabel("Account").fill("nobody");
  await dsmCard.getByRole("textbox", { name: "Password" }).fill("wrong");
  await dsmCard.getByLabel("Photos folder ID").fill("photo");
  await dsmCard.getByRole("button", { name: "Test connection" }).click();
  // The demo backend cannot reach a real NAS: an error alert must appear.
  await expect(dsmCard.locator(".MuiAlert-standardError")).toBeVisible({ timeout: 15_000 });
});

test("export downloads a CSV file", async ({ page }) => {
  await signIn(page);
  const [download] = await Promise.all([
    page.waitForEvent("download", { timeout: 15_000 }),
    page.getByRole("button", { name: "Export CSV" }).click(),
  ]);
  expect(download.suggestedFilename()).toBe("spmanager-export.csv");
});

test("compress tab lists compressible images and supports selection", async ({ page }) => {
  await signIn(page);
  await page.getByRole("tab", { name: "Compress" }).click();
  // The demo library has seven JPG photos; the MP4 clip is not compressible.
  await expect(page.getByText("/photos/demo/sunset-beach.jpg")).toBeVisible({ timeout: 10_000 });
  await expect(page.getByText("/photos/demo/accidental-clip.mp4")).toHaveCount(0);
  // Selecting everything updates the counter and renders the savings summary.
  await page.getByRole("button", { name: "Select all" }).click();
  await expect(page.getByText("7 selected", { exact: true })).toBeVisible();
  await expect(page.getByText("Estimated savings for selection")).toBeVisible();
});

test("duplicates tab compares a group in both modes and keeps both", async ({ page }) => {
  await signIn(page);
  await page.getByRole("tab", { name: "Duplicates" }).click();
  // The demo seed contains one duplicate pair (burst-01 / burst-02).
  await expect(page.getByText("Group 1 · 2 items")).toBeVisible({ timeout: 10_000 });
  // Both side panels render the candidate metadata.
  await expect(page.getByText("/photos/demo/burst-01.jpg")).toBeVisible();
  await expect(page.getByText("/photos/demo/burst-02.jpg")).toBeVisible();
  // Slider mode swaps the layered overlay for a wipe comparison.
  await page.getByRole("button", { name: "Slider mode" }).click();
  await expect(page.getByText("Comparison position: 50%")).toBeVisible();
  // Keeping both leaves the files untouched and moves on.
  await page.getByRole("button", { name: "Keep both" }).click();
  await expect(page.getByText("Both copies kept.")).toBeVisible();
});