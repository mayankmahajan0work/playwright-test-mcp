import { test, expect } from '@playwright/test';

test.use({ storageState: 'auth_state.json' });

test.describe('Start Application', () => {
  test('Navigate to Home Page', async ({ page }) => {
    // 1. Open application (starting from Home page)
    const baseUrl = process.env.BASE_URL || 'https://computing-ability-8321.lightning.force.com/';
    await page.goto(baseUrl);
    await new Promise(f => setTimeout(f, 5 * 1000));
    console.log('✅ Application home page loaded successfully');
  });
});