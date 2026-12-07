import { expect, test as base } from '@playwright/test';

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
      if (new URL(request.url()).origin === baseURL) {
        await route.continue();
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
