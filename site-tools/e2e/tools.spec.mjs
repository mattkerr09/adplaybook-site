import { expect, test } from './site-test.mjs';

test('/tools/ad-size-checker/ reads a 1200 x 628 PNG without sending it', async ({ page, siteRequests }) => {
  await page.goto('/tools/ad-size-checker/');
  const file = page.locator('input[type="file"]');
  await expect(file).toBeEnabled();
  await page.evaluate(() => document.fonts.ready.then(() => undefined));

  const png = await page.evaluate(() => {
    const canvas = document.createElement('canvas');
    canvas.width = 1200;
    canvas.height = 628;
    const paint = canvas.getContext('2d');
    paint.fillStyle = '#2050a0';
    paint.fillRect(0, 0, canvas.width, canvas.height);
    return canvas.toDataURL('image/png').split(',')[1];
  });

  const beforeFile = siteRequests.length;
  await file.setInputFiles({
    name: 'browser-check.png',
    mimeType: 'image/png',
    buffer: Buffer.from(png, 'base64'),
  });
  await expect(page.locator('#file-status')).toContainText('File checked. 1200 x 628 px');
  const row = page.locator('#placement-results').getByRole('row').filter({
    has: page.getByRole('rowheader', { name: 'Responsive Display 1.91:1', exact: true }),
  });
  await expect(row.locator('.verdict strong')).toHaveText('Fits');
  const sentData = siteRequests.slice(beforeFile).filter(request => /^https?:/.test(request.url()));
  expect(sentData.map(request => `${request.method()} ${request.url()}`),
    'Checking the picture must make no HTTP requests').toEqual([]);
});

test('/check/ accepts 30 characters and rejects 31 for a Google Search headline', async ({ page }) => {
  await page.goto('/check/');
  const headline = page.locator('#in-headline');
  const result = page.getByRole('region', { name: 'Google Ads results' }).getByRole('row').filter({
    has: page.getByRole('rowheader', { name: 'Search: responsive search ad', exact: true }),
  }).getByRole('cell').last();

  await headline.fill('a'.repeat(30));
  await expect(result).toHaveText('Fits');
  await headline.fill('a'.repeat(31));
  await expect(result).toHaveText('Over the 30 character cap. The platform rejects it.');
});

const signupEndpoint = 'https://kerr-subscribe.kerrco.workers.dev/';

for (const [name, path] of [['home', '/'], ['download', '/download/']]) {
  test(`${path} signup shows an error linked to the invalid email`, async ({ page, siteRequests }) => {
    await page.goto(path);
    const form = page.locator('#sub-form');
    const email = form.getByRole('textbox', { name: 'Email address' });
    const message = form.getByRole('status');
    await email.fill('not-an-email');
    await form.getByRole('button', { name: 'Email me at launch' }).click();

    await expect.soft(message, 'The signup form must display a validation error').toBeVisible();
    await expect.soft(message, 'The validation error must have text').toHaveText(/\S/);
    await expect.poll(async () => {
      const id = await message.getAttribute('id');
      const ids = (await email.getAttribute('aria-describedby') ?? '').trim().split(/\s+/);
      return Boolean(id && ids.includes(id));
    }, { message: 'The email input must point to the error with aria-describedby' }).toBe(true);
    expect(siteRequests.filter(request => request.method() === 'POST').map(request => request.url()),
      'An invalid email must never be submitted').toEqual([]);
  });

  // The fields are the subscribe worker's contract (~/ops/subscribe-worker/worker.js): email, the
  // form's source, the site host, and the empty website honeypot. Nothing else may be sent.
  test(`${path} signup sends only the subscribe worker's fields in the blocked request`, async ({ page }) => {
    await page.goto(path);
    const form = page.locator('#sub-form');
    const address = 'browser-check@example.test';
    await form.getByRole('textbox', { name: 'Email address' }).fill(address);

    await page.route(signupEndpoint, route => route.abort('aborted'));
    const [request] = await Promise.all([
      page.waitForEvent('requestfailed', {
        predicate: request => request.url() === signupEndpoint,
        timeout: 10_000,
      }),
      form.getByRole('button', { name: 'Email me at launch' }).click(),
    ]);
    expect(request.failure()?.errorText, 'The signup request must be aborted before it is sent').toContain('ERR_ABORTED');
    expect(request.method()).toBe('POST');
    expect(request.headers()['content-type']).toMatch(/^application\/x-www-form-urlencoded\b/i);
    const source = await form.locator('input[name="source"]').inputValue();
    expect([...new URLSearchParams(request.postData() ?? '')].sort(),
      'The signup body must have exactly email, site, source and the empty honeypot').toEqual([
      ['email', address], ['site', new URL(page.url()).hostname], ['source', source], ['website', ''],
    ]);
  });
}
