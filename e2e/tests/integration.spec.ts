import { expect, test } from '@playwright/test';

const services = [
  ['API Gateway', 'api-gateway', process.env.API_GATEWAY_PORT ?? '8000'],
  ['Auth Service', 'auth-service', process.env.AUTH_SERVICE_PORT ?? '8001'],
  ['Catalog Service', 'catalog-service', process.env.CATALOG_SERVICE_PORT ?? '8002'],
  ['Search Service', 'search-service', process.env.SEARCH_SERVICE_PORT ?? '8003'],
  ['User Service', 'user-service', process.env.USER_SERVICE_PORT ?? '8004'],
  ['Booking Service', 'booking-service', process.env.BOOKING_SERVICE_PORT ?? '8005'],
  ['Payment Service', 'payment-service', process.env.PAYMENT_SERVICE_PORT ?? '8006'],
] as const;

for (const [service, serviceId, port] of services) {
  test(`Integration | ${service} liveness and readiness endpoints`, async ({ request }) => {
    for (const healthPath of ['/health/live', '/health/ready']) {
      const response = await request.get(`http://127.0.0.1:${port}${healthPath}`);
      expect(response.status(), `${service} ${healthPath}`).toBe(200);
      const body = await response.json() as { status?: string; service?: string };
      expect(body.status, `${service} ${healthPath} status`).toBe(
        healthPath.endsWith('/live') ? 'alive' : 'ready',
      );
      expect(body.service, `${service} identity`).toBe(serviceId);
    }
  });
}

test('Integration | customer can book a seeded Kyoto hotel using mock payment', async ({ page }) => {
  await page.route(/^https:\/\/images\.unsplash\.com\//, (route) => route.abort());
  const email = `e2e-${crypto.randomUUID()}@example.test`;
  const password = 'E2E-demo-only-password-2027';
  const checkIn = dateFromToday(30);
  const checkOut = dateFromToday(34);

  await page.goto('/register');
  await page.getByLabel('First name').fill('Journey');
  await page.getByLabel('Last name').fill('Tester');
  await page.getByLabel('Email').fill(email);
  await page.getByLabel('Password').fill(password);
  await page.getByRole('button', { name: 'Create account' }).click();
  await expect(page).toHaveURL(/\/dashboard$/);
  await expect(page.getByRole('heading', { name: /Welcome back, Journey/ })).toBeVisible();

  await page.getByRole('navigation', { name: 'Main navigation' })
    .getByRole('link', { name: 'Hotels', exact: false }).click();
  await page.getByLabel('Destination').fill('Kyoto');
  await page.getByLabel('Check in').fill(checkIn);
  await page.getByLabel('Check out').fill(checkOut);
  await page.getByRole('button', { name: /Search trips/ }).click();

  await expect(page.getByRole('heading', { name: 'Results for your trip' })).toBeVisible();
  const firstBookableHotel = page.locator('travel-result-card')
    .filter({ has: page.getByRole('button', { name: 'Choose this trip' }) })
    .first();
  await expect(firstBookableHotel).toBeVisible();
  const hotelName = await firstBookableHotel.getByRole('heading', { level: 3 }).innerText();
  await firstBookableHotel.getByRole('button', { name: 'Choose this trip' }).click();
  await page.getByRole('button', { name: /Continue to booking/ }).click();

  await expect(page.getByRole('heading', { name: 'Review and book' })).toBeVisible();
  await expect(page.getByText('DEMO ONLY — no real payment will be processed.').first()).toBeVisible();
  await page.getByRole('button', { name: /Quick-fill demo traveller/ }).click();
  await page.getByRole('button', { name: /Get live quote & continue/ }).click();

  await expect(page.getByLabel('Saved demo card')).toBeVisible();
  await expect(page.getByRole('button', { name: /Pay & confirm/ })).toBeEnabled();
  await page.getByRole('button', { name: /Pay & confirm/ }).click();

  const confirmation = page.locator('#eTicketCard');
  await expect(confirmation).toBeVisible({ timeout: 30_000 });
  await expect(confirmation.getByText(/Confirmed · Demo Sandbox/)).toBeVisible();
  await expect(confirmation.locator('.reference-box strong')).toHaveText(/^[A-Z0-9-]{10,}$/);
  await confirmation.getByRole('link', { name: /View booking/ }).click();
  await expect(page).toHaveURL(/\/bookings\/[0-9a-f-]+$/i);
  await expect(page.getByRole('heading', { name: hotelName, exact: false })).toBeVisible();
});

function dateFromToday(days: number): string {
  const value = new Date();
  value.setUTCDate(value.getUTCDate() + days);
  return value.toISOString().slice(0, 10);
}
