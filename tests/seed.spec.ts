import { test, expect } from '@playwright/test';

test.use({ storageState: 'auth_state.json' });

test.describe('Start Application', () => {
  test('Navigate to Home Page', async ({ page }) => {
    const baseUrl = process.env.BASE_URL;
    if (!baseUrl) {
      throw new Error('BASE_URL is not set');
    }

    await page.goto(baseUrl);
    await page.waitForTimeout(5_000);
    console.log('✅ Application home page loaded successfully');
  });
});
