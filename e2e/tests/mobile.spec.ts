import { expect, test } from '@playwright/test';

test('UI | mobile landing page keeps primary search controls usable', async ({ page }) => {
  await page.route(/^https:\/\/images\.unsplash\.com\//, (route) => route.abort());
  await page.goto('/');
  await expect(page.getByRole('heading', { name: 'Make room for somewhere new.' })).toBeVisible();
  await expect(page.getByLabel('Where would you like to go?')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Search Packages' })).toBeVisible();

  const dimensions = await page.evaluate(() => ({
    documentWidth: document.documentElement.scrollWidth,
    viewportWidth: document.documentElement.clientWidth,
  }));
  expect(dimensions.documentWidth).toBeLessThanOrEqual(dimensions.viewportWidth);
});
