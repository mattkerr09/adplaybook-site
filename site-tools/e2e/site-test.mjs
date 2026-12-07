import { expect, test as base } from '@playwright/test';

const STATS_ORIGIN = 'https://stats.kerrandcompanyholdings.com';

export const test = base.extend({
  baseURL: async ({}, use) => {
    const url = process.env.ADPLAYBOOK_E2E_URL;
    if (!url) throw new Error('The browser check server has not started');
    await use(url);
  },
  siteRequests: [async ({ context, baseURL }, use) => {
    const requests = [];
    const blocked = [];
    context.on('request', request => requests.push(request));
    await context.route('**/*', async route => {
      const request = route.request();
      const url = new URL(request.url());
      if (url.origin === baseURL) {
        await route.continue();
      } else if (url.origin === STATS_ORIGIN && request.method() === 'GET' && /^\/js\/pa-[A-Za-z0-9_-]+\.js$/.test(url.pathname)) {
        // Pages load our own Plausible script (site-config.js analytics.script). Stay offline: answer
        // with an empty script, so pages keep plausible-init.js's queue and nothing is counted.
        await route.fulfill({ status: 200, contentType: 'application/javascript', body: '' });
      } else {
        blocked.push(`${request.method()} ${request.url()}`);
        await route.abort('blockedbyclient');
      }
    });
    await context.routeWebSocket('**/*', socket => {
      blocked.push(`WebSocket ${socket.url()}`);
      return socket.close();
    });

    await use(requests);
    expect.soft(blocked, 'Requests blocked by the local test server guard').toEqual([]);
  }, { auto: true }],
});

export { expect };
