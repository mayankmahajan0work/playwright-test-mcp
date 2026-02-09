import { test, expect } from '@playwright/test';

test.use({ storageState: 'auth_state.json' });

test.describe('Start Salesforce Application', () => {
  test('Navigate to Homes Page', async ({ page }) => {
    // 1. Open application (starting from Home page)
      await page.goto('https://computing-ability-8321.lightning.force.com/');
    //await page.goto('https://sauce-demo.myshopify.com/');
    //await new Promise(f => setTimeout(f, 5 * 1000));
    console.log('✅ Salesforce home page loaded successfully');
  });
});