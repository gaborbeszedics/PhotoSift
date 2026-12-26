/**
 * Mobile-first E2E (ADR-0006): the UI must stay usable on a phone-sized
 * viewport — navigation, dashboard cards and the browse table.
 */

import { expect, test } from "@playwright/test";

const ADMIN_USER = "e2e-admin";
const ADMIN_PASS = "e2e-password-123";

test.use({ viewport: { width: 390, height: 844 } }); // iPhone 14-ish portrait

test("mobile layout keeps navigation and dashboard usable", async ({ page }) => {
  await page.goto("/");
  const submit = page.getByRole("button", { name: /Create admin account|Sign in/ });
  await expect(submit).toBeVisible({ timeout: 10_000 });
  await page.getByLabel("Username").fill(ADMIN_USER);
  await page.getByLabel("Password").fill(ADMIN_PASS);
  await submit.click();

  // Tabs remain reachable on a narrow screen.
  const dashboardTab = page.getByRole("tab", { name: "Dashboard" });
  await expect(dashboardTab).toBeVisible({ timeout: 10_000 });
  await expect(page.getByText("Total items")).toBeVisible();

  // Navigate to Browse and back — the tab bar must not overflow.
  await page.getByRole("tab", { name: "Browse" }).click();
  await expect(page.getByLabel("Search path…")).toBeVisible();
  await dashboardTab.click();
  await expect(page.getByText("Total items")).toBeVisible();
});

test("mobile browse table scrolls horizontally instead of overflowing", async ({ page }) => {
  await page.goto("/");
  const submit = page.getByRole("button", { name: /Create admin account|Sign in/ });
  await expect(submit).toBeVisible({ timeout: 10_000 });
  await page.getByLabel("Username").fill(ADMIN_USER);
  await page.getByLabel("Password").fill(ADMIN_PASS);
  await submit.click();

  await page.getByRole("tab", { name: "Browse" }).click();
  const scroller = page.locator(".MuiPaper-root").filter({ has: page.locator("table") });
  await expect(scroller).toBeVisible({ timeout: 10_000 });
  // The table is wider than the viewport, so the wrapper must scroll.
  const overflows = await scroller.evaluate((el) => el.scrollWidth > el.clientWidth);
  expect(overflows).toBe(true);
});