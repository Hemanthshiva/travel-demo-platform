import { expect, test } from '@playwright/test';

test.beforeEach(async ({ page }) => {
  await page.route(/^https:\/\/images\.unsplash\.com\//, (route) => route.abort());
});

test('UI | primary travel search routes are reachable from navigation', async ({ page }) => {
  const pageErrors: string[] = [];
  page.on('pageerror', (error) => pageErrors.push(error.message));

  await page.goto('/');
  await expect(page.getByRole('heading', { name: 'Make room for somewhere new.' })).toBeVisible();

  const navigation = page.getByRole('navigation', { name: 'Main navigation' });
  await navigation.getByRole('link', { name: 'Flights', exact: true }).click();
  await expect(page).toHaveURL(/\/search\/flights$/);
  await expect(page.getByLabel('Travel search')).toBeVisible();
  await expect(page.getByLabel('From')).toBeVisible();

  await navigation.getByRole('link', { name: 'Hotels', exact: true }).click();
  await expect(page).toHaveURL(/\/search\/hotels$/);
  await expect(page.getByLabel('Destination')).toBeVisible();

  await navigation.getByRole('link', { name: 'Holidays', exact: true }).click();
  await expect(page).toHaveURL(/\/search\/holidays$/);
  await expect(page.getByLabel('Destination or region')).toBeVisible();

  await navigation.getByRole('link', { name: /Flights \+ Hotel/ }).click();
  await expect(page).toHaveURL(/\/search\/combined$/);
  await expect(page.getByLabel('Rooms')).toBeVisible();
  expect(pageErrors).toEqual([]);
});

test('UI | protected pages direct signed-out customers to sign in', async ({ page }) => {
  await page.goto('/bookings');

  await expect(page).toHaveURL(/\/login\?returnUrl=%2Fbookings$/);
  await expect(page.getByRole('heading', { name: 'Good to see you.' })).toBeVisible();
  await expect(page.getByLabel('Email')).toBeVisible();
});

test('UI | login form reports invalid email accessibly', async ({ page }) => {
  await page.goto('/login');
  await page.getByLabel('Email').fill('not-an-email');
  await page.getByLabel('Password').fill('long-enough-demo-password');
  await page.getByLabel('Password').blur();
  await expect(page.getByRole('button', { name: 'Sign in' })).toBeDisabled();
  await expect(page.getByText('Enter a valid email address.')).toBeVisible();
});
